// Kachel Manager: what the installer page decides, without a device (Spur K, format v1 of kachel-installer-tool,
// ~/kachel-installer/STAND.md "Formate v1 – FESTGELEGT"). The lists here are the same as the add-on's
// (screen_manager/app/kachel_installer.py) and win over the profile: the profile can only make them smaller.
import type { PitRead } from "./odin-readonly";

export type Text = string | { de?: string; en?: string };
export type Step = { text: Text; image?: string };
export type InstallProfile = {
  format: string; format_version: number; board: string; name: Text; version: string; protocol: string;
  usb: { vid: string; pid: string }[];
  match: { odin?: { pit_entries: number; block_size: number; partitions: Record<string, number> };
    fastboot?: { getvar: Record<string, string>; getvar_present: string[]; partition_size: Record<string, string> } };
  confirm: { id: string; text: Text }[]; mode_entry: Step[]; leave_mode?: Step[];
  files: Record<string, { url: string; sha256: string; size: number }>;
  write: { partition: string; file: string; max_size: number }[]; never: string[];
  after: { reboot: boolean; first_boot_minutes?: number; text: Text };
  // Only the Fire (format v1, F): what is read over adb before, and the boot built in the add-on.
  prepare?: { protocol: string; usb: { vid: string; pid: string }[]; steps: string[] };
  build?: { boot: { kernel_from: string; ramdisk: string; header_version: number; avb: Record<string, string | number | Record<string, string>>;
    ramdisk_format?: string; cmdline?: string; os_version?: string } };
};
export type Channel = { channel: string; present: boolean; profile: InstallProfile | null; problems: string[] };

export const ALLOWED: Record<string, readonly string[]> = { gta3xl: ["BOOT", "VBMETA", "CACHE"], fire8: ["boot", "cache"], a12s: ["boot", "cache"] };
export const NEVER = ["bootloader", "param", "efs", "persistent", "steady", "rpmb", "preloader", "lk", "tee", "nvcfg", "boot_para",
  "kb", "dkb", "metadata", "misc", "recovery"] as const;
export const neverHit = (name: string) => NEVER.some((word) => name.toLowerCase().includes(word));

/** Whether the page shows the box about Samsung's own recovery after the writing (wish of wohnzimmer-firmware, 2026-12-13):
 * a Samsung tablet (USB vendor 04e8, written over Odin) whose plan writes CACHE starts Samsung's recovery once after it
 * ("Failed to mount /cache"). There only "Reboot system now" is right; "Wipe cache" would delete Kachel. */
export function samsungRecovery(profile: InstallProfile | null | undefined, partitions: readonly string[]): boolean {
  if (!profile || !(profile.usb || []).some((u) => String(u.vid).toLowerCase() === "04e8")) return false;
  return partitions.some((name) => name.toLowerCase() === "cache");
}

/** A text of the profile in the editor's language: a plain string is German, else {de, en}. */
export function say(text: Text | undefined, language: string): string {
  if (!text) return "";
  if (typeof text === "string") return text;
  return (language.startsWith("de") ? text.de || text.en : text.en || text.de) || "";
}

/** Whether this browser can do it at all: WebUSB needs a secure page (HTTPS) and Chrome or Edge. */
export function browserCheck(win: { isSecureContext: boolean; navigator: Navigator }) {
  return { secure: Boolean(win.isSecureContext), usb: Boolean(win.isSecureContext && "usb" in win.navigator) };
}

export type CheckRow = { what: "entries" | "partition" | "write"; name: string; want: string; got: string; ok: boolean };

/** The read PIT against the profile: the number of entries, every partition of `match` with exactly its blocks, and every
 * partition the install would write there, allowed, never hit and large enough for its file. All rows ok: the device is
 * the one the profile means. Nothing is written by this, ever. */
export function comparePit(profile: InstallProfile, pit: PitRead): { ok: boolean; rows: CheckRow[] } {
  const odin = profile.match.odin;
  const rows: CheckRow[] = [];
  if (!odin) return { ok: false, rows };
  const byName = new Map(pit.rows.map((row) => [row.name, row]));
  rows.push({ what: "entries", name: "PIT", want: String(odin.pit_entries), got: String(pit.entries), ok: pit.entries === odin.pit_entries });
  for (const [name, blocks] of Object.entries(odin.partitions)) {
    const found = byName.get(name);
    rows.push({ what: "partition", name, want: String(blocks), got: found ? String(found.blocks) : "–", ok: Boolean(found && found.blocks === blocks) });
  }
  const allowed = ALLOWED[profile.board] || [];
  for (const item of profile.write) {
    const found = byName.get(item.partition);
    const size = profile.files[item.file]?.size ?? 0;
    const room = found ? found.blocks * odin.block_size : 0;
    const fits = Boolean(found) && size > 0 && size <= item.max_size && size <= room;
    const legal = allowed.includes(item.partition) && !neverHit(item.partition) && !profile.never.includes(item.partition);
    rows.push({ what: "write", name: item.partition, want: `${item.file} ${size}`, got: found ? String(room) : "–", ok: fits && legal });
  }
  return { ok: rows.every((row) => row.ok), rows };
}

// ---- Stage 2: installing (W4, zentrale 2026-12-02; format v1 "write" in write order, payload first, boot last) ----

/** The order the partitions are written in, per board, here in the code: the profile's `write` must be exactly this order
 * (of the partitions it names). Payload first, boot last, so a device stopped half way still starts what it had. */
