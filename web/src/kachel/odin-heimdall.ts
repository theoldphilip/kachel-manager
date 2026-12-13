// Kachel Manager 0.3.9: writing files the way Heimdall 2.0.2 does (Grimler's fork, tag v2.0.2: heimdall/source/BridgeManager.cpp
// BeginSession/SendFile/EndSession, FlashAction.cpp). T510 2026-12-13: Heimdall wrote cache-sparse16.img to CACHE; libmjolnir 0.7.4
// sent the same data, had the end of the last sequence confirmed, and then gave up on the end of the session after 15 s. libmjolnir
// differs from Heimdall where it counts: it ends the session after every partition (Heimdall: once, after all files), announces the
// last sequence with the file's bytes instead of its padded parts, sends the total bytes per file (Heimdall: once, for all files)
// and waits once with its own time (Heimdall: 3 s and five retries, 21.75 s). This file builds Heimdall's packets byte for byte and
// sends them in Heimdall's order over libmjolnir's USB transport; libmjolnir is still used to connect and to read the PIT.
// Only the packets named here exist: no PIT upload, no erase, no T-Flash.

import { bytesOf } from "./installer";

/** The USB pipe of libmjolnir's transport (WebUsbTransport.send/receive), read along by odin-link.ts. */
export type Pipe = { send(data: Uint8Array, timeout: number): Promise<void>; receive(length: number, timeout: number): Promise<Uint8Array> };
/** A PIT entry as libmjolnir reads it. */
export type Entry = { partitionName: string; binaryType: number; deviceType: number; identifier: number };

// BridgeManager.h: kDefaultTimeoutSend/Receive 3000, kDefaultTimeoutEmptyTransfer 100; the defaults of a session and the values
// after a FilePartSize (BridgeManager.cpp BeginSession: 1 MiB, 30 parts, 2 minutes).
export const HEIMDALL = {
  sendTimeout: 3000, receiveTimeout: 3000, emptyTimeout: 100, retries: 5, retryDelay: 250, beginSessionDelay: 3000,
  packetSize: 131072, sequenceLength: 800, sequenceTimeout: 30000,
  bigPacketSize: 1048576, bigSequenceLength: 30, bigSequenceTimeout: 120000,
} as const;

/** Heimdall's whole wait for one transfer (Send/ReceiveBulkTransfer): the first try and five retries, each with `timeout`, with
 * 250, 500 … 1250 ms between them. WebUSB cannot cancel a transfer, and a second one would take the answer the first is waiting
 * for, so this file waits that long on the one transfer instead. */
export function patience(timeout: number): number {
  const { retries, retryDelay } = HEIMDALL;
  return timeout * (retries + 1) + retryDelay * (retries * (retries + 1)) / 2;
}
/** The end of the session after the last file: Heimdall's wait is 21.75 s; the bootloader may still be busy with the file it was
 * sent last (T510 2026-12-13: the bar full, no red line, no answer within libmjolnir's 15 s). Waiting longer sends nothing more,
 * so the end of a session that wrote waits as long as Heimdall waits for the end of a sequence. */
export const END_AFTER_WRITE = HEIMDALL.bigSequenceTimeout;
/** How long an empty transfer is followed before it counts as lost (it is taken back long before). */
const STRAY_LIMIT = 600000;

// Packet types (ControlPacket.h, ResponsePacket.h) and requests.
export const SESSION = 0x64, FILE_TRANSFER = 0x66, END_SESSION = 0x67, SEND_FILE_PART = 0x00;
const BEGIN = 0, TOTAL_BYTES = 2, FILE_PART_SIZE = 5;            // SessionSetupPacket.h
const FLASH = 0, PART = 2, END = 3;                              // FileTransferPacket.h
const END_SESSION_REQUEST = 0, REBOOT = 1;                       // EndSessionPacket.h
const DESTINATION_PHONE = 0, DESTINATION_MODEM = 1;              // EndFileTransferPacket.h
const MODEM = 1;                                                 // PitEntry: kBinaryTypeCommunicationProcessor
// Empty transfers around a packet (BridgeManager.h kEmptyTransfer*).
const NONE = 0, BEFORE = 1, AFTER = 2;

/** A control packet: 1024 bytes, little-endian 32-bit integers from offset 0 (OutboundPacket::PackInteger). */
export function control(...ints: number[]): Uint8Array {
  const bytes = new Uint8Array(1024);
  const view = new DataView(bytes.buffer);
  ints.forEach((value, i) => view.setUint32(i * 4, value >>> 0, true));
  return bytes;
}

/** How Heimdall cuts a file (SendFile): sequences of up to `length` parts of `packet` bytes, the last part padded with zeros. Each
 * sequence is announced with all its parts (`announced`); its end packet names the bytes of the file in it (`effective`). */
