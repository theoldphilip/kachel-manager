// Kachel Manager: the one file that talks adb to a device over WebUSB (Tango, @yume-chan/adb, MIT). It connects and runs
// what adb.ts built; it builds no command of its own. The browser keeps its adb key (RSA) in its own storage
// (IndexedDB, AdbWebCredentialStore), never in the add-on (Philip, P1): the tablet asks once "Allow USB debugging?".
// Loaded only by the Kachel light page (dynamic import), so the rest of the editor stays without it.
import { Adb, AdbDaemonTransport } from "@yume-chan/adb";
import AdbWebCredentialStore from "@yume-chan/adb-credential-web";
import { AdbDaemonWebUsbDevice, AdbDaemonWebUsbDeviceManager } from "@yume-chan/adb-daemon-webusb";
import type { AdbLink } from "./adb";

/** A connection that also gives a command's raw output, for images (adb-twrp.ts). */
export interface AdbReader extends AdbLink {
  read(argv: readonly string[], sink: (chunk: Uint8Array) => void): Promise<void>;
}

/** Why connecting failed, for the page to say it in words: none chosen, held by another adb, or anything else. */
export class AdbConnectError extends Error {
  constructor(public reason: "no_device" | "busy" | "no_usb" | "other", message: string = reason) { super(message); }
}

/** Ask the browser for the device (its own chooser), connect and authenticate. */
export const connect = (): Promise<AdbLink> => open();
/** The same for a tablet in TWRP, only the USB ids of the profile's `prepare` offered. */
export const connectTwrp = (filters: USBDeviceFilter[]): Promise<AdbReader> => open(filters);

async function open(filters?: USBDeviceFilter[]): Promise<AdbReader> {
  const manager = AdbDaemonWebUsbDeviceManager.BROWSER;
  if (!manager) throw new AdbConnectError("no_usb");
  let device;
  try {
    device = await manager.requestDevice(filters ? { filters } : undefined);
  } catch (error: any) {
    if (error?.name === "NotFoundError") throw new AdbConnectError("no_device");
    throw new AdbConnectError("other", String(error?.message || error));
  }
  if (!device) throw new AdbConnectError("no_device");
  let connection;
  try {
    connection = await device.connect();
  } catch (error: any) {
    if (error instanceof AdbDaemonWebUsbDevice.DeviceBusyError) throw new AdbConnectError("busy");
    throw new AdbConnectError("other", String(error?.message || error));
  }
  const transport = await AdbDaemonTransport.authenticate({
    serial: device.serial, connection, credentialStore: new AdbWebCredentialStore("Kachel Manager"),
  });
  const adb = new Adb(transport);
  return {
    serial: device.serial,
    run: (argv) => adb.subprocess.noneProtocol.spawnWaitText(argv),
    read: async (argv, sink) => {
      const reader = (await adb.subprocess.noneProtocol.spawn(argv)).output.getReader();
      try {
        for (;;) {
          const { done, value } = await reader.read();
          if (done) return;
          sink(value);
        }
      } finally { await reader.cancel().catch(() => undefined); }
    },
    close: () => adb.close(),
  };
}
