// Kachel Manager: the connection to a Samsung device in download mode, shared by the trial (odin-readonly.ts) and the writing
// (odin-write.ts). A Samsung bootloader takes the Odin handshake ("ODIN" → "LOKE") once per download mode: after a session
// that ended without a reboot it does not answer it again, and a second connection that shakes hands waits in vain ("unable
// to receive packet from device", T510 2026-12-02, trial then install). Heimdall calls the way on "--resume": connect, leave
// the handshake out, begin a new session. The library (libmjolnir 0.7.4) always shakes hands in initialize(), so this file
// remembers, per USB device of this page, whether it already did. A device plugged in again or started anew is a new
// USBDevice object for the browser, and gets the handshake again: that matches the bootloader's state.
import { OdinDevice } from "@lineageos-infra/libmjolnir";

const shaken = new WeakSet<USBDevice>();

/** What went over the wire, read along (0.3.8, T510 CACHE abort 2026-12-02): the library logs a received packet before it
 * fills in its bytes, so the answer that did not fit was never seen. `sent` counts the bytes sent, `last` holds the last
 * answer received. Nothing here changes what is sent or received. */
export type Wire = { sent: number; last: Uint8Array | null };
export type Link = { device: OdinDevice; resumed: boolean; wire: Wire };

/** The last answer as Odin reads it: its first word (the response type, little endian) and its first bytes in hex. */
export function describeAnswer(bytes: Uint8Array | null): string {
  if (!bytes || !bytes.length) return "none";
  const type = bytes.length >= 4 ? (bytes[0] | (bytes[1] << 8) | (bytes[2] << 16) | (bytes[3] << 24)) >>> 0 : null;
  const hex = [...bytes.slice(0, 16)].map((b) => b.toString(16).padStart(2, "0")).join(" ");
  return `${type === null ? "" : `type ${type} (0x${type.toString(16)}), `}${bytes.length} bytes: ${hex}`;
}

/** This page already shook hands with this very USBDevice: it is still in the download mode of that session (a device that
 * left and entered download mode again is a new USBDevice for the browser). */
export function hadSession(usb: USBDevice): boolean {
  return shaken.has(usb);
}

/** The writing found a device of a download mode in which a session already ran (0.3.12): nothing was sent. */
export class SameDownloadMode extends Error {}

/** Open the device: the handshake the first time this page talks to it, a resumed connection after that. `fresh` (the
 * writing, 0.3.12): never resume – a device this page already had a session with is refused before anything is sent. */
export async function openLink(usb: USBDevice, log: (line: string) => void = () => {}, fresh = false): Promise<Link> {
  if (fresh && shaken.has(usb)) {
    log("refused: a session already ran in this download mode (no resume for the writing)");
    throw new SameDownloadMode("a session already ran in this download mode");
  }
  const device = new OdinDevice(usb, { timeout: 15000, logging: false, logger: (_level, ...data) => log(data.map(String).join(" ")) });
  const wire: Wire = { sent: 0, last: null };
  const transport = device.transport;
  const send = transport.send.bind(transport), receive = transport.receive.bind(transport);
  transport.send = async (data, timeout) => { await send(data, timeout); wire.sent += data.byteLength; };
  transport.receive = async (length, timeout) => { const bytes = await receive(length, timeout); wire.last = bytes; return bytes; };
  try {
    if (shaken.has(usb)) {
      await device.transport.connect(device.deviceOptions.timeout);
      log("resume: connected without a new handshake (a session already ran in this download mode)");
      return { device, resumed: true, wire };
    }
    log("fresh handshake: ODIN → LOKE");
    await device.initialize();
    log("fresh handshake: done");
  } catch (error) {
    // Let go of the device, so the next attempt can claim it.
    await device.close().catch(() => undefined);
    throw error;
  }
  shaken.add(usb);
  return { device, resumed: false, wire };
}

/** For tests: forget the devices this page shook hands with. */
export function forgetLinks(...devices: USBDevice[]) {
  for (const usb of devices) shaken.delete(usb);
}
