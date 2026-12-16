// Kachel Manager 0.3.31 "Einstellungen gruppieren" (Philip 2026-12-16): the long lists in groups and sub-pages – keys,
// extras, the tablet's screen settings, the Settings tab's topics. Only how they are shown: nothing stored changes.
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import FunctionsPanel from "../src/kachel/FunctionsPanel.vue";
import SettingsTab from "../src/components/SettingsTab.vue";
import { getJson, send } from "../src/api";
import { grouped, keyGroup, SCREEN_GROUPS } from "../src/kachel/groups";
import { openScreen, screenFixture } from "./helpers/fixtures";
import { lastStream } from "./helpers/fake-event-source";
import { useInventoryStore } from "../src/stores/inventory";
import { useScreenStore } from "../src/stores/screen";
import type { Screen } from "../src/types";

vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn() }));
afterEach(() => { vi.mocked(getJson).mockReset(); vi.mocked(send).mockReset(); });

const KACHEL = { id: "text.wz_kachel_inbox", name: "Wohnzimmer", online: true, layout: { title: "", tiles: [] },
  kachel: { version: "4.0.1", board: "gta3xl" } } as unknown as Screen;
const source = (key: string, domains: string[]) => ({ key, name: { en: key, de: key }, domains, device_class: [], required: false });
const SOURCES = { kind: "tiles", room: null, area: "", supported: true, delivered: true,
  offered: [source("garage", ["cover"]), source("car_climate", ["climate"]), source("shopping", ["todo"]), source("tv", ["media_player"])],
  sources: { garage: "cover.garage" },
  choices: { garage: [["cover.garage", "Garage"]], car_climate: [["climate.auto", "Auto"]], shopping: [["todo.einkauf", "Einkauf"]], tv: [["media_player.tv", "TV"]] } };
const FUNCTIONS = { page_turn: { ways: ["swipe"] }, extras: { leave: { gong: false } }, extra_values: { window_open: { minutes: 45 } }, later: { kept: 1 } };

async function functionsPanel(extras: string[]) {
  vi.mocked(getJson).mockImplementation(async (path: string) => path.endsWith("/notices") ? { kinds: ["doorbell"], all: ["doorbell", "mailbox", "parcel", "other"] }
    : path.endsWith("/sources") ? JSON.parse(JSON.stringify(SOURCES)) : path.endsWith("/guest_wifi") ? { ssid: "", security: "WPA", hidden: false, password_set: false }
      : { functions: JSON.parse(JSON.stringify(FUNCTIONS)), supported: true, delivered: true });
  openScreen({ ...KACHEL, kachel_sources: true, kachel_extras: extras } as unknown as Screen);
  const wrapper = mount(FunctionsPanel, { attachTo: document.body });
  await flushPromises();
  return wrapper;
}

describe("the groups", () => {
  it("put a key by its name, else by its first domain, else under More", () => {
    expect(keyGroup(source("door_lock", ["lock"]))).toBe("house");
    expect(keyGroup(source("charge_plan", ["select"]))).toBe("energy");
    expect(keyGroup(source("pool_cover", ["cover"]))).toBe("house");
    expect(keyGroup(source("chores", ["todo"]))).toBe("family");
    expect(keyGroup(source("tv", ["media_player"]))).toBe("other");
    // B7: every parcel calendar goes with the front door.
    expect(keyGroup(source("parcel_cal", ["calendar"]))).toBe("house");
    expect(keyGroup(source("parcel_cal_3", ["calendar"]))).toBe("house");
  });

  it("keep every row of a section, in its order, what no group names under More", () => {
    const rows = ["language", "screen", "night_mode", "something_new", "pin_set"].map((key) => ({ key }));
    const out = grouped(rows, SCREEN_GROUPS);
    expect(out.map((g) => g.group)).toEqual(["light", "night", "look", "lock", "other"]);
    expect(out.flatMap((g) => g.rows).map((r) => r.key).sort()).toEqual(rows.map((r) => r.key).sort());
  });
});