export const ORDER: Record<string, readonly string[]> = { gta3xl: ["CACHE", "VBMETA", "BOOT"], fire8: ["cache", "boot"], a12s: ["cache", "boot"] };

export type WriteStep = { partition: string; file: string; size: number; sha256: string };
export type WritePlan = { ok: true; steps: WriteStep[] } | { ok: false; why: string };

/** What is written, in which order, on this device: only when the read PIT is the one the profile means (comparePit), the
 * protocol is Odin, every partition is allowed by the code (ALLOWED), hit by no never-list, written once, in ORDER, and boot
 * comes last. Anything else: nothing is written, and `why` says what. The device's PIT is read again in the connection that
 * writes (odin-write.ts), so this is decided on the device as it is then, not as it was in the trial. */
export function writePlan(profile: InstallProfile, pit: PitRead): WritePlan {
  if (profile.protocol !== "odin") return { ok: false, why: `protocol ${profile.protocol}` };
  const order = ORDER[profile.board];
  if (!order) return { ok: false, why: `board ${profile.board}` };
  if (!comparePit(profile, pit).ok) return { ok: false, why: "pit" };
  const allowed = ALLOWED[profile.board] || [];
  const names = profile.write.map((item) => item.partition);
  if (!names.length || new Set(names).size !== names.length) return { ok: false, why: "write list" };
  for (const name of names) {
    if (!allowed.includes(name) || neverHit(name) || profile.never.includes(name)) return { ok: false, why: `partition ${name}` };
  }
  const expected = order.filter((name) => names.includes(name));
  if (expected.join(",") !== names.join(",")) return { ok: false, why: `order ${names.join(",")}` };
  if (names[names.length - 1].toLowerCase() !== "boot") return { ok: false, why: "boot last" };
  const steps: WriteStep[] = [];
  for (const item of profile.write) {
    const file = profile.files[item.file];
    if (!file || !(file.size > 0) || !/^[0-9a-f]{64}$/.test(file.sha256)) return { ok: false, why: `file ${item.file}` };
    steps.push({ partition: item.partition, file: item.file, size: file.size, sha256: file.sha256 });
  }
  return { ok: true, steps };
}

/** A file's bytes; FileReader where a Blob has no arrayBuffer (older engines, the test DOM). */
export function bytesOf(blob: Blob): Promise<ArrayBuffer> {
  if (typeof blob.arrayBuffer === "function") return blob.arrayBuffer();
  return new Promise((done, failed) => {
    const reader = new FileReader();
    reader.onload = () => done(reader.result as ArrayBuffer);
    reader.onerror = () => failed(reader.error);
    reader.readAsArrayBuffer(blob);
  });
}

/** sha256 of a file, as hex. */
export async function sha256Hex(blob: Blob): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", await bytesOf(blob));
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** Whether a downloaded file is exactly the one the profile names: its size and its sha256, checked in the browser too (the
 * add-on checked them before handing it out). */
export async function fileMatches(blob: Blob, step: Pick<WriteStep, "size" | "sha256">): Promise<boolean> {
  return blob.size === step.size && (await sha256Hex(blob)) === step.sha256;
}

// ---- 0.3.7: the files are fetched before the last click, again where a connection breaks ----

/** A file could not be fetched (or was not the one of the profile): nothing was written. */
export class DownloadFailed extends Error {
  constructor(readonly file: string, readonly reason: string) { super(`${file}: ${reason}`); }
}

/** Read a response's body into `chunks` as the bytes come, so what arrived stays when the connection breaks; a body
 * without a stream (older engines, the test DOM) at once. */
async function readBody(response: Response, chunks: BlobPart[], onBytes: (n: number) => void): Promise<void> {
  const reader = response.body?.getReader?.();
  if (!reader) {
    const blob = await response.blob();
    chunks.push(blob);
    onBytes(blob.size);
    return;
  }
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    chunks.push(value);
    onBytes(value.byteLength);
  }
}

/** Fetch one file of the profile, up to `attempts` times: a connection that breaks half way (Home Assistant's ingress over
 * Nabu Casa, T510 2026-12-02: boot.img "Connection lost") goes on from where it stopped with an HTTP range, or from the
 * start when the server answers the whole file. The result is checked against the profile's size and sha256. */
export async function downloadFile(url: string, step: Pick<WriteStep, "file" | "size" | "sha256">,
  onProgress: (loaded: number) => void = () => {}, attempts = 3, get: typeof fetch = (...a) => fetch(...a)): Promise<Blob> {
  let chunks: BlobPart[] = [];
  let loaded = 0;
  let reason = "";
  for (let attempt = 0; attempt < attempts && loaded < step.size; attempt++) {
    try {
      const response = await get(url, { credentials: "same-origin", headers: loaded ? { Range: `bytes=${loaded}-` } : {} });
      if (loaded && response.status === 200) { chunks = []; loaded = 0; onProgress(0); }   // no range: the whole file again
      else if (!response.ok) { reason = `HTTP ${response.status}`; continue; }
      await readBody(response, chunks, (n) => { loaded += n; onProgress(Math.min(loaded, step.size)); });
    } catch (error: any) {
      reason = String(error?.message || error);
    }
  }
  const blob = new Blob(chunks);
  if (blob.size !== step.size) throw new DownloadFailed(step.file, reason || `${blob.size} of ${step.size} bytes`);
  if (!(await fileMatches(blob, step))) throw new DownloadFailed(step.file, "sha256");
  return blob;
}
