// Kachel Manager: stage 2 of the installer, writing (W4, zentrale 2026-12-02). What is written, in which order, and never
// anything else: writePlan (installer.ts) decides on the PIT read again in the writing connection, odin-write.ts uses only
// the calls named here, and the page writes only after a trial that fitted, every confirmation ticked and one more yes.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DownloadFailed, downloadFile, fileMatches, sha256Hex, writePlan, type InstallProfile } from "../src/kachel/installer";
import type { PitRead } from "../src/kachel/odin-readonly";
import { answerDialogs } from "./helpers/dialogs";
import { FakeBootloader } from "./helpers/odin-fake";
import { timing } from "../src/kachel/odin-heimdall";

// The Odin library: connection, PIT read and close are recorded; the writing goes over its transport to a fake bootloader
// (tests/helpers/odin-fake.ts), which writes down what it understood. Any of libmjolnir's own writing calls would show with "!".
const calls: string[] = [];
let pitOf: () => { entryCount: number; entries: any[] } = () => ({ entryCount: 0, entries: [] });
let boot = new FakeBootloader(calls);
let initializeFails = false;
vi.mock("@lineageos-infra/libmjolnir", () => ({
  OdinDevice: class {
    deviceOptions = { timeout: 1 };
    transport = { connect: async () => { calls.push("connect"); }, send: (d: Uint8Array, t: number) => boot.send(d, t),
      receive: (n: number, t: number) => boot.receive(n, t), close: async () => { calls.push("transport close"); boot.abort(); } };
    constructor() { calls.push("new"); }
    async initialize() { calls.push("initialize"); if (initializeFails) throw new Error("[device] unable to receive packet from device"); }
    async beginSession() { calls.push("beginSession!"); }
    async getPitData() { calls.push("getPitData"); return pitOf(); }
    async flashPartition() { calls.push("flashPartition!"); }
    async endSession() { calls.push("endSession!"); }
    async reboot() { calls.push("reboot!"); }
    async close() { calls.push("close"); }
    async flashPit() { calls.push("flashPit!"); }
    async eraseUserdata() { calls.push("eraseUserdata!"); }
  },
}));
vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn() }));
vi.mock("../src/kachel/odin-readonly", () => ({ readPit: vi.fn() }));
import { getJson } from "../src/api";
import { readPit } from "../src/kachel/odin-readonly";
import { install, NeedsFreshMode, NotWritten, SESSION_END, WriteFailed } from "../src/kachel/odin-write";
import { openLink } from "../src/kachel/odin-link";
import InstallerView from "../src/kachel/InstallerView.vue";

const bytes = (n: number, fill: number) => new Blob([new Uint8Array(n).fill(fill)]);
const FILES = { cache: bytes(1000, 1), vbmeta: bytes(400, 2), boot: bytes(800, 3) };
let SUMS: Record<string, string> = {};

function profile(): InstallProfile {
  return {
    format: "kachel-install-profile", format_version: 1, board: "gta3xl", name: "Galaxy Tab A 10.1", version: "3.3.1",
    protocol: "odin", usb: [{ vid: "04e8", pid: "685d" }],
    match: { odin: { pit_entries: 4, block_size: 512, partitions: { BOOT: 65536, VBMETA: 1024, CACHE: 311296 } } },
    confirm: [{ id: "unlocked", text: "Entsperrt." }, { id: "wipe", text: "Alles wird gelöscht." }],
    mode_entry: [{ text: "Lauter und Leiser halten." }], leave_mode: [{ text: "Leiser und Ein/Aus 7 s halten." }],
    files: { "cache.img": { url: "x/cache.img", sha256: SUMS.cache, size: 1000 }, "vbmeta.img": { url: "x/vbmeta.img", sha256: SUMS.vbmeta, size: 400 },
      "boot.img": { url: "x/boot.img", sha256: SUMS.boot, size: 800 } },
    write: [{ partition: "CACHE", file: "cache.img", max_size: 159383552 }, { partition: "VBMETA", file: "vbmeta.img", max_size: 524288 },
      { partition: "BOOT", file: "boot.img", max_size: 33554432 }],
    never: ["RECOVERY", "SYSTEM", "USERDATA"], after: { reboot: true, first_boot_minutes: 10, text: "Das Tablet richtet sich ein." },
  };
}
const ROWS = [{ name: "BOOT", identifier: 5, blocks: 65536, start: 0 }, { name: "VBMETA", identifier: 7, blocks: 1024, start: 0 },
  { name: "CACHE", identifier: 9, blocks: 311296, start: 0 }, { name: "RECOVERY", identifier: 6, blocks: 92160, start: 0 }];
