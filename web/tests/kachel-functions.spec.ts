// Kachel Manager: what is set up for a Kachel device, its tab "Functions" (src/kachel/FunctionsPanel.vue): read from the
// add-on, changed here, saved in one go; a tablet that can't take functions yet says so.
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import UiSelect from "../src/components/ui/UiSelect.vue";
import FunctionsPanel from "../src/kachel/FunctionsPanel.vue";
import SourcesPanel from "../src/kachel/SourcesPanel.vue";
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
  it("only fitting sensors, and per notice a choice of only what fits", async () => {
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
    expect(wrapper.find("#kachel-notice-doorbell").exists()).toBe(true);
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
    const nina = [1, 2, 3, 4, 5, 6].map((i) => ({ id: `binary_sensor.warning_ort_${i}`, name: `NINA Warnungen ${i}`, area: "", state: "off" }) as any);
    inv.inventory.entities.push(...nina,
      { id: "weather.ort", name: "Ort", area: "", state: "sunny" } as any,
      { id: "sensor.ort_current_warning_level", name: "Warnstufe", area: "", state: "0" } as any,
      { id: "sensor.temperatur", name: "Temperatur", area: "", state: "3" } as any,
      { id: "binary_sensor.fenster", name: "Fenster", area: "", state: "off", words: "window" } as any);
    const wrapper = await panel({ functions: {}, supported: true, delivered: false });
    const vm = wrapper.vm as any;
    const ids = (vm.lists.notices.weather as [string, string][]).map(([id]) => id);
    expect(ids).toContain("binary_sensor.warning_ort_1");
    expect(ids).toContain("weather.ort");
    expect(ids).toContain("sensor.ort_current_warning_level");
    expect(ids).not.toContain("sensor.temperatur");
    expect(ids).not.toContain("binary_sensor.fenster");
    expect(wrapper.find("[data-notice=weather] [data-warnings]").exists()).toBe(true);
    vm.addWarning("binary_sensor.warning_ort_1");
    expect(vm.draft.notices).toEqual({ weather: "binary_sensor.warning_ort_1" });
    for (const i of [2, 3, 4, 5, 6]) vm.addWarning(`binary_sensor.warning_ort_${i}`);
    expect(vm.draft.notices.weather).toEqual([1, 2, 3, 4, 5].map((i) => `binary_sensor.warning_ort_${i}`));
    vm.dropWarning("binary_sensor.warning_ort_1");
    expect(vm.warnings).toHaveLength(4);
    for (const i of [2, 3, 4]) vm.dropWarning(`binary_sensor.warning_ort_${i}`);
    expect(vm.draft.notices).toEqual({ weather: "binary_sensor.warning_ort_5" });
    vm.dropWarning("binary_sensor.warning_ort_5");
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

// Layout v2a (Philip, 2026-12-15): topics at the left, one save bar for the functions, the notices sent here and the keys.
// Nothing stored before is lost by the new layout: what is not touched goes back as it came.
const KACHEL = { ...SCREEN, kachel: { version: "4.0.1", board: "gta3xl" } } as unknown as Screen;
const STORED = {
  presence: { entities: ["sensor.philips_uhr_area", "binary_sensor.flur_bewegung"], rooms: ["Wohnzimmer"] },
  page_turn: { ways: ["swipe", "remote"] },
  assist: { ways: ["tap_clock"], pipeline: "Home Assistant" },
  notices: { doorbell: "event.haustuer_klingel", post: "binary_sensor.briefkasten", parcels: "sensor.pakete", waste: "calendar.abfall",
    weather: ["binary_sensor.warning_ort_1", "binary_sensor.warning_ort_2"], missed: true },
  check: { extra: ["media_player.frame"] },
  later: { kept: 1 },
};
async function kachelPanel(functions: object, kinds: string[]) {
  vi.mocked(getJson).mockImplementation(async (path: string) => path.endsWith("/notices")
    ? { kinds, all: ["doorbell", "mailbox", "parcel", "other"] } : { functions, supported: true, delivered: true });
  openScreen(KACHEL);
  const wrapper = mount(FunctionsPanel);
  await flushPromises();
  return wrapper;
}

describe("the layout with topics", () => {
  it("keeps every stored setting: opening each topic changes nothing, one change sends all the rest as it was", async () => {
    const wrapper = await kachelPanel(JSON.parse(JSON.stringify(STORED)), ["doorbell", "other"]);
    expect(wrapper.findAll("[data-topic]").map((b) => b.attributes("data-topic"))).toEqual(["presence", "controls", "night", "notices", "warnings"]);
    for (const topic of wrapper.findAll("[data-topic]")) await topic.trigger("click");
    expect(wrapper.find("#kachel-functions-save").attributes("disabled")).toBeDefined();
    expect(wrapper.find("[data-functions=state]").text()).toBe("The tablet has it");
    await wrapper.find("[data-notice=missed] .switch").trigger("click");
    await wrapper.find("[data-notice=missed] .switch").trigger("click");
    expect(wrapper.find("#kachel-functions-save").attributes("disabled")).toBeDefined();
    await wrapper.find("[data-function=page_turn] [data-way=buttons]").trigger("click");
    vi.mocked(send).mockResolvedValue({ functions: {}, supported: true, delivered: true });
    await wrapper.find("#kachel-functions-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith("screens/text.fire_kachel_inbox/kachel/functions", "PUT",
      { ...STORED, page_turn: { ways: ["swipe", "remote", "buttons"] } });
  });

  it("says each topic's state in plain words, one not set up in red", async () => {
    const wrapper = await kachelPanel({ page_turn: { ways: ["swipe"] }, notices: { doorbell: "event.haustuer_klingel" } }, ["doorbell"]);
    const status = (topic: string) => wrapper.find(`[data-topic=${topic}] [data-status]`);
    expect(status("presence").text()).toBe("Not set up");
    expect(status("presence").classes()).toContain("off");
    expect(status("controls").text()).toBe("Swipe");
    expect(status("notices").text()).toBe("Doorbell · 1 pop-up to this tablet");
    expect(status("warnings").classes()).toContain("off");
    expect(status("night").classes()).not.toContain("off");
  });

  it("sends the notices of Home Assistant here from the Notices topic, saved by the same bar, and discards", async () => {
    const wrapper = await kachelPanel({}, ["doorbell", "other"]);
    expect(wrapper.find("[data-sent=doorbell]").attributes("aria-checked")).toBe("true");
    expect(wrapper.find("[data-sent=mailbox]").attributes("aria-checked")).toBe("false");
    await wrapper.find("[data-sent=mailbox]").trigger("click");
    await wrapper.find("#kachel-functions-discard").trigger("click");
    expect(wrapper.find("[data-sent=mailbox]").attributes("aria-checked")).toBe("false");
    expect(wrapper.find("#kachel-functions-save").attributes("disabled")).toBeDefined();
    await wrapper.find("[data-sent=parcel]").trigger("click");
    vi.mocked(send).mockResolvedValue({ kinds: ["doorbell", "other", "parcel"], all: ["doorbell", "mailbox", "parcel", "other"] });
    await wrapper.find("#kachel-functions-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith("screens/text.fire_kachel_inbox/kachel/notices", "PUT", { kinds: ["doorbell", "other", "parcel"] });
  });

  it("has the keys of a tablet that offers sources as a topic, saved by the same bar", async () => {
    const SOURCES = { kind: "tiles", offered: [{ key: "garage", name: { en: "Garage", de: "Garage" }, domains: ["cover"], device_class: [], required: false },
      { key: "car_climate", name: { en: "Car climate", de: "Klimatisierung" }, domains: ["climate"], device_class: [], required: false }],
      sources: { garage: "cover.garage_door" }, room: null, area: "Wohnzimmer",
      choices: { garage: [["cover.garage_door", "Garagentor"]], car_climate: [["climate.auto_climate_control", "Auto"]] }, supported: true, delivered: true };
    vi.mocked(getJson).mockImplementation(async (path: string) => path.endsWith("/notices") ? { kinds: [], all: ["doorbell", "mailbox", "parcel", "other"] }
      : path.endsWith("/sources") ? SOURCES : { functions: {}, supported: true, delivered: true });
    openScreen({ ...KACHEL, kachel_sources: true } as unknown as Screen);
    const wrapper = mount(FunctionsPanel);
    await flushPromises();
    expect(wrapper.find("[data-topic=keys] [data-status]").text()).toBe("1 of 2 set");
    await wrapper.find("[data-topic=keys]").trigger("click");
    expect(wrapper.find("[data-function=keys] #kachel-sources").exists()).toBe(true);
    expect(wrapper.find("[data-function=keys] .kachel-sources-bar").exists()).toBe(false);
    (wrapper.findComponent(SourcesPanel).vm as any).choose("car_climate", "climate.auto_climate_control");
    await flushPromises();
    expect(wrapper.find("[data-topic=keys] [data-status]").text()).toBe("2 of 2 set");
    expect(wrapper.find("[data-functions=state]").text()).toBe("Not saved yet");
    vi.mocked(send).mockResolvedValue({ ...SOURCES, sources: { garage: "cover.garage_door", car_climate: "climate.auto_climate_control" } });
    await wrapper.find("#kachel-functions-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith("screens/text.fire_kachel_inbox/kachel/sources", "PUT",
      { sources: { garage: "cover.garage_door", car_climate: "climate.auto_climate_control" }, room: null });
  });

  it("sets the tablet's own settings of a topic, in plain words, saved by the same bar", async () => {
    const SECTIONS = [
      { section: "screen", rows: [
        { key: "off_when_the_room_is_empty", entity: "select.wz_off_when_the_room_is_empty", kind: "select", value: "Off", options: ["Off", "1 minute", "5 minutes"], available: true, writable: true },
        { key: "screen_off_when_nobody_is_near", entity: "number.wz_screen_off_when_nobody_is_near", kind: "number", value: 5, available: true, writable: true }] },
      { section: "pages", rows: [
        { key: "turn_pages_with", entity: "select.wz_turn_pages_with", kind: "select", value: "Volume keys", options: ["Remote control", "Volume keys", "Off"], available: true, writable: true }] },
    ];
    vi.mocked(getJson).mockImplementation(async (path: string) => path.endsWith("/notices") ? { kinds: [], all: ["doorbell", "mailbox", "parcel", "other"] }
      : path.endsWith("/device") ? SECTIONS : { functions: { page_turn: { ways: ["buttons"] } }, supported: true, delivered: true });
    openScreen(KACHEL);
    const wrapper = mount(FunctionsPanel);
    await flushPromises();
    const vm = wrapper.vm as any;
    expect(wrapper.find("[data-function=presence] [data-device=off_when_the_room_is_empty]").text()).toContain("Screen off when the room is empty");
    expect(vm.deviceChoices("off_when_the_room_is_empty")).toEqual([["Off", "Off"], ["1 minute", "after 1 minute"], ["5 minutes", "after 5 minutes"]]);
    expect(vm.deviceChoices("turn_pages_with").map(([, w]: [string, string]) => w)).toEqual(["Remote", "Volume keys", "Off"]);
    expect(wrapper.find("[data-function=controls] [data-device=turn_pages_with]").exists()).toBe(true);
    expect(vm.minuteChoices("screen_off_when_nobody_is_near")[0]).toEqual(["0", "Off"]);
    expect(wrapper.find("#kachel-functions-save").attributes("disabled")).toBeDefined();
    vm.deviceDraft.off_when_the_room_is_empty = "5 minutes";
    vm.deviceDraft.screen_off_when_nobody_is_near = 10;
    await flushPromises();
    vi.mocked(send).mockResolvedValue({ ok: true });
    await wrapper.find("#kachel-functions-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledTimes(2);
    expect(send).toHaveBeenCalledWith("screens/text.fire_kachel_inbox/kachel/device", "POST", { entity: "select.wz_off_when_the_room_is_empty", value: "5 minutes" });
    expect(send).toHaveBeenCalledWith("screens/text.fire_kachel_inbox/kachel/device", "POST", { entity: "number.wz_screen_off_when_nobody_is_near", value: 10 });
    expect(wrapper.find("#kachel-functions-save").attributes("disabled")).toBeDefined();
  });

  it("has the tablet's extras as a topic, each idea and sub-point on or off by itself, only what is off stored", async () => {
    const wrapper = await kachelPanel({ extras: { leave: { gong: false } }, page_turn: { ways: ["swipe"] } }, []);
    expect(wrapper.find("[data-topic=extras]").exists()).toBe(false);
    openScreen({ ...KACHEL, kachel_extras: ["morning", "leave"] } as unknown as Screen);
    await flushPromises();
    expect(wrapper.find("[data-topic=extras] [data-status]").text()).toBe("2 of 2 on");
    const sw = (key: string) => wrapper.find(`[data-extra="${key}"] .switch`);
    expect(sw("leave.gong").attributes("aria-checked")).toBe("false");
    expect(sw("leave.car_climate").attributes("aria-checked")).toBe("true");
    await sw("leave").trigger("click");
    expect(sw("leave.car_climate").attributes("aria-checked")).toBe("false");
    expect(sw("leave.car_climate").attributes("disabled")).toBeDefined();
    expect(wrapper.find("[data-topic=extras] [data-status]").text()).toBe("1 of 2 on");
    await sw("leave").trigger("click");
    expect(sw("leave.gong").attributes("aria-checked")).toBe("true");
    await sw("morning").trigger("click");
    vi.mocked(send).mockResolvedValue({ functions: {}, supported: true, delivered: true });
    await wrapper.find("#kachel-functions-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("screens/text.fire_kachel_inbox/kachel/functions", "PUT",
      { page_turn: { ways: ["swipe"] }, extras: { morning: { on: false } } });
  });

  it("sets the values of an idea, keeps only what is not the default, and the photo frame's folder", async () => {
    const wrapper = await kachelPanel({ extra_values: { window_open: { minutes: 45 } }, photo_folder: "media-source://media_source/local/fotos" }, []);
    openScreen({ ...KACHEL, kachel_extras: ["bins_eve", "window_open", "photo_frame"] } as unknown as Screen);
    await flushPromises();
    const input = (key: string) => wrapper.find(`[data-extra="${key}"] input`);
    expect((input("window_open.minutes").element as HTMLInputElement).value).toBe("45");
    expect((input("window_open.below").element as HTMLInputElement).value).toBe("12");
    expect((input("bins_eve.at").element as HTMLInputElement).value).toBe("19:00");
    expect(wrapper.find("#frame-folder").text()).toContain("fotos");
    await input("bins_eve.at").setValue("20:30");
    await input("bins_eve.at").trigger("change");
    await input("window_open.minutes").setValue("30");
    await input("window_open.minutes").trigger("change");
    await input("window_open.below").setValue("99");
    await input("window_open.below").trigger("change");
    vi.mocked(send).mockResolvedValue({ functions: {}, supported: true, delivered: true });
    await wrapper.find("#kachel-functions-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("screens/text.fire_kachel_inbox/kachel/functions", "PUT",
      { extra_values: { bins_eve: { at: "20:30" } }, photo_folder: "media-source://media_source/local/fotos" });
  });

  it("offers the football clubs once the extra's page opens, and keeps the one chosen", async () => {
    vi.mocked(getJson).mockImplementation(async (path: string) => path.endsWith("/notices") ? { kinds: [], all: [] }
      : path === "kachel/football/teams" ? { teams: [{ id: 7, name: "Borussia Dortmund" }, { id: 65, name: "1. FC Köln" }] }
      : { functions: { football_team: { id: 99, name: "SV Beispiel" } }, supported: true, delivered: true });
    openScreen({ ...KACHEL, kachel_extras: ["football"] } as unknown as Screen);
    const wrapper = mount(FunctionsPanel);
    await flushPromises();
    expect(getJson).not.toHaveBeenCalledWith("kachel/football/teams");
    await wrapper.find("[data-open=football]").trigger("click");
    await flushPromises();
    expect(getJson).toHaveBeenCalledWith("kachel/football/teams");
    const select = (wrapper.findAllComponents(UiSelect) as unknown as { props(name: string): unknown; vm: { $emit(name: string, value: string): void } }[])
      .find((item) => item.props("id") === "football-team")!;
    expect(select.props("modelValue")).toBe("99");
    expect((select.props("options") as [string, string][]).map(([id]) => id)).toEqual(["", "99", "7", "65"]);
    select.vm.$emit("update:modelValue", "7");
    vi.mocked(send).mockResolvedValue({ functions: {}, supported: true, delivered: true });
    await flushPromises();
    await wrapper.find("#kachel-functions-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("screens/text.fire_kachel_inbox/kachel/functions", "PUT",
      { football_team: { id: 7, name: "Borussia Dortmund" } });
  });

  it("turns off only the headlines' pictures, for a tablet that shows headlines", async () => {
    vi.mocked(getJson).mockImplementation(async (path: string) => path.endsWith("/notices") ? { kinds: [], all: [] }
      : { functions: {}, supported: true, delivered: true });
    openScreen({ ...KACHEL, kachel_extras: ["news"] } as unknown as Screen);
    const wrapper = mount(FunctionsPanel);
    await flushPromises();
    await wrapper.find("[data-open=news]").trigger("click");
    await flushPromises();
    await wrapper.find('[data-extra="news.pictures"] .switch').trigger("click");
    vi.mocked(send).mockResolvedValue({ functions: {}, supported: true, delivered: true });
    await wrapper.find("#kachel-functions-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("screens/text.fire_kachel_inbox/kachel/functions", "PUT",
      { extras: { news: { pictures: false } } });
  });

  it("sets when the screensaver's card of the bins comes, and turns another card off", async () => {
    vi.mocked(getJson).mockImplementation(async (path: string) => path.endsWith("/notices") ? { kinds: [], all: [] }
      : { functions: {}, supported: true, delivered: true });
    openScreen({ ...KACHEL, kachel_extras: ["card_bins", "card_warning", "card_house", "card_trip"] } as unknown as Screen);
    const wrapper = mount(FunctionsPanel);
    await flushPromises();
    for (const card of ["card_bins", "card_warning", "card_house", "card_trip"]) expect(wrapper.find(`[data-extra=${card}]`).exists()).toBe(true);
    await wrapper.find('[data-extra="card_trip"] .switch').trigger("click");
    await wrapper.find("[data-open=card_bins]").trigger("click");
    await flushPromises();
    await wrapper.find("#extra-card_bins-at").setValue("18:30");
    vi.mocked(send).mockResolvedValue({ functions: {}, supported: true, delivered: true });
    await wrapper.find("#kachel-functions-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("screens/text.fire_kachel_inbox/kachel/functions", "PUT",
      { extras: { card_trip: { on: false } }, extra_values: { card_bins: { at: "18:30" } } });
  });

  it("sets the good-night symbol's hours and turns the bathroom's off", async () => {
    vi.mocked(getJson).mockImplementation(async (path: string) => path.endsWith("/notices") ? { kinds: [], all: [] }
      : { functions: {}, supported: true, delivered: true });
    openScreen({ ...KACHEL, kachel_extras: ["good_night", "bath_busy"] } as unknown as Screen);
    const wrapper = mount(FunctionsPanel);
    await flushPromises();
    await wrapper.find('[data-extra="bath_busy"] .switch').trigger("click");
    await wrapper.find("[data-open=good_night]").trigger("click");
    await flushPromises();
    await wrapper.find("#extra-good_night-from").setValue("21:45");
    vi.mocked(send).mockResolvedValue({ functions: {}, supported: true, delivered: true });
    await wrapper.find("#kachel-functions-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("screens/text.fire_kachel_inbox/kachel/functions", "PUT",
      { extras: { bath_busy: { on: false } }, extra_values: { good_night: { from: "21:45" } } });
  });

  it("keeps the guests' Wi-Fi of the house on its own route, the password never shown, kept unless typed anew", async () => {
    vi.mocked(getJson).mockImplementation(async (path: string) => path.endsWith("/notices") ? { kinds: [], all: [] }
      : path === "kachel/guest_wifi" ? { ssid: "Gast", security: "WPA", hidden: false, password_set: true }
      : { functions: {}, supported: true, delivered: true });
    openScreen({ ...KACHEL, kachel_extras: ["guest_wifi"] } as unknown as Screen);
    const wrapper = mount(FunctionsPanel);
    await flushPromises();
    expect(getJson).toHaveBeenCalledWith("kachel/guest_wifi");
    const password = wrapper.find("#guest-wifi-password");
    expect((password.element as HTMLInputElement).value).toBe("");
    expect(password.attributes("placeholder")).toContain("saved");
    await wrapper.find("#guest-wifi-ssid").setValue("Gäste");
    vi.mocked(send).mockResolvedValue({ ssid: "Gäste", security: "WPA", hidden: false, password_set: true });
    await wrapper.find("#kachel-functions-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith("kachel/guest_wifi", "PUT", { ssid: "Gäste", security: "WPA", hidden: false, password_set: true, password: null });
  });
});
