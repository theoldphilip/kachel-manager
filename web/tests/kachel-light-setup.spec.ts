// Kachel Manager: Kachel light set up from the browser, L2 read only (src/kachel/LightSetupView.vue, adb.ts, adb-webusb.ts):
// what the device answers read the way kiosk.sh reads it, a verdict on what the next stage may do, only reading verbs in
// the lock, and the page showing the checked release and the tablet.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  READ, parseAccounts, parseBroadcast, parseInstalled, parseOwners, parsePackages, parseVersion, readStatus, verdict,
  type AdbLink, type LightApp, type LightStatus,
} from "../src/kachel/adb";

vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn() }));
vi.mock("../src/kachel/adb-webusb", () => ({ connect: vi.fn(), AdbConnectError: class extends Error { constructor(public reason: string) { super(reason); } } }));
import { getJson } from "../src/api";
import { connect } from "../src/kachel/adb-webusb";
import LightSetupView from "../src/kachel/LightSetupView.vue";

const APP: LightApp = { package: "app.kachel.light", admin: "app.kachel.light/.KioskAdmin", control: "app.kachel.light/.KioskControl",
  start: "app.kachel.light/.MainActivity", min_sdk: 30 };

// What an SM-X130 answers, set up (kiosk.sh status, 30.11.).
const ANSWERS: Record<string, string> = {
  "getprop ro.product.model": "SM-X130\r\n",
  "getprop ro.product.device": "gta11wifi\n",
  "getprop ro.build.version.release": "16\n",
  "getprop ro.build.version.sdk": "36\n",
  "getprop ro.build.display.id": "BP2A.250605.031.A3.X130XXS4BZG6\n",
  "dumpsys account": "Accounts: 0\n",
  "dpm list-owners": "1 owner:\nUser  0: admin=app.kachel.light/.KioskAdmin,DeviceOwner,Affiliated\n",
  "pm list packages app.kachel.light": "package:app.kachel.light\n",
  "dumpsys package app.kachel.light": "Packages:\n  Package [app.kachel.light] (1a2b):\n    versionCode=480394 minSdk=30 targetSdk=34\n    versionName=0.1.0-b2\n",
  "am broadcast -a app.kachel.light.KIOSK_STATE -n app.kachel.light/.KioskControl":
    "Broadcasting: Intent { act=app.kachel.light.KIOSK_STATE }\nBroadcast completed: result=0, data=\"on, lock task on, Android 16\"\n",
  "cmd location is-location-enabled": "true\n",
  "pm list packages -d": "package:com.samsung.android.bixby.agent\npackage:com.facebook.katana\n",
};

function fakeLink(answers = ANSWERS): AdbLink & { sent: string[] } {
  const sent: string[] = [];
  return { serial: "R9XW", sent, run: vi.fn(async (argv: readonly string[]) => { sent.push(argv.join(" ")); return answers[argv.join(" ")] ?? ""; }),
    close: vi.fn(async () => {}) };
}

afterEach(() => { vi.mocked(getJson).mockReset(); vi.mocked(connect).mockReset(); });

describe("what the tablet answers", () => {
  it("is read as kiosk.sh reads it", () => {
    expect(parseAccounts("Accounts: 2\n  Account {name=a@b.c, type=com.google}\n  Account {name=x, type=com.osp.app.signin}\n  Account {name=y, type=com.google}\n"))
      .toEqual({ count: 3, types: ["com.google", "com.osp.app.signin"] });
    expect(parseOwners(ANSWERS["dpm list-owners"])).toBe("app.kachel.light/.KioskAdmin");
    expect(parseOwners("no owners\n")).toBeNull();
    expect(parseInstalled("package:app.kachel.light.debug\n", "app.kachel.light")).toBe(false);
    expect(parseVersion(ANSWERS["dumpsys package app.kachel.light"])).toEqual({ name: "0.1.0-b2", code: 480394 });
    expect(parseBroadcast(ANSWERS["am broadcast -a app.kachel.light.KIOSK_STATE -n app.kachel.light/.KioskControl"])).toBe("on, lock task on, Android 16");
    expect(parsePackages("package:b\r\npackage:a\n")).toEqual(["a", "b"]);
  });

  it("gives the whole status, and a set-up tablet is only updated", async () => {
    const link = fakeLink();
    const lines: string[] = [];
    const status = await readStatus(link, APP, (l) => lines.push(l));
    expect(status).toMatchObject({ model: "SM-X130", sdk: 36, owner: "app.kachel.light/.KioskAdmin", installed: true,
      version: { name: "0.1.0-b2", code: 480394 }, kiosk: "on, lock task on, Android 16", location: true, accounts: { count: 0 } });
    expect(status.disabled).toEqual(["com.facebook.katana", "com.samsung.android.bixby.agent"]);
    expect(verdict(status, APP)).toEqual({ can: "update", why: [] });
    expect(lines[0]).toBe("$ getprop ro.product.model");
  });

  it("a fresh tablet can be set up; accounts, another owner or an old Android stop it", () => {
    const fresh: LightStatus = { model: "SM-X130", device: "x", android: "16", sdk: 36, build: "b", accounts: { count: 0, types: [] },
      owner: null, installed: false, version: null, kiosk: null, location: false, disabled: [] };
    expect(verdict(fresh, APP).can).toBe("setup");
    expect(verdict({ ...fresh, accounts: { count: 1, types: ["com.google"] } }, APP)).toEqual({ can: "none", why: ["accounts"] });
    expect(verdict({ ...fresh, owner: "com.other/.Admin" }, APP)).toEqual({ can: "none", why: ["owner"] });
    expect(verdict({ ...fresh, sdk: 29 }, APP)).toEqual({ can: "none", why: ["sdk"] });
  });
});

