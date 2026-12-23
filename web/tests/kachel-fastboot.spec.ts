// Kachel Manager: fastboot for the Fire (src/kachel/fastboot.ts) against a tablet played by helpers/fastboot-fake.ts. What
// matters: on any difference nothing is written, and after an interruption it is said exactly what was.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { checkFire, compareFire, Fastboot, firePlan, FireNotWritten, FireWriteFailed, hexSize, installFire, patience, readFire } from "../src/kachel/fastboot";
import { FakeFire, SERIAL } from "./helpers/fastboot-fake";
import { fireParts } from "./helpers/fire-parts";

vi.setConfig({ testTimeout: 20_000 });
let parts:Awaited<ReturnType<typeof fireParts>>;
beforeAll(async () => { parts = await fireParts(); });
const usual = { ...patience };
afterEach(() => { Object.assign(patience, usual); });

const install = (fire: FakeFire, log: string[] = []) => installFire(fire.usb, parts.profile, parts.built, parts.files, { log: (line) => log.push(line) });
const failure = (work: Promise<unknown>) => work.then(() => { throw new Error("did not fail"); }, (error) => error);
const wrote = (fire: FakeFire) => fire.heard.filter((c) => /^(download|flash)/.test(c));

describe("installing", () => {
  it("reads the tablet, writes cache and then boot, and restarts it", async () => {
    const fire = new FakeFire();
    const log: string[] = [];
    expect(await install(fire, log)).toEqual({ restarted: true });
    expect(fire.heard.slice(0, 7).every((c) => c.startsWith("getvar:"))).toBe(true);
    expect(fire.heard.slice(7)).toEqual(["download:00300000", "flash:cache", "download:02000000", "flash:boot", "reboot"]);
    expect(fire.flashed).toEqual([{ partition: "cache", size: 3 << 20 }, { partition: "boot", size: 32 << 20 }]);
    expect(fire.opened).toBe(false);
    expect(log.join("\n")).not.toContain(SERIAL);
  });

  const others: [string, string, string | undefined][] = [
    ["another model", "product", "karnak"], ["a locked tablet", "unlocked", "no"], ["no word on the lock", "unlocked", undefined],
    ["no kaeru", "kaeru-version", undefined], ["another boot size", "partition-size:boot", "4000000"], ["another cache size", "partition-size:cache", "1000000"],
    ["too little room", "max-download-size", "0x1000000"], ["another tablet than the saved one", "serialno", "G0TEST0000000002"],
  ];
  it.each(others)("writes nothing on %s", async (_name, variable, value) => {
    const fire = new FakeFire();
    fire.vars[variable] = value;
    const error = await failure(install(fire));
    expect(error).toBeInstanceOf(FireNotWritten);
    expect(error.rows.filter((row: any) => !row.ok)).toHaveLength(1);
    expect(wrote(fire)).toEqual([]);
  });

  it("writes nothing with a damaged file, and does not even open the tablet", async () => {
    for (const name of ["cache.img", "boot.built"]) {
      const fire = new FakeFire();
      const files = new Map(parts.files);
      files.set(name, new Blob([files.get(name)!.slice(0, -1), new Uint8Array([1])]));
      expect(await failure(installFire(fire.usb, parts.profile, parts.built, files))).toBeInstanceOf(FireNotWritten);
      expect(fire.heard).toEqual([]);
    }
  });

  it("writes nothing when the cable is pulled while cache is being sent", async () => {
    const fire = new FakeFire();
    fire.breakAt = `data:${2 << 20}`;
    expect(await failure(install(fire))).toBeInstanceOf(FireNotWritten);
    expect(fire.flashed).toEqual([]);
  });

  it("says that cache is open when the cable is pulled while it is written", async () => {
    const fire = new FakeFire();
    fire.breakAt = "flash:cache";
    expect(await failure(install(fire))).toMatchObject({ partition: "cache", done: [], touched: true });
  });

  it("says that boot was not touched when it breaks while boot is being sent", async () => {
    const fire = new FakeFire();
    fire.breakAt = "download:02000000";
    const error = await failure(install(fire));
    expect(error).toBeInstanceOf(FireWriteFailed);
    expect(error).toMatchObject({ partition: "boot", done: ["cache"], touched: false });
  });

  it("stops at a FAIL, with the tablet's own words, and goes no further", async () => {
    const fire = new FakeFire();
    fire.answer = (command) => (command === "flash:cache" ? ["INFOchecking", "FAILwrite error"] : undefined);
    expect(await failure(install(fire))).toMatchObject({ message: "write error", partition: "cache", done: [], touched: true });
    expect(wrote(fire)).toEqual(["download:00300000", "flash:cache"]);
    const last = new FakeFire();
    last.answer = (command) => (command === "flash:boot" ? ["FAILno"] : undefined);
    expect(await failure(install(last))).toMatchObject({ partition: "boot", done: ["cache"], touched: true });
    expect(last.heard).not.toContain("reboot");
  });

  it("stops when the tablet expects another size, answers nonsense or not at all", async () => {
    for (const said of [["DATA00000010"], ["OKAY"], ["hello"], []]) {
      patience.answer = 60;
      const fire = new FakeFire();
      fire.answer = (command) => (command.startsWith("download") ? said : undefined);
      expect(await failure(install(fire)), said.join()).toBeInstanceOf(FireNotWritten);
      expect(fire.flashed).toEqual([]);
    }
  });

  it("is done even when the restart is not confirmed", async () => {
    const fire = new FakeFire();
    fire.breakAt = "reboot";
    expect(await install(fire)).toEqual({ restarted: false });
    expect(fire.flashed).toHaveLength(2);
  });

  it("does not take another USB device or another interface", async () => {
    const other = new FakeFire();
    other.productId = 0x0651;
    expect(await failure(install(other))).toBeInstanceOf(FireNotWritten);
    const adb = new FakeFire(0x01);
    expect(await failure(install(adb))).toBeInstanceOf(FireNotWritten);
    expect([...other.heard, ...adb.heard]).toEqual([]);
  });
});

