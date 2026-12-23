// Kachel Manager: fastboot over WebUSB for the Fire HD 8 Plus (board fire8, kaeru), K1 of PLAN-installer-fire-echo.md. NOT
// TESTED ON A TABLET YET. The one file that speaks fastboot, and only these fixed commands: getvar (GETVARS), download,
// flash (cache and boot) and reboot. There is no way to pass a command in from outside, and none that erases, locks or
// unlocks anything (web/tests/kachel-fastboot.spec.ts reads this file to make sure).
//
// `installFire` reads the tablet again in the connection that writes and compares it with the values here in the code
// (FIRE); one difference, and nothing is written. The protocol is small, so it is our own instead of a library: fastboot.js
// (MIT) brings unpacking, sparse images and free commands, none of which may be here.
//
// The protocol (AOSP system/core/fastboot/README.md): a command is one packet of at most 64 bytes; the device answers with
// packets that start with INFO/TEXT (more follows), OKAY, FAIL or DATA<8 hex digits> (send me that many bytes).
import { bytesOf, neverHit, sha256Hex, type InstallProfile } from "./installer";

/** What the tablet must be, whatever a profile says; the same values as kachel_installer.FASTBOOT in the add-on. */
export const FIRE = {
  board: "fire8", usb: { vendorId: 0x1949, productId: 0x0650 }, product: "raspite",
  sizes: { cache: 0x21c00000, boot: 0x2000000 }, maxDownload: 0x8000000,
} as const;
/** What may be written, in this order: the payload first, boot last. */
export const FIRE_ORDER = ["cache", "boot"] as const;
export type FirePartition = (typeof FIRE_ORDER)[number];
export const BUILT = "boot.built";

const GETVARS = ["product", "unlocked", "kaeru-version", "max-download-size", "serialno", "partition-size:boot", "partition-size:cache"] as const;
export type Getvar = (typeof GETVARS)[number];

/** How long an answer may take, in ms: a variable, the end of a download, writing 540 MiB at most. */
export const patience = { answer: 10_000, download: 60_000, flash: 600_000, reboot: 5_000 };
const PIECE = 1 << 20;

/** The device said FAIL; `reason` is its own text. */
export class FastbootRefused extends Error { constructor(readonly reason: string) { super(reason || "FAIL"); } }
/** The connection broke, or the device answered something that is no fastboot. */
export class FastbootBroken extends Error {}
/** Nothing was written in this session. `rows`: what did not fit. */
export class FireNotWritten extends Error {
  constructor(message: string, readonly rows: FireRow[] = []) { super(message); }
}
/** Writing stopped: `done` were confirmed; `partition` is as before (`touched` false: its data had only gone to the tablet's
 * memory) or in an unknown state (`touched` true: the tablet had been told to write it). */
export class FireWriteFailed extends Error {
  constructor(message: string, readonly partition: FirePartition, readonly done: FirePartition[], readonly touched: boolean) { super(message); }
}

type Log = (line: string) => void;

