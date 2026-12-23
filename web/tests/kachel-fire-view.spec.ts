// Kachel Manager: the Fire's installer page (src/kachel/FireInstallView.vue): off until switched on, one step opens the next,
// and what it says when something does not fit or writing stops.
import { flushPromises, mount } from "@vue/test-utils";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn() }));
vi.mock("../src/composables/useConfirm", () => ({ askConfirm: vi.fn(async () => true) }));
vi.mock("../src/kachel/adb-webusb", () => ({ connectTwrp: vi.fn(), AdbConnectError: class extends Error {} }));
vi.mock("../src/kachel/adb-twrp", async (original) => ({ ...(await original<object>()), readTwrp: vi.fn(), toFastboot: vi.fn() }));
vi.mock("../src/kachel/fire-backup", async (original) => ({ ...(await original<object>()), saveAll: vi.fn() }));
vi.mock("../src/kachel/installer", async (original) => ({ ...(await original<object>()), downloadFile: vi.fn(), browserCheck: () => ({ secure: true, usb: true }) }));
import { getJson, send } from "../src/api";
import { readTwrp, toFastboot, TwrpRefused } from "../src/kachel/adb-twrp";
import { connectTwrp } from "../src/kachel/adb-webusb";
import { saveAll } from "../src/kachel/fire-backup";
import { downloadFile } from "../src/kachel/installer";
import FireInstallView from "../src/kachel/FireInstallView.vue";
import { FakeFire } from "./helpers/fastboot-fake";
import { fireParts } from "./helpers/fire-parts";

vi.setConfig({ testTimeout: 20_000 });   // a whole boot (32 MiB) is hashed more than once
let parts: Awaited<ReturnType<typeof fireParts>>;
let fire: FakeFire;
beforeAll(async () => { parts = await fireParts(); });

const SHA = "b".repeat(64);
const view = (over: object = {}, saved: object | null = {}) => ({ enabled: true, tested: false,
  channels: [{ channel: "stable", present: true, profile: parts.profile, problems: [] }],
  backups: saved ? [{ sha256: SHA, partition: "boot", size: 33554432, device: parts.device, saved: 1766490000, origin: "fireos", way_back: true, kernel_known: true, ...saved }] : [], ...over });

beforeEach(() => {
  vi.clearAllMocks();
  fire = new FakeFire();
  Object.defineProperty(navigator, "usb", { configurable: true, value: { requestDevice: vi.fn(async () => fire.usb) } });
  vi.mocked(connectTwrp).mockResolvedValue({ close: async () => {} } as any);
  vi.mocked(readTwrp).mockResolvedValue({ model: "raspite", battery: 80, device: parts.device, images: [] });
  vi.mocked(saveAll).mockResolvedValue(SHA);
  vi.mocked(send).mockResolvedValue(parts.built);
  vi.mocked(downloadFile).mockImplementation(async (url: string) => (url.includes("/built/") ? parts.boot : parts.cache));
});

async function open(answer: object) {
  vi.mocked(getJson).mockResolvedValue(answer);
  const page = mount(FireInstallView);
  await flushPromises();
  const click = async (id: string, until: string) => {
    await page.get(`#kachel-fire-${id}`).trigger("click");
    await vi.waitFor(() => { if (!page.find(until).exists()) throw new Error(`no ${until}`); }, 4000);
  };
  const off = (id: string) => (page.get(`#kachel-fire-${id}`).element as HTMLButtonElement).disabled;
  const checkable = () => vi.waitFor(() => expect(off("check")).toBe(false));
  const ready = async () => {
    await click("twrp", "[data-twrp=read]");
    await checkable();
    await click("check", "[data-check=match]");
    await click("prepare", "[data-step=boot]");
    for (const box of page.findAll("[data-confirm] input")) await box.setValue(true);
  };
  return { page, click, off, checkable, ready };
}

describe("the page", () => {
  it("offers nothing until it is switched on, and says it was never tested", async () => {
    const { page } = await open(view({ enabled: false }));
    expect(page.find("[data-fire=untested]").exists()).toBe(true);
    expect((page.get("#kachel-fire-switch").element as HTMLInputElement).checked).toBe(false);
    expect(page.findAll("button")).toHaveLength(0);
  });

  it("goes from TWRP to the restart, one step after the other", async () => {
    const { page, click, off, ready } = await open(view());
    expect([off("check"), off("prepare"), off("write")]).toEqual([true, true, true]);
    await ready();
    expect(toFastboot).toHaveBeenCalledTimes(1);
    await page.get("[data-confirm=wipe] input").setValue(false);
    expect(off("write")).toBe(true);
    await page.get("[data-confirm=wipe] input").setValue(true);
    expect(fire.flashed).toEqual([]);
    await click("write", "[data-write=done]");
    expect(fire.flashed.map((f) => f.partition)).toEqual(["cache", "boot"]);
  });

  it("does not take a tablet with too little charge", async () => {
    vi.mocked(readTwrp).mockRejectedValue(new TwrpRefused("battery", "31 %"));
    const { page, click, off } = await open(view({}, null));
    await click("twrp", "[data-twrp=error]");
    expect(page.get("[data-twrp=error]").text()).toContain("31 %");
    expect(toFastboot).not.toHaveBeenCalled();
    expect(saveAll).not.toHaveBeenCalled();
    expect(off("check")).toBe(true);
  });

  it("stops before fastboot when the kernel is not a known one", async () => {
    const { click, off } = await open(view({}, { kernel_known: false }));
    await click("twrp", "[data-backup-kernel=unknown]");
    await flushPromises();
    expect(toFastboot).not.toHaveBeenCalled();
    expect(off("check")).toBe(true);
  });

  it("never calls a saved Kachel boot a way back to Fire OS", async () => {
    const { page, ready } = await open(view({}, { origin: "kachel", way_back: false }));
    await ready();
    expect(page.find("[data-backup=kachel]").exists()).toBe(true);
    expect(page.find("[data-write=no-way-back]").exists()).toBe(true);
  });

  it("goes no further with a tablet that does not fit", async () => {
    fire.vars.unlocked = "no";
    const { page, click, off, checkable } = await open(view());
    await click("twrp", "[data-twrp=read]");
    await checkable();
    await click("check", "[data-check=mismatch]");
    expect(page.get("[data-row=unlocked]").text()).toContain("✗");
    expect(off("prepare")).toBe(true);
  });

  it("says what was written when it stops at boot", async () => {
    const { page, click, ready } = await open(view());
    await ready();
    fire.answer = (command) => (command === "flash:boot" ? ["FAILwrite error"] : undefined);
    await click("write", "[data-write=failed]");
    expect(page.get("[data-write=written]").text()).toContain("cache");
    expect(page.find("[data-write=open]").exists()).toBe(true);
    expect(page.get("[data-write=failed]").text()).toContain("write error");
  });

  it("says that nothing was written when another tablet is connected in between", async () => {
    const { click, ready } = await open(view());
    await ready();
    fire.vars.serialno = "G0TEST0000000002";
    await click("write", "[data-write=refused]");
    expect(fire.flashed).toEqual([]);
  });

  it("shows a profile's problems and no steps", async () => {
    const { page } = await open(view({ channels: [{ channel: "stable", present: true, profile: null, problems: ["the signature is wrong"] }] }));
    expect(page.get("[data-profile=problems]").text()).toContain("signature");
    expect(page.find("[data-fire=twrp]").exists()).toBe(false);
  });
});
