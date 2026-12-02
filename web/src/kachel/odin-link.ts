// Kachel Manager: the connection to a Samsung device in download mode, shared by the trial (odin-readonly.ts) and the writing
// (odin-write.ts). A Samsung bootloader takes the Odin handshake ("ODIN" → "LOKE") once per download mode: after a session
// that ended without a reboot it does not answer it again, and a second connection that shakes hands waits in vain ("unable
// to receive packet from device", T510 2026-12-02, trial then install). Heimdall calls the way on "--resume": connect, leave
// the handshake out, begin a new session. The library (libmjolnir 0.7.4) always shakes hands in initialize(), so this file
// remembers, per USB device of this page, whether it already did. A device plugged in again or started anew is a new
// USBDevice object for the browser, and gets the handshake again: that matches the bootloader's state.
import { OdinDevice } from "@lineageos-infra/libmjolnir";

const shaken = new WeakSet<USBDevice>();

export type Link = { device: OdinDevice; resumed: boolean };

/** Open the device: the handshake the first time this page talks to it, a resumed connection after that. */
export async function openLink(usb: USBDevice, log: (line: string) => void = () => {}): Promise<Link> {
  const device = new OdinDevice(usb, { timeout: 15000, logging: false, logger: (_level, ...data) => log(data.map(String).join(" ")) });
  try {
    if (shaken.has(usb)) {
      await device.transport.connect(device.deviceOptions.timeout);
      log("resume: connected without a new handshake");
      return { device, resumed: true };
    }
    await device.initialize();
  } catch (error) {
    // Let go of the device, so the next attempt can claim it.
    await device.close().catch(() => undefined);
    throw error;
  }
  shaken.add(usb);
  return { device, resumed: false };
}

/** For tests: forget the devices this page shook hands with. */
export function forgetLinks(...devices: USBDevice[]) {
  for (const usb of devices) shaken.delete(usb);
}