const PIT: PitRead = { entries: 4, rows: ROWS };
const devicePit = (rows = ROWS, count = 4) => ({ entryCount: count,
  entries: rows.map((r) => ({ partitionName: r.name, identifier: r.identifier, blockCount: r.blocks, blockSizeOrOffset: r.start,
    binaryType: 0, deviceType: 2 })) });
// What the bootloader got as whole files: the end of a file's last sequence, by partition (identifiers of ROWS).
const NAMES: Record<string, string> = { 9: "CACHE", 7: "VBMETA", 5: "BOOT", 6: "RECOVERY" };
const flashed = () => calls.filter((c) => / last 1$/.test(c)).map((c) => { const [, bytes, , id] = c.split(" "); return `flash ${NAMES[id]} ${bytes}`; });
// The fake answers the opening of the file transfer with type -1 (a refusal at the start), or the end of a file with it.
const refuse = (what: "file" | "end", id?: number) => { boot.answer = ({ event, words }) =>
  (what === "file" ? event === "file" && flashed().length === ({ 9: 0, 7: 1, 5: 2 } as any)[id!] : event.startsWith("end ") && words[6] === id)
    ? new Uint8Array(8).fill(0xff) : undefined; };
const files = () => new Map([["cache.img", FILES.cache], ["vbmeta.img", FILES.vbmeta], ["boot.img", FILES.boot]]);

beforeEach(async () => {
  calls.length = 0; pitOf = () => devicePit(); boot = new FakeBootloader(calls); timing.sleep = async () => {}; initializeFails = false;
  SUMS = { cache: await sha256Hex(FILES.cache), vbmeta: await sha256Hex(FILES.vbmeta), boot: await sha256Hex(FILES.boot) };
});
afterEach(() => { vi.mocked(getJson).mockReset(); vi.mocked(readPit).mockReset(); vi.unstubAllGlobals(); });

describe("what may be written", () => {
  it("is CACHE, VBMETA, BOOT in that order, on the table the profile means", () => {
    const plan = writePlan(profile(), PIT);
    expect(plan.ok && plan.steps.map((s) => s.partition)).toEqual(["CACHE", "VBMETA", "BOOT"]);
  });

  it("is nothing on another order, boot not last, a doubled partition, or a table that does not fit", () => {
    const swapped = profile(); swapped.write = [swapped.write[1], swapped.write[0], swapped.write[2]];
    expect(writePlan(swapped, PIT).ok).toBe(false);
    const bootFirst = profile(); bootFirst.write = [bootFirst.write[2], bootFirst.write[0], bootFirst.write[1]];
    expect(writePlan(bootFirst, PIT).ok).toBe(false);
    const twice = profile(); twice.write = [twice.write[0], twice.write[0], twice.write[2]];
    expect(writePlan(twice, PIT).ok).toBe(false);
    expect(writePlan(profile(), { ...PIT, entries: 5 }).ok).toBe(false);
    const fastboot = profile(); fastboot.protocol = "fastboot";
    expect(writePlan(fastboot, PIT).ok).toBe(false);
  });

  it("is never a partition outside the code's lists, whatever the profile says", () => {
    for (const partition of ["RECOVERY", "SYSTEM", "UP_PARAM", "BOOTLOADER", "USERDATA", "EFS"]) {
      const bad = profile();
      bad.write[0] = { partition, file: "cache.img", max_size: 159383552 };
      bad.match.odin!.partitions[partition] = 311296;
      const pit = { entries: 5, rows: [...ROWS, { name: partition, identifier: 30, blocks: 311296, start: 0 }] };
      bad.match.odin!.pit_entries = 5;
      expect(writePlan(bad, pit).ok, partition).toBe(false);
    }
  });

  it("is only a file of exactly the size and sha256 of the profile", async () => {
    expect(await fileMatches(FILES.boot, { size: 800, sha256: SUMS.boot })).toBe(true);
    expect(await fileMatches(FILES.boot, { size: 800, sha256: SUMS.cache })).toBe(false);
    expect(await fileMatches(bytes(801, 3), { size: 800, sha256: SUMS.boot })).toBe(false);
  });
});

