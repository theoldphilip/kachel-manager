// Kachel Manager: what is set up for a Kachel device, its tab "Functions" (src/kachel/FunctionsPanel.vue): read from the
// add-on, changed here, saved in one go; a tablet that can't take functions yet says so.
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import FunctionsPanel from "../src/kachel/FunctionsPanel.vue";
import { getJson, send } from "../src/api";
import { openScreen } from "./helpers/fixtures";
import { useInventoryStore } from "../src/stores/inventory";
import type { Screen } from "../src/types";

vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn() }));

const SCREEN = { id: "text.fire_kachel_inbox", name: "Fire", online: true, layout: { title: "", tiles: [] } } as unknown as Screen;

afterEach(() => { vi.mocked(getJson).mockReset(); vi.mocked(send).mockReset(); });

async function panel(view: object) {
  vi.mocked(getJson).mockResolvedValue(view);
  openScreen(SCREEN);
  const wrapper = mount(FunctionsPanel);
  await flushPromises();
  return wrapper;
}

describe("a tablet's functions", () => {
  it("are changed here and saved in one go", async () => {
    const wrapper = await panel({ functions: { page_turn: { ways: ["swipe"] } }, supported: true, delivered: true });
    expect(getJson).toHaveBeenCalledWith("screens/text.fire_kachel_inbox/kachel/functions");
    expect(wrapper.find("[data-functions=state]").text()).toBe("The tablet has it");
    expect(wrapper.find("#kachel-functions-save").attributes("disabled")).toBeDefined();
    await wrapper.find("[data-function=page_turn] [data-way=buttons]").trigger("click");
    await wrapper.find("[data-function=assist] .kachel-switch").trigger("click");
    await wrapper.find("[data-function=assist] [data-way=wake_word]").trigger("click");
    await wrapper.find("[data-notice=missed] .switch").trigger("click");
    expect(wrapper.find("[data-functions=state]").text()).toBe("Not saved yet");
    vi.mocked(send).mockResolvedValue({ functions: {}, supported: true, delivered: false });
    await wrapper.find("#kachel-functions-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("screens/text.fire_kachel_inbox/kachel/functions", "PUT", {
      page_turn: { ways: ["swipe", "buttons"] }, assist: { ways: ["tap_clock", "wake_word"] }, notices: { missed: true } });
  });

  it("turns a function off with its last way, and says when the tablet can't take them yet", async () => {
    const wrapper = await panel({ functions: { page_turn: { ways: ["swipe"] } }, supported: false, delivered: false });
    expect(wrapper.find("[data-functions=unsupported]").exists()).toBe(true);
    await wrapper.find("[data-function=page_turn] [data-way=swipe]").trigger("click");
    vi.mocked(send).mockResolvedValue({ functions: {}, supported: false, delivered: false });
    await wrapper.find("#kachel-functions-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("screens/text.fire_kachel_inbox/kachel/functions", "PUT", {});
  });
});

describe("what the Functions tab offers", () => {
  it("only fitting sensors, and per notice a question that offers only what fits", async () => {
    const inv = useInventoryStore();
    inv.inventory.entities.push(
      { id: "binary_sensor.flur_bewegung", name: "Flur Bewegung", area: "Flur", state: "off", words: "motion Bewegung" } as any,
      { id: "binary_sensor.fenster", name: "Fenster", area: "Flur", state: "off", words: "window Fenster" } as any,
      { id: "person.philip", name: "Philip", area: "", state: "home" } as any,
      { id: "event.haustuer_klingel", name: "Haustür Klingel", area: "", state: "unknown", words: "doorbell" } as any,
      { id: "event.taster", name: "Taster", area: "", state: "unknown", words: "button" } as any);
    const wrapper = await panel({ functions: {}, supported: true, delivered: false });
    const vm = wrapper.vm as any;
    const presenceIds = (vm.sensors as [string, string][]).map(([id]) => id);
    expect(presenceIds).toContain("binary_sensor.flur_bewegung");
    expect(presenceIds).toContain("person.philip");
    expect(presenceIds).not.toContain("binary_sensor.fenster");
    expect(wrapper.find("[data-notice=doorbell] .kachel-notice-pick").exists()).toBe(false);
    await wrapper.findAll("[data-notice=doorbell] .seg button")[1].trigger("click");
    expect(wrapper.find("[data-notice=doorbell] .kachel-notice-pick").exists()).toBe(true);
    expect((vm.lists.notices.doorbell as [string, string][]).map(([id]) => id)).toEqual(["event.haustuer_klingel"]);
  });
});

