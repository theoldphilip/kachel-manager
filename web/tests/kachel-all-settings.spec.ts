// Kachel Manager: every setting of a device as its own menu has it, and the search over them (src/kachel/AllSettings.vue).
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import SettingsTab from "../src/components/SettingsTab.vue";
import { getJson, send } from "../src/api";
import { searched, slider, type SettingsReport } from "../src/kachel/allSettings";
import { useInventoryStore } from "../src/stores/inventory";
import { useScreenStore } from "../src/stores/screen";
import type { Screen } from "../src/types";
import { screenFixture } from "./helpers/fixtures";
import { streamsTo } from "./helpers/fake-event-source";

vi.mock("../src/api", () => ({ api: vi.fn(async () => new Response("{}")), getJson: vi.fn(async () => []), send: vi.fn() }));

const row = (id: string, more: object) => ({ id, group: "screen", section: "", label: id, sub: "", kind: "switch", on: false, value: "", here: false, ...more });
const report = (): SettingsReport => ({ available: true, groups: [{ id: "screen", label: "Bildschirm" }, { id: "network", label: "Netzwerk & Sicherheit" }],
  rows: [
    row("brightness", { label: "Helligkeit", section: "Helligkeit", kind: "step", value: "80%" }),
    row("auto", { label: "Automatische Helligkeit", section: "Helligkeit", on: true }),
    row("textsize", { label: "Textgröße", section: "Aussehen", kind: "choice", value: "100%", options: ["100%", "110%"], current: 0 }),
    row("mode", { label: "Tag- und Nachtmodus", sub: "Hell, dunkel oder automatisch", section: "Aussehen", kind: "choice", options: ["Tag", "Nacht"], current: 1 }),
    row("wifi", { label: "WLAN", group: "network", kind: "choice", value: "Heimnetz", here: true }),
  ] as SettingsReport["rows"] });

const ID = "text.fire_kachel_inbox";
async function page(data: object = report()) {
  useInventoryStore().inventory = { connected: true, entities: [], editor_features: { esp_screens: false },
    screens: [screenFixture({ id: ID, name: "Fire", online: true, kachel: true, layout: { title: "", tiles: [] },
      settings: { owner: "app", keys: [], values: {}, unavailable: [] } } as unknown as Screen)] } as any;
  useScreenStore().selected = ID;
  const wrapper = mount(SettingsTab, { attachTo: document.body });
  open = wrapper;
  await flushPromises();
  stream().send(data);
  await flushPromises();
  return wrapper;
}
const stream = () => streamsTo(`screens/${encodeURIComponent(ID)}/kachel/settings`).at(-1)!;
const reads = (path: string, data: unknown) => vi.mocked(getJson).mockImplementation(async (asked: string) => (asked.includes(path) ? data : []) as any);
let open: { unmount: () => void } | null = null;
afterEach(() => { open?.unmount(); open = null; vi.mocked(send).mockReset(); reads("none", []); });

describe("the search", () => {
  const ids = (query: string) => searched(report(), query).map((r) => r.id);
  it("finds by name first, then by explanation, whatever the umlauts and capitals", () => {
    expect(ids("hell")).toEqual(["brightness", "auto", "mode"]);
    expect(ids("textgrosse")).toEqual(["textsize"]);
    expect(ids("TEXTGRÖSSE")).toEqual(["textsize"]);
    expect(ids("nacht")).toEqual(["mode"]);
    expect(ids("sicherheit")).toEqual(["wifi"]);
    expect(ids("  ")).toEqual([]);
  });
  it("wants every word", () => { expect(ids("automatische hell")).toEqual(["auto"]); });
  it("knows a stepper with an end", () => {
    const step = (value: string) => slider({ ...report().rows[0], value });
    expect(step("80 %")).toEqual({ now: 80, max: 100 });
    expect(step("12 von 30")).toEqual({ now: 12, max: 30 });
    expect(step("+2")).toBeNull();
  });
});