describe("writing to the device (odin-write.ts)", () => {
  it("reads the table again, writes in order and starts the device", async () => {
    const written = await install({} as USBDevice, profile(), files());
    expect(written.map((s) => s.partition)).toEqual(["CACHE", "VBMETA", "BOOT"]);
    // Heimdall's order (FlashAction.cpp): begin, 1 MiB parts, the total of all files once, the PIT, every file in the same
    // session, one end of the session, then the reboot.
    expect(calls).toEqual(["new", "initialize", "begin", "part size 1048576", "total 2200", "getPitData",
      "file", "sequence 1048576", "part 0", "end 1000 id 9 last 1",
      "file", "sequence 1048576", "part 0", "end 400 id 7 last 1",
      "file", "sequence 1048576", "part 0", "end 800 id 5 last 1", "end session", "reboot", "close"]);
  });

  it("never resumes: a device this page already had a session with gets nothing, one without a handshake neither (0.3.12)", async () => {
    const usbDevice = {} as USBDevice;
    await openLink(usbDevice);
    calls.length = 0;
    const same = await install(usbDevice, profile(), files()).catch((e) => e);
    expect(same).toBeInstanceOf(NeedsFreshMode);
    expect(calls, "not even a connection").toEqual([]);
    initializeFails = true;
    const silent = await install({} as USBDevice, profile(), files()).catch((e) => e);
    expect(silent).toBeInstanceOf(NeedsFreshMode);
    expect(calls).toEqual(["new", "initialize", "close"]);
  });

  it("writes nothing when the table read now does not fit", async () => {
    pitOf = () => devicePit(ROWS.filter((r) => r.name !== "VBMETA"), 3);
    await expect(install({} as USBDevice, profile(), files())).rejects.toBeInstanceOf(NotWritten);
    expect(calls.some((c) => c === "file")).toBe(false);
    expect(calls).toContain("close");
  });

  it("writes nothing when a file is missing or of another size", async () => {
    const short = files(); short.set("cache.img", bytes(999, 1));
    await expect(install({} as USBDevice, profile(), short)).rejects.toBeInstanceOf(NotWritten);
    expect(calls.some((c) => c === "file")).toBe(false);
  });

  it("stops at a partition the device refuses, says which were written, and does not start the device", async () => {
    refuse("file", 7);
    const error = await install({} as USBDevice, profile(), files()).catch((e) => e);
    expect(error).toBeInstanceOf(WriteFailed);
    expect(error.partition).toBe("VBMETA");
    expect(error.done).toEqual(["CACHE"]);
    expect(flashed()).toEqual(["flash CACHE 1000"]);
    expect(calls).not.toContain("reboot");
    expect(calls.slice(-2), "the session ends without the reboot").toEqual(["end session", "close"]);
  });

  it("tells a partition written in part from one refused at the start, with the device's last answer", async () => {
    refuse("end", 9);
    const partial = await install({} as USBDevice, profile(), files()).catch((e) => e);
    expect(partial).toBeInstanceOf(WriteFailed);
    expect(partial.partial).toBe(true);
    expect(partial.answer).toContain("0xffffffff");
    calls.length = 0; boot = new FakeBootloader(calls);
    refuse("file", 9);
    const refused = await install({} as USBDevice, profile(), files()).catch((e) => e);
    expect(refused.partial).toBe(false);
  });

  it("says every partition was written when only the end of the session is not confirmed", async () => {
    boot.answer = ({ event }) => (event === "end session" ? null : undefined);
    const error = await install({} as USBDevice, profile(), files()).catch((e) => e);
    expect(error).toBeInstanceOf(WriteFailed);
    expect(error.partition).toBe(SESSION_END);
    expect(error.done).toEqual(["CACHE", "VBMETA", "BOOT"]);
    expect(error.partial).toBe(false);
    expect(boot.waits.at(-1), "the end after writing waits as long as Heimdall waits for a sequence").toBe(120000);
  });

  it("takes back an empty transfer the busy device did not take, before the end of the session (0.3.10)", async () => {
    // T510 2026-12-13: after the last End the bootloader finishes its work and reads nothing for a while; Heimdall's empty
    // transfer is cancelled by libusb after 100 ms, WebUSB's would reach the device in front of EndSession.
    boot.busyAfter = (event) => event === "end 800 id 5 last 1";
    const lines: string[] = [];
    await install({} as USBDevice, profile(), files(), { log: (line) => lines.push(line) });
    const i = calls.indexOf("end 800 id 5 last 1");
    expect(calls.slice(i, i + 5)).toEqual(["end 800 id 5 last 1", "transport close", "empty taken back", "connect", "end session"]);
    expect(calls.some((c) => c.startsWith("stray empty"))).toBe(false);
    expect(lines.filter((l) => l.startsWith("empty transfer"))).toEqual(["empty transfer after End 1 (last): not taken within 100 ms",
      "empty transfer after End 1 (last) still waiting: taken back before the next packet, as libusb does"]);
  });

  it("takes it back by releasing and claiming the interface when that ends it", async () => {
    boot.busyAfter = (event) => event === "end 800 id 5 last 1";
    const usb = { configuration: { interfaces: [{ interfaceNumber: 1, claimed: true }] },
      releaseInterface: vi.fn(async () => { calls.push("release"); boot.abort(); }), claimInterface: vi.fn(async () => { calls.push("claim"); }) };
    await install(usb as unknown as USBDevice, profile(), files());
    const i = calls.indexOf("end 800 id 5 last 1");
    expect(calls.slice(i, i + 5)).toEqual(["end 800 id 5 last 1", "release", "empty taken back", "claim", "end session"]);
    expect(calls).not.toContain("transport close");
  });

  it("has no call that changes the partition table or erases, and the trial still writes nothing", () => {
    const strip = (path: string) => readFileSync(resolve(process.cwd(), path), "utf8").replace(/\/\/.*$/gm, "");
    const writer = strip("src/kachel/odin-write.ts");
    for (const call of ["flashPit", "eraseUserdata", "flashPartition", "sendFile", "sendLz4File", "setFlashPacketSize", "sendPacket",
      "_sendFileSequence", "beginSession", "endSession", "reboot(", "transport.send"]) {
      expect(writer.includes(call), call).toBe(false);
    }
    // The packets of the Heimdall way: sessions, file transfers, the end of a session. No PIT packets (0x65), no erase (7),
    // no T-Flash (8), no device type (1).
    const heimdall = strip("src/kachel/odin-heimdall.ts");
    const built = [...heimdall.matchAll(/control\(([A-Z_]+), ([A-Z_]+)/g)].map((m) => `${m[1]} ${m[2]}`);
    expect(new Set(built)).toEqual(new Set(["SESSION BEGIN", "SESSION FILE_PART_SIZE", "SESSION TOTAL_BYTES", "FILE_TRANSFER FLASH",
      "FILE_TRANSFER PART", "FILE_TRANSFER END", "END_SESSION END_SESSION_REQUEST", "END_SESSION REBOOT"]));
    expect(heimdall.includes("0x65")).toBe(false);
    const reader = strip("src/kachel/odin-readonly.ts");
    for (const call of ["flashPartition", "flashPit", "reboot(", "endSession(true"]) expect(reader.includes(call), call).toBe(false);
    expect(readFileSync(resolve(process.cwd(), "src/kachel/InstallerView.vue"), "utf8").includes("libmjolnir")).toBe(false);
  });
});

describe("the install card", () => {
  // The browser's WebUSB, as far as the page uses it: the tablet in a download mode is one USBDevice; leaving and entering
  // download mode again makes a new one (the browser keeps the permission, so getDevices lists it).
  let usb: { present: USBDevice[]; listeners: Record<string, ((e: any) => void)[]>; requestDevice: ReturnType<typeof vi.fn>;
    getDevices: () => Promise<USBDevice[]>; addEventListener: (k: string, f: any) => void; removeEventListener: () => void };
  const tablet = () => ({ vendorId: 0x04e8, productId: 0x685d, id: Math.random() }) as unknown as USBDevice;
  function fakeUsb(seeAgain = true) {
    usb = { present: [], listeners: {}, requestDevice: vi.fn(async () => { const d = usb.present[0] || tablet(); if (!usb.present.length) usb.present.push(d); return d; }),
      getDevices: async () => [...usb.present], addEventListener: (k, f) => { (usb.listeners[k] ||= []).push(f); }, removeEventListener: () => {} };
    (usb as any).seeAgain = seeAgain;
    Object.defineProperty(navigator, "usb", { value: usb, configurable: true });
  }
  /** Leave download mode (the device goes) and, unless `stay`, enter it again (a new device). */
  async function leaveAndEnter(stay = false) {
    for (const d of usb.present.splice(0)) for (const f of usb.listeners.disconnect || []) f({ device: d });
    if (!stay) {
      const d = tablet();
      if ((usb as any).seeAgain) usb.present.push(d);
      for (const f of usb.listeners.connect || []) f({ device: d });
    }
    await flushPromises();
  }

  async function page() {
    vi.mocked(getJson).mockResolvedValue({ manager: "0.3.6", channels: [{ channel: "stable", present: true, profile: profile(), problems: [] }] });
    vi.mocked(readPit).mockResolvedValue(PIT);
    Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
    fakeUsb();
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      const name = decodeURIComponent(url.split("/").pop()!);
      const blob = name === "cache.img" ? FILES.cache : name === "vbmeta.img" ? FILES.vbmeta : FILES.boot;
      return { ok: true, blob: async () => blob } as any;
    }));
    const wrapper = mount(InstallerView);
    await flushPromises();
    return wrapper;
  }

  it("waits for a trial that fitted, then for every confirmation, then asks once more and writes", async () => {
    const asked = answerDialogs(true);
    const wrapper = await page();
    expect(wrapper.find("[data-write=trial-first]").exists()).toBe(true);
    await wrapper.find("#kachel-install-trial").trigger("click");
    await flushPromises();
    await leaveAndEnter();
    const button = () => wrapper.find("#kachel-install-write");
    expect(button().attributes("disabled")).toBeDefined();
    await wrapper.find("#kachel-install-prepare").trigger("click");
    await vi.waitFor(() => expect(wrapper.find("#kachel-install-prepare").text()).toContain("✓"));
    expect(calls.length, "fetching the files touches no device").toBe(0);
    await wrapper.find("[data-confirm=unlocked] input").setValue(true);
    expect(button().attributes("disabled")).toBeDefined();
    await wrapper.find("[data-confirm=wipe] input").setValue(true);
    expect(button().attributes("disabled")).toBeUndefined();
    await button().trigger("click");
    await vi.waitFor(() => expect(wrapper.find("[data-write=done]").exists()).toBe(true));
    expect(asked).toHaveLength(1);
    expect(flashed()).toEqual(["flash CACHE 1000", "flash VBMETA 400", "flash BOOT 800"]);
    expect(usb.requestDevice, "the new device the page saw is written to; the browser was asked only for the trial").toHaveBeenCalledTimes(1);
    expect(calls.slice(0, 3), "a fresh handshake, the writing session the first of this download mode").toEqual(["new", "initialize", "begin"]);
  });

  it("shows Samsung's recovery in a box of its own after the writing, and a tablet back in download mode (wish wohnzimmer-firmware)", async () => {
    answerDialogs(true);
    const wrapper = await page();
    await wrapper.find("#kachel-install-trial").trigger("click");
    await flushPromises();
    await leaveAndEnter();
    await ready(wrapper);
    expect(wrapper.find("[data-write=recovery]").exists(), "not before the writing").toBe(false);
    await wrapper.find("#kachel-install-write").trigger("click");
    await vi.waitFor(() => expect(wrapper.find("[data-write=done]").exists()).toBe(true));
    const box = wrapper.find("[data-write=recovery]").text();
    expect(box).toContain("Reboot system now");
    expect(box).toContain("Wipe cache partition");
    expect(box).toContain("Failed to mount /cache");
    expect(wrapper.find("[data-write=again]").exists(), "the device just written is no new download mode").toBe(false);
    await leaveAndEnter(true);                           // it restarts
    expect(wrapper.find("[data-write=again]").exists()).toBe(false);
    await leaveAndEnter();                               // and comes back in download mode instead of starting
    await vi.waitFor(() => expect(wrapper.find("[data-write=again]").exists()).toBe(true));
    expect(wrapper.find("[data-write=again]").text()).toContain("Leiser und Ein/Aus 7 s halten.");
  });

  it("says CACHE written in part, not the bootloader, when the transfer breaks half way", async () => {
    answerDialogs(true);
    refuse("end", 9);
    const wrapper = await page();
    await wrapper.find("#kachel-install-trial").trigger("click");
    await flushPromises();
    await leaveAndEnter();
    await wrapper.find("#kachel-install-prepare").trigger("click");
    await vi.waitFor(() => expect(wrapper.find("#kachel-install-prepare").text()).toContain("✓"));
    await wrapper.find("[data-confirm=unlocked] input").setValue(true);
    await wrapper.find("[data-confirm=wipe] input").setValue(true);
    await wrapper.find("#kachel-install-write").trigger("click");
    await vi.waitFor(() => expect(wrapper.find("[data-write=partial]").exists()).toBe(true));
    const text = wrapper.find("[data-write=partial]").text();
    expect(text).toContain("CACHE");
    expect(text).toContain("0xffffffff");
    expect(text).not.toContain("Bootloader");
    expect(wrapper.find("[data-write=failed]").exists()).toBe(false);
  });

  it("says every partition is written, not a refusal at the start, when only the end of the session is not confirmed", async () => {
    answerDialogs(true);
    boot.answer = ({ event }) => (event === "end session" ? null : undefined);
    const wrapper = await page();
    await wrapper.find("#kachel-install-trial").trigger("click");
    await flushPromises();
    await leaveAndEnter();
    await wrapper.find("#kachel-install-prepare").trigger("click");
    await vi.waitFor(() => expect(wrapper.find("#kachel-install-prepare").text()).toContain("✓"));
    await wrapper.find("[data-confirm=unlocked] input").setValue(true);
    await wrapper.find("[data-confirm=wipe] input").setValue(true);
    await wrapper.find("#kachel-install-write").trigger("click");
    await vi.waitFor(() => expect(wrapper.find("[data-write=unconfirmed]").exists()).toBe(true));
    const text = wrapper.find("[data-write=unconfirmed]").text();
    expect(text).toContain("CACHE, VBMETA, BOOT");
    expect(text).not.toContain("right at the start");
    expect(text).not.toContain("Bootloader not unlocked");
    expect(wrapper.find("[data-write=failed]").exists()).toBe(false);
    expect(wrapper.find("[data-write=partial]").exists()).toBe(false);
    expect(wrapper.find("[data-write=recovery]").exists(), "every partition went through: the next start meets the recovery too").toBe(true);
  });

  async function ready(wrapper: ReturnType<typeof mount>) {
    await wrapper.find("#kachel-install-prepare").trigger("click");
    await vi.waitFor(() => expect(wrapper.find("#kachel-install-prepare").text()).toContain("✓"));
    await wrapper.find("[data-confirm=unlocked] input").setValue(true);
    await wrapper.find("[data-confirm=wipe] input").setValue(true);
  }

  it("never writes in the trial's download mode: Install stays closed and says how to enter it again (0.3.12)", async () => {
    answerDialogs(true);
    const wrapper = await page();
    await wrapper.find("#kachel-install-trial").trigger("click");
    await flushPromises();
    await ready(wrapper);
    expect(wrapper.find("[data-write=mode]").attributes("data-mode")).toBe("here");
    expect(wrapper.find("[data-write=mode]").text()).toContain("Leiser und Ein/Aus 7 s halten.");
    expect(wrapper.find("[data-write=mode]").text()).toContain("Lauter und Leiser halten.");
    expect(wrapper.find("#kachel-install-write").attributes("disabled")).toBeDefined();
    await wrapper.find("#kachel-install-write").trigger("click");
    await flushPromises();
    expect(calls, "nothing went to the device").toEqual([]);
    await leaveAndEnter(true);
    expect(wrapper.find("[data-write=mode]").attributes("data-mode")).toBe("away");
    await leaveAndEnter();
    await vi.waitFor(() => expect(wrapper.find("[data-write=mode]").attributes("data-mode")).toBe("back"));
    expect(wrapper.find("#kachel-install-write").attributes("disabled")).toBeUndefined();
    await wrapper.find("#kachel-install-write").trigger("click");
    await vi.waitFor(() => expect(wrapper.find("[data-write=done]").exists()).toBe(true));
    expect(wrapper.find("pre").text()).toContain("connection: fresh handshake, first session of this download mode");
  });

  it("sees the device leave without the disconnect event, from the browser's list alone", async () => {
    answerDialogs(true);
    const wrapper = await page();
    await wrapper.find("#kachel-install-trial").trigger("click");
    await flushPromises();
    await ready(wrapper);
    usb.listeners = {};                                  // no events at all
    usb.present.splice(0, 1, tablet());                  // the trial's device gone, a new one there
    await vi.waitFor(() => expect(wrapper.find("[data-write=mode]").attributes("data-mode")).toBe("back"), { timeout: 2500 });
    await wrapper.find("#kachel-install-write").trigger("click");
    await vi.waitFor(() => expect(wrapper.find("[data-write=done]").exists()).toBe(true));
  });

  it("asks the browser for the tablet when it does not list the new one, and writes nothing on a tablet without a fresh handshake", async () => {
    answerDialogs(true);
    const wrapper = await page();
    (usb as any).seeAgain = false;
    await wrapper.find("#kachel-install-trial").trigger("click");
    await flushPromises();
    await ready(wrapper);
    await leaveAndEnter();
    expect(wrapper.find("[data-write=mode]").attributes("data-mode")).toBe("away");
    // The chooser gives a device whose bootloader does not answer the handshake (it still is the old download mode).
    initializeFails = true;
    await wrapper.find("#kachel-install-write").trigger("click");
    await vi.waitFor(() => expect(wrapper.find("[data-write=fresh]").exists()).toBe(true));
    expect(usb.requestDevice).toHaveBeenCalledTimes(2);
    expect(calls.filter((c) => !["new", "initialize", "close"].includes(c)), "nothing but the handshake").toEqual([]);
    expect(wrapper.find("[data-write=fresh]").text()).toContain("never writes in the download mode of the trial");
  });

  it("writes nothing when the last question is answered no", async () => {
    answerDialogs(false);
    const wrapper = await page();
    await wrapper.find("#kachel-install-trial").trigger("click");
    await flushPromises();
    await leaveAndEnter();
    await wrapper.find("#kachel-install-prepare").trigger("click");
    await vi.waitFor(() => expect(wrapper.find("#kachel-install-prepare").text()).toContain("✓"));
    await wrapper.find("[data-confirm=unlocked] input").setValue(true);
    await wrapper.find("[data-confirm=wipe] input").setValue(true);
    await wrapper.find("#kachel-install-write").trigger("click");
    await flushPromises();
    expect(calls.length).toBe(0);
  });

  it("says a file that does not arrive is a fetch, not the bootloader, and keeps Install closed", async () => {
    answerDialogs(true);
    const wrapper = await page();
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    await wrapper.find("#kachel-install-trial").trigger("click");
    await flushPromises();
    await leaveAndEnter();
    await wrapper.find("#kachel-install-prepare").trigger("click");
    await vi.waitFor(() => expect(wrapper.find("[data-prepare=failed]").exists()).toBe(true));
    expect(wrapper.find("[data-prepare=failed]").text()).toContain("Nothing was written");
    expect(wrapper.find("[data-prepare=failed]").text()).not.toContain("Bootloader");
    await wrapper.find("[data-confirm=unlocked] input").setValue(true);
    await wrapper.find("[data-confirm=wipe] input").setValue(true);
    expect(wrapper.find("#kachel-install-write").attributes("disabled")).toBeDefined();
    expect(calls.length).toBe(0);
  });

  it("writes nothing when a downloaded file is not the one of the profile", async () => {
    answerDialogs(true);
    const wrapper = await page();
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, status: 200, blob: async () => bytes(1000, 9) }) as any));
    await wrapper.find("#kachel-install-trial").trigger("click");
    await flushPromises();
    await leaveAndEnter();
    await wrapper.find("#kachel-install-prepare").trigger("click");
    await vi.waitFor(() => expect(wrapper.find("[data-prepare=failed]").exists()).toBe(true));
    expect(wrapper.find("#kachel-install-write").attributes("disabled")).toBeDefined();
    expect(calls.length).toBe(0);
  });
});