export class Fastboot {
  #usb: USBDevice; #log: Log; #interface = 0; #in = 0; #out = 0; #packet = 512; #broken = false;
  private constructor(usb: USBDevice, log: Log) { this.#usb = usb; this.#log = log; }

  /** Open the device the browser's chooser gave: its fastboot interface (ff/42/03), claimed for this page. */
  static async open(usb: USBDevice, log: Log = () => {}): Promise<Fastboot> {
    if (usb.vendorId !== FIRE.usb.vendorId || usb.productId !== FIRE.usb.productId) throw new FastbootBroken("not the fastboot of this tablet (USB id)");
    const self = new Fastboot(usb, log);
    try {
      if (!usb.opened) await usb.open();
      if (!usb.configuration) await usb.selectConfiguration(1);
      for (const one of usb.configuration?.interfaces || []) {
        const alt = one.alternates.find((a) => a.interfaceClass === 0xff && a.interfaceSubclass === 0x42 && a.interfaceProtocol === 0x03);
        const input = alt?.endpoints.find((e) => e.type === "bulk" && e.direction === "in");
        const output = alt?.endpoints.find((e) => e.type === "bulk" && e.direction === "out");
        if (!alt || !input || !output) continue;
        await usb.claimInterface(one.interfaceNumber);
        if (one.alternate?.alternateSetting !== alt.alternateSetting) await usb.selectAlternateInterface(one.interfaceNumber, alt.alternateSetting);
        self.#interface = one.interfaceNumber; self.#in = input.endpointNumber; self.#out = output.endpointNumber;
        self.#packet = Math.max(512, input.packetSize);
        return self;
      }
      throw new FastbootBroken("no fastboot interface");
    } catch (error: any) {
      await usb.close().catch(() => undefined);
      throw error instanceof FastbootBroken ? error : new FastbootBroken(String(error?.message || error));
    }
  }

  async close(): Promise<void> {
    await this.#usb.releaseInterface(this.#interface).catch(() => undefined);
    await this.#usb.close().catch(() => undefined);
  }

  async #timed<T>(work: Promise<T>, ms: number, what: string): Promise<T> {
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      return await Promise.race([work, new Promise<never>((_, failed) => {
        timer = setTimeout(() => failed(new FastbootBroken(`${what}: no answer in ${Math.round(ms / 1000)} s`)), ms);
      })]);
    } catch (error: any) {
      // A transfer that failed or is still pending: what the device says next cannot be told apart any more.
      this.#broken = true;
      throw error instanceof FastbootBroken ? error : new FastbootBroken(`${what}: ${String(error?.message || error)}`);
    } finally { clearTimeout(timer); }
  }

  async #send(bytes: Uint8Array<ArrayBuffer>, ms: number, what: string): Promise<void> {
    if (this.#broken) throw new FastbootBroken(`${what}: the connection broke before`);
    const sent = await this.#timed(this.#usb.transferOut(this.#out, bytes), ms, what);
    if (sent.status !== "ok" || sent.bytesWritten !== bytes.byteLength) {
      this.#broken = true;
      throw new FastbootBroken(`${what}: USB ${sent.status}, ${sent.bytesWritten} of ${bytes.byteLength} bytes`);
    }
  }

  /** The device's answer: the text after OKAY, or the size after DATA (only where one is expected). */
  async #answer(ms: number, what: string, data = false): Promise<string> {
    for (let lines = 0; lines < 500; lines++) {
      const got = await this.#timed(this.#usb.transferIn(this.#in, this.#packet), ms, what);
      const text = new TextDecoder().decode(got.data);
      const kind = text.slice(0, 4);
      const rest = text.slice(4).replace(/\0+$/, "").trim();
      if (got.status !== "ok") break;
      if (kind === "INFO" || kind === "TEXT") { this.#log(`  ${rest}`); continue; }
      if (kind === "FAIL") throw new FastbootRefused(rest);
      if (kind === (data ? "DATA" : "OKAY")) return rest;
      break;
    }
    this.#broken = true;
    throw new FastbootBroken(`${what}: an answer that is no fastboot`);
  }

  /** The only place a command is sent from, and only by the methods below. */
  async #command(words: string, ms: number, data = false): Promise<string> {
    const bytes = new TextEncoder().encode(words);
    if (bytes.byteLength > 64) throw new FastbootBroken("command too long");
    await this.#send(bytes, patience.answer, words);
    return this.#answer(ms, words, data);
  }

  /** A variable's value, or null when the tablet does not know it. The serial number never goes to the log. */
  async getvar(name: Getvar): Promise<string | null> {
    if (!GETVARS.includes(name)) throw new FastbootBroken(`variable not allowed: ${name}`);
    try {
      const value = await this.#command(`getvar:${name}`, patience.answer);
      this.#log(`${name}: ${name === "serialno" ? "(…)" : value || "–"}`);
      return value || null;
    } catch (error) {
      if (!(error instanceof FastbootRefused)) throw error;
      this.#log(`${name}: –`);
      return null;
    }
  }

  /** Send a file to the tablet's memory. Nothing is written by this. */
  async download(file: Blob, onProgress: (sent: number) => void = () => {}): Promise<void> {
    if (!file.size || file.size > FIRE.maxDownload) throw new FastbootBroken(`download of ${file.size} bytes not allowed`);
    const hex = file.size.toString(16).padStart(8, "0");
    const room = await this.#command(`download:${hex}`, patience.answer, true);
    if (!/^[0-9a-f]{8}$/i.test(room) || parseInt(room, 16) !== file.size) {
      this.#broken = true;
      throw new FastbootBroken(`download: the tablet expects ${room} instead of ${hex}`);
    }
    for (let at = 0; at < file.size; at += PIECE) {
      await this.#send(new Uint8Array(await bytesOf(file.slice(at, at + PIECE))), patience.download, "download");
      onProgress(Math.min(at + PIECE, file.size));
    }
    await this.#answer(patience.download, "download");
  }

  /** Write what was downloaded to one of the two partitions of the code. */
  async flash(partition: FirePartition): Promise<void> {
    if (!FIRE_ORDER.includes(partition) || neverHit(partition)) throw new FastbootBroken(`partition not allowed: ${partition}`);
    await this.#command(`flash:${partition}`, patience.flash);
  }

  async reboot(): Promise<void> { await this.#command("reboot", patience.reboot); }
}