describe("a device's settings", () => {
  it("are sorted into its own categories, in place of the Device page's", async () => {
    const wrapper = await page();
    expect(wrapper.findAll("[data-settings-topic]").map((b) => b.attributes("data-settings-topic")).slice(0, 3)).toEqual(["own-screen", "own-network", "grid"]);
    expect(wrapper.findAll(".kset").map((r) => r.attributes("data-setting"))).toEqual(["brightness", "auto", "textsize", "mode"]);
    await wrapper.find("[data-settings-topic=own-network]").trigger("click");
    expect(wrapper.find("[data-setting=wifi] button").exists()).toBe(false);
    expect(wrapper.find("[data-setting=wifi]").text()).toContain("Heimnetz");
  });

  it("are changed by the device, and follow what it says", async () => {
    const wrapper = await page();
    const after = report(); after.rows[1].on = false;
    vi.mocked(send).mockResolvedValueOnce(after);
    await wrapper.find("[data-setting=auto] [role=switch]").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledWith(`screens/${encodeURIComponent(ID)}/kachel/settings`, "POST", { id: "auto", value: "off" });
    expect(wrapper.find("[data-setting=auto] [role=switch]").attributes("aria-checked")).toBe("false");
    stream().send(report()); // changed back at the device
    await flushPromises();
    expect(wrapper.find("[data-setting=auto] [role=switch]").attributes("aria-checked")).toBe("true");
    const range = wrapper.find("[data-setting=brightness] input");
    vi.mocked(send).mockResolvedValueOnce(report());
    await range.setValue("60"); await range.trigger("change");
    expect(send).toHaveBeenCalledWith(expect.any(String), "POST", { id: "brightness", value: "60" });
  });

  it("go back to what holds when the device refuses", async () => {
    const wrapper = await page();
    vi.mocked(send).mockRejectedValueOnce(new Error("no"));
    reads("kachel/settings", report());
    await wrapper.find("[data-setting=auto] [role=switch]").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-setting=auto] [role=switch]").attributes("aria-checked")).toBe("true");
  });

  it("are searched and changed in the list of hits; the device's other rows lead to their place", async () => {
    reads("kachel/device", [{ section: "screen", rows: [{ key: "pin", label: { en: "PIN" } }] }]);
    const wrapper = await page();
    const search = wrapper.find("input[type=search]");
    await search.setValue("hell"); await flushPromises();
    expect(wrapper.findAll("[data-settings=hits] .kset")).toHaveLength(3);
    expect(wrapper.find("[data-setting=auto]").text()).toContain("Bildschirm › Helligkeit");
    await search.setValue("pin"); await flushPromises();
    await wrapper.find("[data-link=pin]").trigger("click"); await flushPromises();
    expect(wrapper.find("[data-settings-topic=own-network]").attributes("aria-selected")).toBe("true");
    expect((wrapper.find("input[type=search]").element as HTMLInputElement).value).toBe("");
  });

  it("give the chosen category the phone's room, with a way back", async () => {
    const wrapper = await page();
    expect(wrapper.find("#general-settings").classes()).not.toContain("picked");
    await wrapper.find("[data-settings-topic=own-network]").trigger("click");
    expect(wrapper.find("#general-settings").classes()).toContain("picked");
    await wrapper.find(".kachel-settings-topic.back").trigger("click");
    expect(wrapper.find("#general-settings").classes()).not.toContain("picked");
  });

  it("cannot be changed while the device is away", async () => {
    const wrapper = await page();
    stream().send({ offline: true }); await flushPromises();
    expect((wrapper.find("[data-setting=auto] [role=switch]").element as HTMLButtonElement).disabled).toBe(true);
  });

  it("leave an older device as it was", async () => {
    const wrapper = await page({ available: false, groups: [], rows: [] });
    expect(wrapper.find("input[type=search]").exists()).toBe(false);
    expect(wrapper.find("[data-settings-topic=grid]").exists()).toBe(true);
  });
});