describe("the lock in front of adb", () => {
  it("builds no command from a name that is not a package or a property it knows", () => {
    expect(() => READ.installed("x; reboot")).toThrow();
    expect(() => READ.version("app.kachel.light && rm -rf /")).toThrow();
    expect(() => READ.prop("persist.sys.anything" as never)).toThrow();
    expect(() => READ.kioskState({ ...APP, control: "app.kachel.light/.X; reboot" })).toThrow();
  });

  it("knows only reading verbs in this stage, and the transport builds no command of its own", () => {
    const words = Object.values(READ).flatMap((verb) => (verb as (a: any) => string[])(verb === READ.prop ? "ro.product.model" : verb === READ.kioskState ? APP : "app.kachel.light"));
    for (const word of ["install", "uninstall", "set-device-owner", "disable-user", "enable", "reboot", "wipe", "put", "su", "rm", "clear"]) {
      expect(words, word).not.toContain(word);
    }
    const files = ["adb.ts", "adb-webusb.ts", "LightSetupView.vue"].map((f) => readFileSync(resolve(__dirname, "../src/kachel", f), "utf8"));
    for (const text of files) {
      expect(text).not.toMatch(/["'](install|uninstall|set-device-owner|disable-user|reboot|wipe)["']/);
      expect(text).not.toMatch(/\.(install|reboot|sync|framebuffer|tcpip|usb|root|remount)\s*\(/);
    }
    // adb-webusb.ts runs what it is given and nothing else.
    expect(files[1]).not.toMatch(/spawnWaitText\(\s*["'`[]/);
  });
});

const VIEW = { app: APP, signer: "9c7f52729904ddd554cc8009a21e71e93439bcd4bcef67f95e6646a37ca28987", ready: true, error: null, never: [],
  version: "0.1.0-b3", code: 500000, apk: "kachel-light-500000.apk", sha256: "a".repeat(64), size: 40942111, schemes: ["v2", "v3"],
  lists: { safe: ["com.samsung.android.bixby.agent"], careful: [{ package: "com.wssyncmldm", effect: { de: "Keine Updates", en: "No updates" } }], dropped: ["com.google.android.gms"] } };

describe("the page", () => {
  it("shows the checked release and its lists", async () => {
    vi.mocked(getJson).mockResolvedValue(VIEW);
    const wrapper = mount(LightSetupView);
    await flushPromises();
    expect(getJson).toHaveBeenCalledWith("kachel/light");
    expect(wrapper.find("[data-release=ok]").text()).toContain("0.1.0-b3");
    expect(wrapper.find("[data-lists=ok] summary").text()).toContain("1");
    expect(wrapper.find("[data-lists=dropped]").text()).toContain("com.google.android.gms");
  });

  it("says when there is no checked release", async () => {
    vi.mocked(getJson).mockResolvedValue({ ...VIEW, ready: false, error: "signed by another certificate (v2: fea20369…)", lists: undefined });
    const wrapper = mount(LightSetupView);
    await flushPromises();
    expect(wrapper.find("[data-release=error]").text()).toContain("another certificate");
  });

  it("reads the tablet, shows it and closes the connection", async () => {
    vi.mocked(getJson).mockResolvedValue(VIEW);
    const link = fakeLink();
    vi.mocked(connect).mockResolvedValue(link);
    Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
    Object.defineProperty(navigator, "usb", { value: {}, configurable: true });
    const wrapper = mount(LightSetupView);
    await flushPromises();
    await wrapper.find("#kachel-light-check").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-row=device]").text()).toContain("SM-X130");
    expect(wrapper.find("[data-row=app]").text()).toContain("0.1.0-b3");  // a newer one is there
    expect(wrapper.find("[data-verdict=update]").exists()).toBe(true);
    expect(link.close).toHaveBeenCalled();
    expect(link.sent.every((c) => /^(getprop|dumpsys|dpm list-owners|pm list packages|am broadcast|cmd location)/.test(c))).toBe(true);
  });
});