/** The tablet as fastboot describes it; `device`: a hash of its serial number (deviceId), never the number itself. */
export type FireRead = { product: string | null; unlocked: string | null; kaeru: string | null; maxDownload: number | null;
  boot: number | null; cache: number | null; device: string | null };
export type FireRow = { name: string; want: string; got: string; ok: boolean };

/** A size as fastboot says it: hex, with or without 0x (kaeru says `21c00000`). */
export function hexSize(text: string | null | undefined): number | null {
  const found = /^(?:0x)?([0-9a-f]{1,12})$/i.exec((text || "").trim());
  return found ? parseInt(found[1], 16) : null;
}

/** A tablet's name for the add-on: a hash of its serial number, which adb (TWRP) and fastboot both say. */
export async function deviceId(serial: string | null | undefined): Promise<string | null> {
  const clean = (serial || "").trim().toUpperCase();
  return clean ? (await sha256Hex(new Blob([`kachel-fire:${clean}`]))).slice(0, 32) : null;
}

export async function readFire(fastboot: Fastboot): Promise<FireRead> {
  const product = await fastboot.getvar("product");
  const unlocked = await fastboot.getvar("unlocked");
  const kaeru = await fastboot.getvar("kaeru-version");
  const maxDownload = hexSize(await fastboot.getvar("max-download-size"));
  const boot = hexSize(await fastboot.getvar("partition-size:boot"));
  const cache = hexSize(await fastboot.getvar("partition-size:cache"));
  return { product, unlocked, kaeru, maxDownload, boot, cache, device: await deviceId(await fastboot.getvar("serialno")) };
}

/** The tablet against the code, and against the tablet whose boot was saved. Every row must be ok before anything is written. */
export function compareFire(read: FireRead, device: string, largest = 0): { ok: boolean; rows: FireRow[] } {
  const hex = (n: number | null) => (n === null ? "–" : `0x${n.toString(16)}`);
  const room = Math.min(read.maxDownload ?? 0, FIRE.maxDownload);
  const rows: FireRow[] = [
    { name: "product", want: FIRE.product, got: read.product ?? "–", ok: read.product === FIRE.product },
    { name: "unlocked", want: "yes", got: read.unlocked ?? "–", ok: read.unlocked === "yes" },
    { name: "kaeru-version", want: "✓", got: read.kaeru ?? "–", ok: Boolean(read.kaeru) },
    { name: "partition-size:cache", want: hex(FIRE.sizes.cache), got: hex(read.cache), ok: read.cache === FIRE.sizes.cache },
    { name: "partition-size:boot", want: hex(FIRE.sizes.boot), got: hex(read.boot), ok: read.boot === FIRE.sizes.boot },
    { name: "max-download-size", want: `≥ ${hex(Math.max(largest, FIRE.sizes.boot))}`, got: hex(read.maxDownload), ok: room >= Math.max(largest, FIRE.sizes.boot) },
    { name: "device", want: device.slice(0, 8), got: read.device?.slice(0, 8) ?? "–", ok: Boolean(read.device) && read.device === device },
  ];
  return { ok: rows.every((row) => row.ok), rows };
}

export type FireStep = { partition: FirePartition; file: string; size: number; sha256: string };
/** The boot the add-on built for one tablet (kachel_installer_fire.build). */
export type BuiltBoot = { sha256: string; size: number; device: string; version: string; backup: string; channel: string };