export function sequences(fileSize: number, packet: number, length: number): { parts: number; announced: number; effective: number; last: boolean }[] {
  const full = length * packet;
  let count = Math.floor(fileSize / full);
  let lastSize = length;
  const partial = fileSize % packet;
  if (fileSize % full !== 0) {
    count += 1;
    lastSize = Math.floor((fileSize % full) / packet);
    if (partial !== 0) lastSize += 1;
  }
  const out = [];
  for (let i = 0; i < count; i++) {
    const last = i === count - 1;
    const parts = last ? lastSize : length;
    const announced = parts * packet;
    const effective = last && partial !== 0 ? packet * (lastSize - 1) + partial : announced;
    out.push({ parts, announced, effective, last });
  }
  return out;
}

/** The device answered with another packet than the one asked for. */
export class OdinAnswer extends Error {}

/** The pause after the session begins (Heimdall: Sleep(3000)); tests replace it. */
export const timing = { sleep: (ms: number) => new Promise<void>((done) => setTimeout(done, ms)) };

/** One Odin session the way Heimdall runs it: begin, total bytes, the files, end. */
export class HeimdallSession {
  packetSize: number = HEIMDALL.packetSize;
  sequenceLength: number = HEIMDALL.sequenceLength;
  sequenceTimeout: number = HEIMDALL.sequenceTimeout;

  /** An empty transfer sent after a packet that the device had not taken within 100 ms (0.3.10). */
  private stray: { what: string; settled: () => boolean; done: Promise<void> } | null = null;
  /** Empty transfers the device did not take within 100 ms, for the log and the tests. */
  lateEmpty: string[] = [];

  /** `cancel`: ways to take back a transfer still waiting on the way to the device, tried in order (odin-write.ts: release
   * and claim the interface, then close and connect). */
  constructor(private pipe: Pipe, private log: (line: string) => void = () => {}, private wait: (ms: number) => Promise<void> = (ms) => timing.sleep(ms),
    private cancel: (() => Promise<void>)[] = []) {}

  /** Heimdall's empty transfer: libusb_bulk_transfer with 100 ms. When it times out, libusb cancels it (io.c handle_timeout →
   * libusb_cancel_transfer): the device never gets it. WebUSB cannot cancel one transfer; libmjolnir's timeoutPromise only
   * stops waiting, the transfer stays queued and reaches the device whenever it reads again. Here it is sent with a long
   * timeout, so its end can be seen, and given 100 ms like in Heimdall. */
  private async empty(what: string): Promise<{ what: string; settled: () => boolean; done: Promise<void> }> {
    let settled = false;
    const done = this.pipe.send(new Uint8Array(0), STRAY_LIMIT).then(() => { settled = true; }, () => { settled = true; });
    let timer: ReturnType<typeof setTimeout> | undefined;
    await Promise.race([done, new Promise<void>((ready) => { timer = setTimeout(ready, HEIMDALL.emptyTimeout); })]);
    clearTimeout(timer);
    if (!settled) { this.lateEmpty.push(what); this.log(`empty transfer ${what}: not taken within ${HEIMDALL.emptyTimeout} ms`); }
    return { what, settled: () => settled, done };
  }

  /** An empty transfer after the last packet that is still waiting would reach the device in front of the next packet, in a
   * place where Heimdall's device never sees one (libusb cancelled it). Take it back first, as libusb does. */
  private async dropStray() {
    const stray = this.stray;
    this.stray = null;
    if (!stray || stray.settled()) return;
    this.log(`empty transfer ${stray.what} still waiting: taken back before the next packet, as libusb does`);
    for (const way of this.cancel) {
      await way().catch((error) => this.log(`taking back failed: ${String(error?.message || error)}`));
      await Promise.race([stray.done, new Promise((ready) => setTimeout(ready, 500))]);
      if (stray.settled()) return;
    }
    if (!stray.settled()) this.log(`empty transfer ${stray.what} could not be taken back`);
  }

  /** SendPacket: empty transfers before/after are allowed to fail (Heimdall: "Continuing anyway"). */
  private async sendPacket(data: Uint8Array, flags = AFTER, timeout: number = HEIMDALL.sendTimeout, name = "packet") {
    await this.dropStray();
    // A late empty transfer before a packet still reaches the device in front of it, where Heimdall puts it.
    if (flags & BEFORE) await this.empty(`before ${name}`);
    await this.pipe.send(data, patience(timeout));
    if (flags & AFTER) {
      const after = await this.empty(`after ${name}`);
      if (!after.settled()) this.stray = after;
    }
  }