describe("the fixed lists", () => {
  it("let no profile name another partition, order or size", () => {
    const plan = (change: (p: any) => void) => { const p = structuredClone(parts.profile); change(p); return firePlan(p, parts.built).ok; };
    expect(plan(() => {})).toBe(true);
    for (const partition of ["recovery", "lk", "preloader", "vbmeta", "userdata", "super", "tee1", "boot"]) expect(plan((p) => { p.write[0].partition = partition; }), partition).toBe(false);
    expect(plan((p) => { p.write.reverse(); })).toBe(false);
    expect(plan((p) => { p.write.push({ partition: "lk", file: "cache.img", max_size: 1 }); })).toBe(false);
    expect(plan((p) => { p.never.push("cache"); })).toBe(false);
    expect(plan((p) => { p.files["cache.img"].size = 0x8000001; })).toBe(false);
    expect(plan((p) => { p.board = "gta3xl"; })).toBe(false);
    expect(plan((p) => { p.version = "0.9.1"; })).toBe(false);
  });

  it("hold in the connection too, whatever calls it", async () => {
    const fire = new FakeFire();
    const link = await Fastboot.open(fire.usb);
    for (const partition of ["recovery", "lk", "userdata", "boot:x", ""]) await expect(link.flash(partition as any)).rejects.toThrow("not allowed");
    await expect(link.getvar("all" as any)).rejects.toThrow("not allowed");
    expect(fire.heard).toEqual([]);
  });

  it("send no other command: the code has no word for erasing, locking or oem", () => {
    const source = readFileSync(resolve(__dirname, "../src/kachel/fastboot.ts"), "utf8").replace(/^\s*(\/\/|\/?\*).*$/gm, "");
    expect([...source.matchAll(/#command\(([`"][^`":]*)/g)].map((m) => m[1].slice(1)).sort()).toEqual(["download", "flash", "getvar", "reboot"]);
    expect(source).not.toMatch(/erase|format:|oem|flashing|relock|set_active|reboot-|update-super/);
    expect(source.match(/transferOut\(/g)).toHaveLength(1);
  });
});

describe("the check", () => {
  it("only reads", async () => {
    const fire = new FakeFire();
    expect((await checkFire(fire.usb, parts.device)).ok).toBe(true);
    expect(fire.heard.every((c) => c.startsWith("getvar:"))).toBe(true);
    expect(fire.opened).toBe(false);
  });

  it("reads sizes with and without 0x, and nothing else as a size", async () => {
    expect([hexSize("21c00000"), hexSize("0x21C00000"), hexSize(""), hexSize("12 MB"), hexSize(null)]).toEqual([0x21c00000, 0x21c00000, null, null, null]);
    const link = await Fastboot.open(new FakeFire().usb);
    expect(compareFire(await readFire(link), parts.device, 0x8000001).ok).toBe(false);
  });
});