/** What is written: exactly cache from the profile and then the built boot, or why nothing is. */
export function firePlan(profile: InstallProfile, built: BuiltBoot): { ok: true; steps: FireStep[] } | { ok: false; why: string } {
  if (profile.board !== FIRE.board || profile.protocol !== "fastboot") return { ok: false, why: `${profile.board} ${profile.protocol}` };
  const names = profile.write.map((item) => item.partition);
  if (names.join(",") !== FIRE_ORDER.join(",")) return { ok: false, why: `write ${names.join(",")}` };
  if (names.some((name) => neverHit(name) || (profile.never || []).includes(name))) return { ok: false, why: "never" };
  if (built.version !== profile.version) return { ok: false, why: `boot built for ${built.version}` };
  const [cache, boot] = profile.write;
  const file = profile.files[cache.file];
  if (!file || !(file.size > 0) || file.size > Math.min(FIRE.maxDownload, FIRE.sizes.cache, cache.max_size)) return { ok: false, why: `size of ${cache.file}` };
  if (boot.file !== BUILT || built.size !== FIRE.sizes.boot) return { ok: false, why: "size of boot" };
  for (const sha of [file.sha256, built.sha256]) if (!/^[0-9a-f]{64}$/.test(sha)) return { ok: false, why: "sha256" };
  return { ok: true, steps: [{ partition: "cache", file: cache.file, size: file.size, sha256: file.sha256 },
    { partition: "boot", file: BUILT, size: built.size, sha256: built.sha256 }] };
}

/** Only read the tablet and compare it (the trial). */
export async function checkFire(usb: USBDevice, device: string, log: Log = () => {}): Promise<{ ok: boolean; rows: FireRow[] }> {
  const fastboot = await Fastboot.open(usb, log);
  try { return compareFire(await readFire(fastboot), device); } finally { await fastboot.close(); }
}

export type FireHooks = { log?: Log; step?: (index: number, state: "sending" | "writing" | "done", sent: number) => void };

/** Write Kachel OS: check the files, read and compare the tablet, then cache and boot, then start it. Resolves with whether
 * the tablet confirmed the restart; throws FireNotWritten or FireWriteFailed. */
export async function installFire(usb: USBDevice, profile: InstallProfile, built: BuiltBoot, files: Map<string, Blob>, hooks: FireHooks = {}): Promise<{ restarted: boolean }> {
  const log = hooks.log || (() => {});
  const plan = firePlan(profile, built);
  if (!plan.ok) throw new FireNotWritten(plan.why);
  for (const step of plan.steps) {
    const blob = files.get(step.file);
    if (!blob || blob.size !== step.size || (await sha256Hex(blob)) !== step.sha256) throw new FireNotWritten(`${step.file}: size or sha256`);
  }
  let fastboot: Fastboot;
  try { fastboot = await Fastboot.open(usb, log); } catch (error: any) { throw new FireNotWritten(String(error?.message || error)); }
  const done: FirePartition[] = [];
  try {
    let found;
    try { found = compareFire(await readFire(fastboot), built.device, Math.max(...plan.steps.map((step) => step.size))); }
    catch (error: any) { throw new FireNotWritten(String(error?.message || error)); }
    if (!found.ok) throw new FireNotWritten(found.rows.filter((row) => !row.ok).map((row) => `${row.name}: ${row.got}`).join(", "), found.rows);
    for (const [index, step] of plan.steps.entries()) {
      let touched = false;
      try {
        log(`download ${step.file} (${step.size} bytes)`);
        hooks.step?.(index, "sending", 0);
        await fastboot.download(files.get(step.file)!, (sent) => hooks.step?.(index, "sending", sent));
        log(`flash ${step.partition}`);
        hooks.step?.(index, "writing", step.size);
        touched = true;
        await fastboot.flash(step.partition);
      } catch (error: any) {
        const why = String(error?.message || error);
        log(`${step.partition} failed: ${why}`);
        if (!touched && !done.length) throw new FireNotWritten(why);
        throw new FireWriteFailed(why, step.partition, [...done], touched);
      }
      done.push(step.partition);
      hooks.step?.(index, "done", step.size);
      log(`${step.partition} written`);
    }
    try {
      await fastboot.reboot();
      return { restarted: true };
    } catch (error: any) {
      log(`reboot not confirmed: ${String(error?.message || error)}`);
      return { restarted: false };
    }
  } finally { await fastboot.close(); }
}
