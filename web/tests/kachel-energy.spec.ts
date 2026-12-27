// Kachel Manager 1.0.19: solar power and the car on the screensaver (kachel_energy.py): the topic comes with the device,
// each card has its switch, offers sensors that fit and says what it still needs. All entities are made up.
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import EnergyPanel from "../src/kachel/EnergyPanel.vue";
import EntitySelect from "../src/kachel/EntitySelect.vue";
import FunctionsPanel from "../src/kachel/FunctionsPanel.vue";
import { getJson } from "../src/api";
import { useInventoryStore } from "../src/stores/inventory";
import { openScreen } from "./helpers/fixtures";
import type { Screen } from "../src/types";
import de from "../../screen_manager/translations/de.json";
import en from "../../screen_manager/translations/en.json";

vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn() }));
beforeEach(() => setActivePinia(createPinia()));
afterEach(() => { vi.mocked(getJson).mockReset(); });
const last = (wrapper: any) => wrapper.emitted("update:modelValue").at(-1)[0];

describe("Energy and car", () => {
  it("is a topic only of a device that has the cards", async () => {
    vi.mocked(getJson).mockImplementation(async (path: string) => path.endsWith("/functions")
      ? { functions: { energy: { solar: { on: true, now: "sensor.dach" }, car: { on: false, soc: "sensor.auto" } } }, supported: true, delivered: true } : { kinds: [], all: [] });
    const screen = { id: "text.bad", name: "Bad", online: true, layout: { title: "", tiles: [] }, kachel: { version: "0.1.0", board: "checkers" } } as unknown as Screen;
    openScreen(screen);
    let wrapper = mount(FunctionsPanel);
    await flushPromises();
    expect(wrapper.find('[data-topic="energy"]').exists()).toBe(false);
    openScreen({ ...screen, kachel_energy: true } as unknown as Screen);
    wrapper = mount(FunctionsPanel);
    await flushPromises();
    const said = wrapper.find('[data-topic="energy"]').text();
    expect(said).toContain(de.editor.kachel_functions.energy.solar.title);
    expect(said).not.toContain(de.editor.kachel_functions.energy.car.title);
  });

  it("switches each card and keeps the other", async () => {
    const wrapper = mount(EnergyPanel, { props: { modelValue: { car: { on: true, soc: "sensor.auto" } } } });
    expect(wrapper.findAll('[data-energy-field^="solar."]').length).toBe(0);
    await wrapper.find('[data-energy-on="solar"]').trigger("click");
    expect(last(wrapper)).toEqual({ solar: { on: true }, car: { on: true, soc: "sensor.auto" } });
    await wrapper.setProps({ modelValue: last(wrapper) });
    expect(wrapper.text()).toContain(de.editor.kachel_functions.energy.solar.need);
    expect(wrapper.text()).not.toContain(de.editor.kachel_functions.energy.car.need);
    await wrapper.find('[data-energy-on="car"]').trigger("click");
    expect(last(wrapper).car).toEqual({ on: false, soc: "sensor.auto" });
  });

  it("offers what fits, the likely ones first, and keeps the peak within reason", async () => {
    (useInventoryStore() as any).inventory = { screens: [], entities: [{ id: "sensor.abluft", name: "Abluft", unit: "W" }, { id: "sensor.pv_dach", name: "PV Dach", unit: "kW" },
      { id: "sensor.pv_temperatur", name: "PV Temperatur", unit: "°C" }, { id: "light.pv", name: "PV Licht" }] };
    const wrapper = mount(EnergyPanel, { props: { modelValue: { solar: { on: true } } } });
    const now = wrapper.find('[data-energy-field="solar.now"]').findComponent(EntitySelect);
    expect((now.props("options") as [string, string][]).map(([id]) => id)).toEqual(["", "sensor.pv_dach", "sensor.abluft"]);
    now.vm.$emit("update:modelValue", "sensor.pv_dach");
    expect(last(wrapper)).toEqual({ solar: { on: true, now: "sensor.pv_dach" } });
    const calls = wrapper.emitted("update:modelValue")!.length;
    await wrapper.find("#energy-peak").setValue("0");
    expect(wrapper.emitted("update:modelValue")!.length).toBe(calls);
    await wrapper.find("#energy-peak").setValue("7.5");
    expect(last(wrapper).solar.peak).toBe(7.5);
  });

  it("has the same words in both languages", () => {
    const keys = (o: any, at = ""): string[] => Object.entries(o).flatMap(([k, v]) => (typeof v === "object" ? keys(v, `${at}${k}.`) : [`${at}${k}`]));
    expect(keys(de.editor.kachel_functions.energy)).toEqual(keys(en.editor.kachel_functions.energy));
  });
});
