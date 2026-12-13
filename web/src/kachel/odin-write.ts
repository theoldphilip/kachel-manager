// Kachel Manager: the one place that writes to a device (W4 stage 2, zentrale 2026-12-02; format v1 of kachel-installer-tool).
// It reads the device's partition table again in this very connection and writes only what writePlan (installer.ts) allows
// for that table: the partitions of the code's lists, in the code's order, boot last. Each file must be the one the profile
// names (size and sha256, checked in the browser before this is called, and its size again here).
// Since 0.3.9 the session runs the way Heimdall 2.0.2 runs it (odin-heimdall.ts; T510 2026-12-13: Heimdall wrote the sparse
// CACHE, libmjolnir's flashPartition did not end): begin the session, the total bytes of all files once, read the PIT, write
// the files one after another in the same session, end the session once (with the reboot the profile asks for). Of the Odin
// library only the connection (odin-link.ts), the PIT read and close are used. A new partition table, an erase of userdata
// or libmjolnir's own writing are never called (web/tests/kachel-installer-write.spec.ts reads this file to make sure).
import { describeAnswer, openLink, SameDownloadMode } from "./odin-link";
import { END_AFTER_WRITE, HeimdallSession } from "./odin-heimdall";
import { writePlan, type InstallProfile, type WriteStep } from "./installer";
import type { PitRead } from "./odin-readonly";

export type StepState = "waiting" | "writing" | "done";
export type Hooks = { log?: (line: string) => void; step?: (index: number, state: StepState) => void };

/** The plan was refused on the device as it is now: nothing was written. */
export class NotWritten extends Error {}
/** 0.3.12: the writing needs a download mode of its own – the trial's (or any earlier session's) device, or one that does not
 * answer the handshake, gets nothing. Leave download mode, enter it again, install. */
export class NeedsFreshMode extends NotWritten {}
/** A partition could not be written; `done` partitions before it were. `partial`: data of this partition had gone to the
 * device (more than the opening packets), so it is written in part, not refused at the start. `answer`: the device's last
 * answer as Odin reads it (describeAnswer). */
export class WriteFailed extends Error {
  constructor(message: string, readonly partition: string, readonly done: string[], readonly partial = false, readonly answer = "") { super(message); }
}
/** Every partition was written, but the device did not confirm the end of the session. */
export const SESSION_END = "Odin session end";
// More than this went to the device for one partition: its data was on its way, not only the packets that open the transfer.
const OPENING_BYTES = 64 * 1024;

/** What the profile writes, in bytes: Heimdall announces it once for all files (FlashAction.cpp sendTotalTransferSize). */
export function totalBytes(profile: InstallProfile): number {
  return profile.write.reduce((sum, step) => sum + (profile.files[step.file]?.size ?? 0), 0);
}

/** Write Kachel OS to the device: `files` are the profile's files by name, already checked. Returns the steps written. */
export async function install(usb: USBDevice, profile: InstallProfile, files: Map<string, Blob>, hooks: Hooks = {}): Promise<WriteStep[]> {
  const log = hooks.log || (() => {});
  // 0.3.12: never resume (T510 2026-12-13: after the trial's session the bootloader never confirmed the end of the writing
  // session; Heimdall wrote in a fresh download mode). The writing shakes hands itself: a device this page already had a session
  // with is refused before anything is sent, and a bootloader that already had one does not answer the handshake (T510
  // 2026-12-02) – so a fresh handshake proves a fresh download mode, whatever the browser reports about unplugging.
  let link;
  try {
    link = await openLink(usb, log, true);
  } catch (error: any) {
    if (error instanceof SameDownloadMode) throw new NeedsFreshMode("same download mode as the trial");
    throw new NeedsFreshMode(`no handshake (${String(error?.message || error)})`);
  }
  const { device, wire } = link;
  log("connection: fresh handshake, first session of this download mode");
  // Taking back an empty transfer still on its way (0.3.10, odin-heimdall.ts dropStray): WebUSB has no cancel for one transfer,
  // but releasing the interface aborts the transfers on its endpoints (WebUSB spec, releaseInterface); claiming it again sends
  // nothing to the device. Only if that does not end it: close the device (aborts every transfer) and connect again, the way
  // the writing resumes after the trial.
  const takeBack = [
    async () => {
      const claimed = usb.configuration?.interfaces.find((i) => i.claimed);
      if (!claimed) return;
      await usb.releaseInterface(claimed.interfaceNumber);
      await usb.claimInterface(claimed.interfaceNumber);
    },
    async () => {
      await device.transport.close(device.deviceOptions.timeout);
      await device.transport.connect(device.deviceOptions.timeout);
    },
  ];
  const odin = new HeimdallSession(device.transport, log, undefined, takeBack);
  const done: string[] = [];
  // A failed session ends without the reboot, with Heimdall's own wait; whatever the device says to it changes nothing.
  const giveUp = () => odin.end(false).catch(() => undefined);
  try {
    await odin.begin();
    const total = totalBytes(profile);
    await odin.totalBytes(total);
    const table = await device.getPitData();
    const pit: PitRead = { entries: table.entryCount, rows: table.entries.map((entry) => ({ name: entry.partitionName,
      identifier: entry.identifier, blocks: entry.blockCount, start: entry.blockSizeOrOffset })) };
    const plan = writePlan(profile, pit);
    if (!plan.ok) {
      await giveUp();
      throw new NotWritten(plan.why);
    }
    if (plan.steps.reduce((sum, step) => sum + step.size, 0) !== total) {
      await giveUp();
      throw new NotWritten(`total bytes ${total}`);
    }
    for (const [index, step] of plan.steps.entries()) {
      const blob = files.get(step.file);
      const entry = table.entries.find((e) => e.partitionName === step.partition);
      if (!blob || blob.size !== step.size || !entry) {
        await giveUp();
        if (!done.length) throw new NotWritten(`file ${step.file}`);
        throw new WriteFailed(`file ${step.file}`, step.partition, [...done]);
      }
      hooks.step?.(index, "writing");
      log(`write ${step.partition} (${step.file}, ${step.size} bytes)`);
      const before = wire.sent;
      try {
        await odin.writeFile(blob, entry);
      } catch (error: any) {
        const answer = describeAnswer(wire.last);
        log(`write ${step.partition} failed after ${wire.sent - before} bytes; last answer ${answer}`);
        await giveUp();
        throw new WriteFailed(String(error?.message || error), step.partition, [...done], wire.sent - before > OPENING_BYTES, answer);
      }
      done.push(step.partition);
      hooks.step?.(index, "done");
    }
    // The profile's last word: start the device (its ramdisk sets itself up from the payload), or stay in download mode.
    try {
      await odin.end(profile.after.reboot, END_AFTER_WRITE);
    } catch (error: any) {
      const answer = describeAnswer(wire.last);
      log(`end of session not confirmed; last answer ${answer}`);
      throw new WriteFailed(String(error?.message || error), SESSION_END, [...done], false, answer);
    }
    return plan.steps;
  } finally {
    await device.close().catch(() => undefined);
  }
}