describe("fetching a file (downloadFile)", () => {
  const step = () => ({ file: "boot.img", size: 800, sha256: SUMS.boot });
  const body = (blob: Blob, status = 200) => ({ ok: status < 300, status, blob: async () => blob }) as any;

  it("goes on with a range where the connection broke", async () => {
    const half = new Uint8Array(300).fill(3);
    const rest = bytes(500, 3);
    let call = 0;
    const get = vi.fn(async (_url: string, init: any) => {
      call += 1;
      if (call === 1) return { ok: true, status: 200, body: { getReader: () => {
        let sent = false;
        return { read: async () => { if (sent) throw new TypeError("Failed to fetch"); sent = true;
          return { done: false, value: half }; } };
      } } } as any;
      expect(init.headers.Range).toBe("bytes=300-");
      return body(rest, 206);
    });
    const blob = await downloadFile("x", step(), () => {}, 3, get as any);
    expect(blob.size).toBe(800);
    expect(get).toHaveBeenCalledTimes(2);
  });

  it("starts again when the server sends the whole file instead of the range", async () => {
    let call = 0;
    const get = vi.fn(async () => {
      call += 1;
      if (call === 1) throw new TypeError("Failed to fetch");
      return body(FILES.boot);
    });
    expect((await downloadFile("x", step(), () => {}, 3, get as any)).size).toBe(800);
  });

  it("gives up after three attempts, and on a wrong checksum", async () => {
    const broken = vi.fn(async () => { throw new TypeError("Failed to fetch"); });
    await expect(downloadFile("x", step(), () => {}, 3, broken as any)).rejects.toBeInstanceOf(DownloadFailed);
    expect(broken).toHaveBeenCalledTimes(3);
    const wrong = vi.fn(async () => body(bytes(800, 7)));
    await expect(downloadFile("x", step(), () => {}, 3, wrong as any)).rejects.toThrow("sha256");
  });
});