describe("presence by room", () => {
  it("offers Bermuda's area sensors and asks for the rooms that count", async () => {
    const inv = useInventoryStore();
    inv.inventory.entities.push(
      { id: "sensor.philips_uhr_area", name: "Philips Uhr Area", area: "", state: "Wohnzimmer" } as any,
      { id: "sensor.temperatur_wohnzimmer", name: "Temperatur", area: "Wohnzimmer", state: "21" } as any,
      { id: "light.kueche", name: "Küche", area: "Küche", state: "off" } as any);
    const wrapper = await panel({ functions: {}, supported: true, delivered: false });
    const vm = wrapper.vm as any;
    const ids = (vm.sensors as [string, string][]).map(([id]) => id);
    expect(ids).toContain("sensor.philips_uhr_area");
    expect(ids).not.toContain("sensor.temperatur_wohnzimmer");
    expect(wrapper.find("[data-presence=rooms]").exists()).toBe(false);
    vm.addSensor("sensor.philips_uhr_area");
    await flushPromises();
    expect(wrapper.find("[data-presence=rooms]").exists()).toBe(true);
    const rooms = (vm.roomChoices as [string, string][]).map(([r]) => r);
    expect(rooms).toContain("Wohnzimmer");
    expect(rooms).toContain("Küche");
    vm.addRoom("Wohnzimmer");
    expect(vm.draft.presence).toEqual({ entities: ["sensor.philips_uhr_area"], rooms: ["Wohnzimmer"] });
    vm.addSensor("binary_sensor.flur_bewegung");
    vm.dropSensor("sensor.philips_uhr_area");
    expect(vm.draft.presence).toEqual({ entities: ["binary_sensor.flur_bewegung"] });
  });
});

describe("weather warnings", () => {
  it("are chosen from NINA's slots and the DWD, up to five, one as the entity and more as a list", async () => {
    const inv = useInventoryStore();
    const nina = [1, 2, 3, 4, 5, 6].map((i) => ({ id: `binary_sensor.warning_werne_${i}`, name: `NINA Warnungen ${i}`, area: "", state: "off" }) as any);
    inv.inventory.entities.push(...nina,
      { id: "weather.werne", name: "Werne", area: "", state: "sunny" } as any,
      { id: "sensor.werne_current_warning_level", name: "Warnstufe", area: "", state: "0" } as any,
      { id: "sensor.temperatur", name: "Temperatur", area: "", state: "3" } as any,
      { id: "binary_sensor.fenster", name: "Fenster", area: "", state: "off", words: "window" } as any);
    const wrapper = await panel({ functions: {}, supported: true, delivered: false });
    const vm = wrapper.vm as any;
    const ids = (vm.lists.notices.weather as [string, string][]).map(([id]) => id);
    expect(ids).toContain("binary_sensor.warning_werne_1");
    expect(ids).toContain("weather.werne");
    expect(ids).toContain("sensor.werne_current_warning_level");
    expect(ids).not.toContain("sensor.temperatur");
    expect(ids).not.toContain("binary_sensor.fenster");
    await wrapper.findAll("[data-notice=weather] .seg button")[1].trigger("click");
    expect(wrapper.find("[data-notice=weather] [data-warnings]").exists()).toBe(true);
    vm.addWarning("binary_sensor.warning_werne_1");
    expect(vm.draft.notices).toEqual({ weather: "binary_sensor.warning_werne_1" });
    for (const i of [2, 3, 4, 5, 6]) vm.addWarning(`binary_sensor.warning_werne_${i}`);
    expect(vm.draft.notices.weather).toEqual([1, 2, 3, 4, 5].map((i) => `binary_sensor.warning_werne_${i}`));
    vm.dropWarning("binary_sensor.warning_werne_1");
    expect(vm.warnings).toHaveLength(4);
    for (const i of [2, 3, 4]) vm.dropWarning(`binary_sensor.warning_werne_${i}`);
    expect(vm.draft.notices).toEqual({ weather: "binary_sensor.warning_werne_5" });
    vm.dropWarning("binary_sensor.warning_werne_5");
    expect(vm.draft.notices).toBeUndefined();
  });
});

describe("the assistant", () => {
  it("is chosen from the Kachel integration's list and saved with the rest", async () => {
    const wrapper = await panel({ functions: { assist: { ways: ["tap_clock"] } }, supported: true, delivered: true,
      assistant: { entity: "select.neufire_assistant", value: "preferred", options: ["preferred", "Home Assistant"] } });
    expect(wrapper.find("[data-assistant]").exists()).toBe(true);
    (wrapper.vm as any).assistant = "Home Assistant";
    await wrapper.vm.$nextTick();
    vi.mocked(send).mockResolvedValue({ functions: { assist: { ways: ["tap_clock"] } }, supported: true, delivered: true,
      assistant: { entity: "select.neufire_assistant", value: "Home Assistant", options: ["preferred", "Home Assistant"] } });
    await wrapper.find("#kachel-functions-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("screens/text.fire_kachel_inbox/kachel/functions", "PUT", { assist: { ways: ["tap_clock"] }, assistant: "Home Assistant" });
  });
});

describe("the good-night check", () => {
  it("takes screens and appliances beside the pages, up to twelve", async () => {
    const inv = useInventoryStore();
    inv.inventory.entities.push(
      { id: "media_player.frame", name: "The Frame", area: "", state: "on" } as any,
      { id: "sensor.waschmaschine_betriebszustand", name: "Waschmaschine", area: "", state: "Fertig" } as any,
      { id: "sensor.temperatur_flur", name: "Temperatur", area: "", state: "20" } as any);
    const wrapper = await panel({ functions: {}, supported: true, delivered: false });
    const vm = wrapper.vm as any;
    const ids = (vm.checkChoices as [string, string][]).map(([id]) => id);
    expect(ids).toContain("media_player.frame");
    expect(ids).toContain("sensor.waschmaschine_betriebszustand");
    expect(ids).not.toContain("sensor.temperatur_flur");
    vm.addCheck("media_player.frame");
    expect(vm.draft.check).toEqual({ extra: ["media_player.frame"] });
    vm.dropCheck("media_player.frame");
    expect(vm.draft.check).toBeUndefined();
  });
});