  /** ReceivePacket of an 8-byte response: its type must be `type`; returns its second word (result, part index). */
  private async receive(type: number, wait: number = patience(HEIMDALL.receiveTimeout)): Promise<number> {
    const bytes = await this.pipe.receive(8, wait);
    if (bytes.byteLength !== 8) throw new OdinAnswer(`answer of ${bytes.byteLength} bytes, expected 8`);
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const got = view.getUint32(0, true);
    if (got !== type) throw new OdinAnswer(`answer type ${got} (0x${got.toString(16)}), expected 0x${type.toString(16)}`);
    return view.getInt32(4, true);
  }

  /** BridgeManager::BeginSession: begin, 3 s, then 1 MiB parts if the device can change the part size. */
  async begin() {
    await this.sendPacket(control(SESSION, BEGIN, 4), AFTER, undefined, "BeginSession");
    const defaultPacketSize = await this.receive(SESSION);
    await this.wait(HEIMDALL.beginSessionDelay);
    if (defaultPacketSize !== 0) {
      this.sequenceTimeout = HEIMDALL.bigSequenceTimeout;
      this.packetSize = HEIMDALL.bigPacketSize;
      this.sequenceLength = HEIMDALL.bigSequenceLength;
      await this.sendPacket(control(SESSION, FILE_PART_SIZE, this.packetSize), AFTER, undefined, "FilePartSize");
      const result = await this.receive(SESSION);
      if (result !== 0) throw new OdinAnswer(`file part size answer ${result}, expected 0`);
    }
    this.log(`session begun: parts of ${this.packetSize} bytes, ${this.sequenceLength} per sequence`);
  }

  /** FlashAction.cpp sendTotalTransferSize: once, the sum of all files of this session. */
  async totalBytes(total: number) {
    await this.sendPacket(control(SESSION, TOTAL_BYTES, total % 2 ** 32, Math.floor(total / 2 ** 32)), AFTER, undefined, "TotalBytes");
    const result = await this.receive(SESSION);
    if (result !== 0) throw new OdinAnswer(`total bytes answer ${result}, expected 0`);
    this.log(`total bytes ${total}`);
  }

  /** BridgeManager::SendFile. */
  async writeFile(blob: Blob, entry: Entry) {
    await this.sendPacket(control(FILE_TRANSFER, FLASH), AFTER, undefined, "FileTransfer");
    await this.receive(FILE_TRANSFER);
    const plan = sequences(blob.size, this.packetSize, this.sequenceLength);
    let offset = 0;
    for (const [index, sequence] of plan.entries()) {
      this.log(`sending sequence ${index + 1} of ${plan.length} (${sequence.parts} parts, ${sequence.effective} bytes)`);
      await this.sendPacket(control(FILE_TRANSFER, PART, sequence.announced), AFTER, undefined, `FlashPart ${index + 1}`);
      await this.receive(FILE_TRANSFER);
      for (let part = 0; part < sequence.parts; part++) {
        const data = new Uint8Array(this.packetSize);                           // SendFilePartPacket: zeros, then fread
        data.set(new Uint8Array(await bytesOf(blob.slice(offset, offset + this.packetSize))));
        offset += this.packetSize;
        await this.sendPacket(data, part === 0 ? NONE : BEFORE, undefined, `part ${part + 1}`);
        const index = await this.receive(SEND_FILE_PART);
        if (index !== part) throw new OdinAnswer(`expected file part index ${part}, received ${index}`);
      }
      const end = entry.binaryType === MODEM
        ? control(FILE_TRANSFER, END, DESTINATION_MODEM, sequence.effective, 0, entry.deviceType, sequence.last ? 1 : 0)
        : control(FILE_TRANSFER, END, DESTINATION_PHONE, sequence.effective, 0, entry.deviceType, entry.identifier, sequence.last ? 1 : 0);
      await this.sendPacket(end, BEFORE | AFTER, undefined, `End ${index + 1}${sequence.last ? " (last)" : ""}`);
      await this.receive(FILE_TRANSFER, patience(this.sequenceTimeout));
    }
  }

  /** BridgeManager::EndSession: end the session, then, if asked, the reboot. `wait`: how long to wait for the end's answer. */
  async end(reboot: boolean, wait: number = patience(HEIMDALL.receiveTimeout)) {
    this.log("ending session");
    await this.sendPacket(control(END_SESSION, END_SESSION_REQUEST), AFTER, undefined, "EndSession");
    await this.receive(END_SESSION, wait);
    if (reboot) {
      this.log("rebooting device");
      await this.sendPacket(control(END_SESSION, REBOOT), AFTER, undefined, "Reboot");
      await this.receive(END_SESSION);
    }
  }
}
