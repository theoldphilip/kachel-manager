// Kachel Manager: what the Fire's installer does over adb while the tablet runs TWRP (K2 of PLAN-installer-fire-echo.md). NOT
// TESTED ON A TABLET YET. Fixed words only, like adb.ts: every command is a verb of TWRP below, the only argument is a
// partition of BACKUP, and nothing here writes to the tablet. The images go to the add-on and stay there (fire-backup.ts).
import type { AdbReader } from "./adb-webusb";
import { deviceId, FIRE } from "./fastboot";
import { sha256Hex } from "./installer";

/** What is saved (format v1, F) and how big it must be. */
export const BACKUP = { boot: FIRE.sizes.boot, recovery: 50331648 } as const;
export type Saved = keyof typeof BACKUP;
export const MIN_BATTERY = 50;

function path(partition: Saved): string {
  if (!Object.keys(BACKUP).includes(partition)) throw new Error(`partition not allowed: ${partition}`);
  return `/dev/block/by-name/${partition}`;
}

/** Every verb and the words it sends. Only `toFastboot` does anything: it starts the tablet's bootloader. */
export const TWRP = {
  model: () => ["getprop", "ro.product.device"],
  battery: () => ["cat", "/sys/class/power_supply/battery/capacity"],
  size: (partition: Saved) => ["blockdev", "--getsize64", path(partition)],
  sha256: (partition: Saved) => ["sha256sum", path(partition)],
  // cat and not dd: adb mixes what a program says on the side (dd's counts) into the bytes.
  read: (partition: Saved) => ["cat", path(partition)],
  toFastboot: () => ["reboot", "bootloader"],
};

/** Why the tablet is not taken; nothing was changed on it. */
export class TwrpRefused extends Error {
  constructor(readonly reason: "model" | "battery" | "size" | "read" | "serial", readonly detail: string) { super(`${reason}: ${detail}`); }
}

export type TwrpRead = { model: string; battery: number; device: string; images: { partition: Saved; blob: Blob; sha256: string }[] };

/** The checks and the reading, in this order: model, battery (at least 50 %), sizes, then every image, compared with the
 * sha256 the tablet itself makes of the partition. */
export async function readTwrp(link: AdbReader, log: (line: string) => void = () => {}, onProgress: (partition: Saved, bytes: number) => void = () => {}): Promise<TwrpRead> {
  const run = async (argv: string[]) => {
    const out = (await link.run(argv)).replace(/\r/g, "").trim();
    log(`$ ${argv.join(" ")}`);
    log(`  ${out.split("\n")[0].slice(0, 200)}`);
    return out;
  };
  const model = await run(TWRP.model());
  if (model !== FIRE.product) throw new TwrpRefused("model", model.slice(0, 60) || "–");
  const level = await run(TWRP.battery());
  const battery = /^\d{1,3}$/.test(level) ? Number(level) : -1;
  if (battery < MIN_BATTERY || battery > 100) throw new TwrpRefused("battery", battery >= 0 ? `${battery} %` : "–");
  const device = await deviceId(link.serial);
  if (!device) throw new TwrpRefused("serial", "–");
  const partitions = Object.keys(BACKUP) as Saved[];
  for (const partition of partitions) {
    const size = await run(TWRP.size(partition));
    if (size !== String(BACKUP[partition])) throw new TwrpRefused("size", `${partition} ${size.slice(0, 60)}`);
  }
  const images: TwrpRead["images"] = [];
  for (const partition of partitions) {
    const parts: BlobPart[] = [];
    let got = 0;
    log(`$ ${TWRP.read(partition).join(" ")}`);
    await link.read(TWRP.read(partition), (chunk) => {
      got += chunk.byteLength;
      if (got > BACKUP[partition]) throw new TwrpRefused("read", `${partition}: more than ${BACKUP[partition]} bytes`);
      parts.push(chunk.slice());
      onProgress(partition, got);
    });
    if (got !== BACKUP[partition]) throw new TwrpRefused("read", `${partition}: ${got} of ${BACKUP[partition]} bytes`);
    const blob = new Blob(parts);
    const sha256 = await sha256Hex(blob);
    const theirs = (await run(TWRP.sha256(partition))).split(/\s+/)[0];
    if (theirs !== sha256) throw new TwrpRefused("read", `${partition}: sha256`);
    images.push({ partition, blob, sha256 });
  }
  return { model, battery, device, images };
}

/** Start the tablet's bootloader (fastboot). The connection ends with it, so an error here says nothing. */
export async function toFastboot(link: AdbReader, log: (line: string) => void = () => {}): Promise<void> {
  log(`$ ${TWRP.toFastboot().join(" ")}`);
  await Promise.race([link.run(TWRP.toFastboot()).catch(() => ""), new Promise((done) => setTimeout(done, 3000))]);
}
