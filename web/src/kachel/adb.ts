// Kachel Manager: adb to a device over WebUSB, the lock in front of it (plan "Kachel light einrichten im KM", L2;
// kachel-installer-tool 2026-11-30: fixed verbs, never free shell lines). The page never writes a command itself: it asks
// for a verb, and only this file turns a verb into the words sent to the device, each argument checked. This stage (L2)
// knows only verbs that read; adb-webusb.ts is the only file that talks to the device and runs what this file built.
// Later stages (install, device owner, packages, the way back) add their verbs here, each with its own check, and the Fire
// (TWRP + adb, Installer E3) uses the same layer.

/** The connection, as adb-webusb.ts gives it: runs one command built here and returns its output. */
export interface AdbLink {
  serial: string;
  run(argv: readonly string[]): Promise<string>;
  close(): Promise<void>;
}

/** The fixed parts of Kachel light, from the add-on (kachel_light.APP). */
export type LightApp = { package: string; admin: string; control: string; start: string; min_sdk: number };

const PACKAGE = /^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$/;
const COMPONENT = /^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+\/\.?[A-Za-z0-9_.]+$/;
/** The properties a check may read. */
export const PROPS = ["ro.product.model", "ro.product.device", "ro.build.version.release", "ro.build.version.sdk", "ro.build.display.id"] as const;
export type Prop = (typeof PROPS)[number];

function pkg(name: string): string {
  if (!PACKAGE.test(name) || name.length > 128) throw new Error(`not a package name: ${name}`);
  return name;
}
function component(name: string): string {
  if (!COMPONENT.test(name) || name.length > 200) throw new Error(`not a component: ${name}`);
  return name;
}

/** Every verb of this stage, and the words it sends. Nothing here changes the device. */
export const READ = {
  prop: (name: Prop) => {
    if (!(PROPS as readonly string[]).includes(name)) throw new Error(`property not allowed: ${name}`);
    return ["getprop", name];
  },
  accounts: () => ["dumpsys", "account"],
  owners: () => ["dpm", "list-owners"],
  installed: (name: string) => ["pm", "list", "packages", pkg(name)],
  version: (name: string) => ["dumpsys", "package", pkg(name)],
  // The app only answers with its state (KioskControl takes only the shell's DUMP permission); nothing changes.
  kioskState: (app: LightApp) => ["am", "broadcast", "-a", `${pkg(app.package)}.KIOSK_STATE`, "-n", component(app.control)],
  location: () => ["cmd", "location", "is-location-enabled"],
  disabled: () => ["pm", "list", "packages", "-d"],
};

const clean = (text: string) => text.replace(/\r/g, "");

/** How many accounts `dumpsys account` lists, and their types (never their names). */
export function parseAccounts(text: string): { count: number; types: string[] } {
  const types = new Set<string>();
  let count = 0;
  for (const line of clean(text).split("\n")) {
    const found = /^\s*Account \{name=[^,]*, type=([^}]*)\}/.exec(line);
    if (found) { count += 1; types.add(found[1].trim()); }
  }
  return { count, types: [...types].sort() };
}

/** The device owner (`dpm list-owners`): its component, or null when there is none. */
export function parseOwners(text: string): string | null {
  for (const line of clean(text).split("\n")) {
    const found = /admin=([^,\s]+)[^\n]*DeviceOwner/.exec(line);
    if (found) return found[1];
  }
  return null;
}

/** Whether `pm list packages <name>` lists exactly that package (it matches parts of names too). */
export function parseInstalled(text: string, name: string): boolean {
  return clean(text).split("\n").some((line) => line.trim() === `package:${name}`);
}

/** versionName and versionCode of `dumpsys package <name>` (the first ones: the installed package). */
export function parseVersion(text: string): { name: string | null; code: number | null } {
  const name = /versionName=(\S+)/.exec(text);
  const code = /versionCode=(\d+)/.exec(text);
  return { name: name ? name[1] : null, code: code ? Number(code[1]) : null };
}

/** The answer of KioskControl to a broadcast: its `data="…"`. */
export function parseBroadcast(text: string): string | null {
  const found = /data="([^"]*)"/.exec(text);
  return found ? found[1] : null;
}

export function parsePackages(text: string): string[] {
  return clean(text).split("\n").map((l) => l.trim()).filter((l) => l.startsWith("package:")).map((l) => l.slice(8)).sort();
}

export type LightStatus = {
  model: string; device: string; android: string; sdk: number; build: string;
  accounts: { count: number; types: string[] };
  owner: string | null;
  installed: boolean; version: { name: string | null; code: number | null } | null;
  kiosk: string | null; location: boolean | null; disabled: string[];
};

/** Everything `kiosk.sh status` shows, read only. `log` gets each command and the first line of its answer. */
export async function readStatus(link: AdbLink, app: LightApp, log: (line: string) => void = () => {}): Promise<LightStatus> {
  const run = async (argv: string[]) => {
    log(`$ ${argv.join(" ")}`);
    const out = clean(await link.run(argv));
    const first = out.trim().split("\n")[0] || "";
    if (first) log(`  ${first.slice(0, 200)}`);
    return out;
  };
  const prop = async (name: Prop) => (await run(READ.prop(name))).trim();
  const model = await prop("ro.product.model");
  const device = await prop("ro.product.device");
  const android = await prop("ro.build.version.release");
  const sdk = Number(await prop("ro.build.version.sdk")) || 0;
  const build = await prop("ro.build.display.id");
  const accounts = parseAccounts(await run(READ.accounts()));
  const owner = parseOwners(await run(READ.owners()));
  const installed = parseInstalled(await run(READ.installed(app.package)), app.package);
  const version = installed ? parseVersion(await run(READ.version(app.package))) : null;
  const kiosk = installed ? parseBroadcast(await run(READ.kioskState(app))) : null;
  const where = (await run(READ.location())).trim();
  const location = where === "true" ? true : where === "false" ? false : null;
  const disabled = parsePackages(await run(READ.disabled()));
  return { model, device, android, sdk, build, accounts, owner, installed, version, kiosk, location, disabled };
}

/** What the next stage may do with this device: set it up, only update it, or nothing, and why. */
export function verdict(status: LightStatus, app: LightApp): { can: "setup" | "update" | "none"; why: string[] } {
  const why: string[] = [];
  if (status.sdk < app.min_sdk) why.push("sdk");
  const ours = status.owner !== null && status.owner.split("/")[0] === app.package;
  if (status.owner !== null && !ours) why.push("owner");
  if (ours) return { can: why.length ? "none" : "update", why };
  if (status.accounts.count > 0) why.push("accounts");
  return { can: why.length ? "none" : "setup", why };
}
