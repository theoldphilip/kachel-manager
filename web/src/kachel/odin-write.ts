// Kachel Manager: the one place that writes to a device (W4 stage 2, zentrale 2026-12-02; format v1 of kachel-installer-tool).
// It reads the device's partition table again in this very connection and writes only what writePlan (installer.ts) allows
// for that table: the partitions of the code's lists, in the code's order, boot last. Each file must be the one the profile
// names (size and sha256, checked in the browser before this is called, and its size again here). Of the Odin library it
// uses only: connect, begin a session, read the PIT, write one partition, end the session (with the reboot the profile asks
// for), close. A new partition table, an erase of userdata, raw sends or another packet size are never called
// (web/tests/kachel-installer-write.spec.ts reads this file to make sure).
import { describeAnswer, openLink } from "./odin-link";
import { writePlan, type InstallProfile, type WriteStep } from "./installer";
import type { PitRead } from "./odin-readonly";

export type StepState = "waiting" | "writing" | "done";
export type Hooks = { log?: (line: string) => void; step?: (index: number, state: StepState) => void };

/** The plan was refused on the device as it is now: nothing was written. */
export class NotWritten extends Error {}
/** A partition could not be written; `done` partitions before it were. `partial`: data of this partition had gone to the
 * device (more than the opening packets), so it is written in part, not refused at the start. `answer`: the device's last
 * answer as Odin reads it (describeAnswer). */
export class WriteFailed extends Error {
  constructor(message: string, readonly partition: string, readonly done: string[], readonly partial = false, readonly answer = "") { super(message); }
}
// More than this went to the device for one partition: its data was on its way, not only the packets that open the transfer.
const OPENING_BYTES = 64 * 1024;

/** Write Kachel OS to the device: `files` are the profile's files by name, already checked. Returns the steps written. */
export async function install(usb: USBDevice, profile: InstallProfile, files: Map<string, Blob>, hooks: Hooks = {}): Promise<WriteStep[]> {
  const log = hooks.log || (() => {});
  // After the trial the bootloader takes no second handshake: the connection resumes (odin-link.ts, Heimdall's --resume).
  const { device, wire } = await openLink(usb, log);
  const done: string[] = [];
  try {
    await device.beginSession();
    const table = await device.getPitData();
    const pit: PitRead = { entries: table.entryCount, rows: table.entries.map((entry) => ({ name: entry.partitionName,
      identifier: entry.identifier, blocks: entry.blockCount, start: entry.blockSizeOrOffset })) };
    const plan = writePlan(profile, pit);
    if (!plan.ok) {
      await device.endSession(false).catch(() => undefined);
      throw new NotWritten(plan.why);
    }
    for (const [index, step] of plan.steps.entries()) {
      const blob = files.get(step.file);
      if (!blob || blob.size !== step.size) {
        await device.endSession(false).catch(() => undefined);
        if (!done.length) throw new NotWritten(`file ${step.file}`);
        throw new WriteFailed(`file ${step.file}`, step.partition, [...done]);
      }
      hooks.step?.(index, "writing");
      const before = wire.sent;
      try {
        await device.flashPartition(step.partition, blob);
      } catch (error: any) {
        const answer = describeAnswer(wire.last);
        log(`write ${step.partition} failed after ${wire.sent - before} bytes; last answer ${answer}`);
        throw new WriteFailed(String(error?.message || error), step.partition, [...done], wire.sent - before > OPENING_BYTES, answer);
      }
      done.push(step.partition);
      hooks.step?.(index, "done");
    }
    // The profile's last word: start the device (its ramdisk sets itself up from the payload), or stay in download mode.
    if (profile.after.reboot) await device.reboot();
    else await device.endSession(false);
    return plan.steps;
  } finally {
    await device.close().catch(() => undefined);
  }
}