describe("Functions in groups", () => {
  it("has its topics under three headings", async () => {
    const wrapper = await functionsPanel(["morning"]);
    expect(wrapper.findAll("[data-topic-section]").map((s) => s.attributes("data-topic-section"))).toEqual(["use", "hints", "more"]);
    expect(wrapper.findAll("[data-topic]").map((s) => s.attributes("data-topic"))).toEqual(["presence", "controls", "night", "notices", "warnings", "keys", "extras"]);
    wrapper.unmount();
  });

  it("has the keys in groups with how many are chosen, one only device shows them as a list", async () => {
    const wrapper = await functionsPanel([]);
    expect(wrapper.findAll("[data-function=keys] [data-group]").map((g) => g.attributes("data-group"))).toEqual(["house", "energy", "family", "other"]);
    expect(wrapper.find("[data-group=house] [data-group-status]").text()).toBe("1 of 1 chosen");
    expect(wrapper.find("[data-group=energy] [data-group-status]").text()).toBe("0 of 1 chosen");
    expect(wrapper.find("[data-group=house] [data-source=garage]").exists()).toBe(true);
    wrapper.unmount();
  });

  it("has the extras in groups, an idea's settings on a page of its own, back to the list", async () => {
    const wrapper = await functionsPanel(["morning", "leave", "window_open", "photo_frame"]);
    await wrapper.find("[data-topic=extras]").trigger("click");
    expect(wrapper.findAll("[data-function=extras] [data-group]").map((g) => g.attributes("data-group"))).toEqual(["extras-everyday", "extras-house", "extras-tablet"]);
    expect(wrapper.find("[data-group=extras-everyday] [data-group-status]").text()).toBe("2 of 2 on");
    expect(wrapper.find("[data-open=morning]").exists()).toBe(false);
    await wrapper.find("[data-open=window_open]").trigger("click");
    expect(wrapper.find("[data-idea-page=window_open]").isVisible()).toBe(true);
    expect(wrapper.find("[data-extras=list]").isVisible()).toBe(false);
    expect((wrapper.find('[data-extra="window_open.minutes"] input').element as HTMLInputElement).value).toBe("45");
    await wrapper.find("[data-idea-page=window_open] .kf-back").trigger("click");
    expect(wrapper.find("[data-extras=list]").isVisible()).toBe(true);
    wrapper.unmount();
  });

  it("says in red when an idea's key is offered but not chosen, and leads to it", async () => {
    const wrapper = await functionsPanel(["shopping", "morning"]);
    await wrapper.find("[data-topic=extras]").trigger("click");
    expect(wrapper.find("[data-group=extras-everyday] [data-group-status]").classes()).toContain("warn");
    await wrapper.find("[data-missing=shopping]").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-function=keys]").isVisible()).toBe(true);
    expect(wrapper.find("[data-group=family] .kgroup-head").attributes("aria-expanded")).toBe("true");
    wrapper.unmount();
  });

  it("loses nothing: opening every group and idea page and saving one change sends the rest as it was", async () => {
    const wrapper = await functionsPanel(["morning", "leave", "window_open", "shopping", "photo_frame"]);
    for (const topic of wrapper.findAll("[data-topic]")) await topic.trigger("click");
    for (const head of wrapper.findAll(".kgroup-head")) await head.trigger("click");
    for (const open of wrapper.findAll("[data-open]")) { await open.trigger("click"); await wrapper.find("[data-idea-page] .kf-back").trigger("click"); }
    expect(wrapper.find("#kachel-functions-save").attributes("disabled")).toBeDefined();
    await wrapper.find('[data-extra="morning"] .switch').trigger("click");
    vi.mocked(send).mockResolvedValue({ functions: {}, supported: true, delivered: true });
    await wrapper.find("#kachel-functions-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith("screens/text.wz_kachel_inbox/kachel/functions", "PUT",
      { ...FUNCTIONS, extras: { leave: { gong: false }, morning: { on: false } } });
    wrapper.unmount();
  });

  it("splits the notices into what the tablet shows itself and what Home Assistant sends", async () => {
    const wrapper = await functionsPanel([]);
    expect(wrapper.find("[data-notices=watched]").exists()).toBe(true);
    expect(wrapper.findAll("[data-sent]").map((s) => s.attributes("data-sent"))).toEqual(["doorbell", "mailbox", "parcel", "other"]);
    expect(wrapper.find("[data-sent=doorbell]").attributes("aria-checked")).toBe("true");
    wrapper.unmount();
  });
});

describe("a Kachel tablet's settings", () => {
  const DEVICE = [
    { section: "updates", rows: [{ key: "firmware", entity: "update.w_firmware", kind: "update", label: { en: "Kachel version" }, available: true, writable: true,
      value: "4.0.1", latest: "4.0.1", pending: false, installing: false, progress: null }] },
    { section: "screen", rows: [{ key: "screen", entity: "light.w_screen", kind: "light", label: { en: "Screen" }, available: true, writable: true, value: true, brightness: 50 }] },
  ];

  it("are topics at the left, one shown at a time, without the card menu", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new Error("offline"))));
    const tablet = screenFixture({ ...KACHEL, settings: { owner: "screen", keys: [], values: {}, unavailable: [] } } as unknown as Screen);
    useInventoryStore().inventory = { connected: true, entities: [], screens: [tablet], editor_features: { esp_screens: false, tessera_site: false, issues: "https://github.com/theoldphilip/kachel-manager/issues" } } as any;
    useScreenStore().selected = KACHEL.id;
    const page = mount(SettingsTab, { attachTo: document.body });
    await flushPromises();
    lastStream()!.send(DEVICE);
    await flushPromises();
    expect(page.findAll("[data-settings-topic]").map((b) => b.attributes("data-settings-topic"))).toEqual(["screen", "updates", "grid", "health", "issue"]);
    expect(page.find("[data-section=screen]").exists()).toBe(true);
    expect(page.find(".kachel-menu").exists()).toBe(false);
    await page.find("[data-settings-topic=updates]").trigger("click");
    expect(page.find("[data-section=updates]").exists()).toBe(true);
    expect(page.find("[data-section=screen]").exists()).toBe(false);
    await page.find("[data-settings-topic=issue]").trigger("click");
    expect(page.find("#kachel-issue").isVisible()).toBe(true);
    page.unmount();
    vi.unstubAllGlobals();
  });
});
