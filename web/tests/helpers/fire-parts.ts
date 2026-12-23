// Kachel Manager: the profile, built boot and files of a Fire installation, for the tests of the Fire installer. The profile
// is the one kachel-fire's own mkinstall made (tests/kachel-fire-install), with a small cache.img of our own in it.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { BUILT, deviceId, FIRE, type BuiltBoot } from "../../src/kachel/fastboot";
import { sha256Hex, type InstallProfile } from "../../src/kachel/installer";
import { SERIAL } from "./fastboot-fake";

const FOLDER = resolve(__dirname, "../../../tests/kachel-fire-install");
export async function fireParts() {
  const profile: InstallProfile = JSON.parse(readFileSync(`${FOLDER}/install-profile.json`, "utf8"));
  const cache = new Blob([new Uint8Array(3 << 20).fill(7)]);
  profile.files["cache.img"] = { ...profile.files["cache.img"], size: cache.size, sha256: await sha256Hex(cache) };
  const boot = new Blob([new Uint8Array(FIRE.sizes.boot).fill(9)]);
  const device = (await deviceId(SERIAL))!;
  const built: BuiltBoot = { sha256: await sha256Hex(boot), size: boot.size, device, version: profile.version, backup: "b".repeat(64), channel: "stable" };
  return { profile, built, device, cache, boot, files: new Map<string, Blob>([["cache.img", cache], [BUILT, boot]]) };
}
