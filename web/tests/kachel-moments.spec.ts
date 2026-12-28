// Kachel Manager 1.0.8 „Morgen und Raum“ (kachel_moments.py): the topic comes with the device, each function has its own
// switch, and what is set is what the add-on takes. Names are made up.
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import FunctionsPanel from "../src/kachel/FunctionsPanel.vue";
import MomentsPanel from "../src/kachel/MomentsPanel.vue";
import { getJson, send } from "../src/api";
import { openScreen } from "./helpers/fixtures";
import type { Screen } from "../src/types";
import de from "../../screen_manager/translations/de.json";
import en from "../../screen_manager/translations/en.json";

vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn() }));
beforeEach(() => setActivePinia(createPinia()));
afterEach(() => { vi.mocked(getJson).mockReset(); vi.mocked(send).mockReset(); });

const last = (wrapper: any) => { const all = wrapper.emitted("update:modelValue"); return all[all.length - 1][0]; };

describe("Morning and room", () => {
  it("is a topic only of a device that has it, and is saved with the functions", async () => {
    vi.mocked(getJson).mockImplementation(async (path: string) => path.endsWith("/functions") ? { functions: {}, supported: true, delivered: true } : { kinds: [], all: [] });
    vi.mocked(send).mockImplementation(async (_path: string, _method: any, body: any) => ({ functions: body, supported: true, delivered: false }));
    const screen = { id: "text.bad", name: "Bad", online: true, layout: { title: "", tiles: [] }, kachel: { version: "0.1.0", board: "checkers" } } as unknown as Screen;
    openScreen(screen);
    let wrapper = mount(FunctionsPanel);
    await flushPromises();
    expect(wrapper.find('[data-topic="moments"]').exists()).toBe(false);
    openScreen({ ...screen, kachel_moments: true } as unknown as Screen);
    wrapper = mount(FunctionsPanel);
    await flushPromises();
    await wrapper.find('[data-topic="moments"]').trigger("click");
    await wrapper.find("[data-moments-on]").trigger("click");
    await wrapper.find('[data-moment="brush"]').trigger("click");
    await (wrapper.vm as any).save?.();
    const button = wrapper.findAll(".kachel-functions-bar button").at(-1)!;
    if (!vi.mocked(send).mock.calls.length) await button.trigger("click");
    await flushPromises();
    expect(vi.mocked(send).mock.calls[0][2]).toEqual({ moments: { on: true, brush: { on: false } } });
  });

  it("shows nothing but its switch while it is off", () => {
    const wrapper = mount(MomentsPanel, { props: { modelValue: undefined } });
    expect(wrapper.findAll("[data-moment]")).toHaveLength(0);
  });

  it("has eight functions, each with its own switch", async () => {
    const wrapper = mount(MomentsPanel, { props: { modelValue: { on: true } } });
    expect(wrapper.findAll("[data-moment]").map((b) => b.attributes("data-moment"))).toEqual(["morning", "leave", "hints", "weight", "air", "music", "brush", "quiet"]);
    await wrapper.find('[data-moment="leave"]').trigger("click");
    expect(last(wrapper)).toEqual({ on: true, leave: { on: false } });
  });

  it("adds a person and turns the radio on for one alone", async () => {
    const wrapper = mount(MomentsPanel, { props: { modelValue: { on: true, people: [{ name: "Anna", radio: false }] } } });
    await wrapper.find("[data-new-person]").setValue("Ben");
    await wrapper.find("[data-add-person]").trigger("click");
    expect(last(wrapper).people).toEqual([{ name: "Anna", radio: false }, { name: "Ben", radio: false }]);
    await wrapper.find('[data-radio="Anna"] button').trigger("click");
    expect(last(wrapper).people).toEqual([{ name: "Anna", radio: true }]);
  });

  it("starts with the watch alone and offers motion and light", async () => {
    const wrapper = mount(MomentsPanel, { props: { modelValue: { on: true } } });
    expect(wrapper.findAll("[data-by]").map((b) => b.attributes("aria-pressed"))).toEqual(["true", "false", "false"]);
    await wrapper.find('[data-by="motion"]').trigger("click");
    expect(last(wrapper).by).toEqual(["watch", "motion"]);
  });

  it("takes a weight and a goal for each person", async () => {
    const { useInventoryStore } = await import("../src/stores/inventory");
    useInventoryStore().inventory.entities = [{ id: "sensor.waage_gewicht", name: "Gewicht" }, { id: "sensor.licht", name: "Licht" }] as any;
    const wrapper = mount(MomentsPanel, { props: { modelValue: { on: true, people: [{ name: "Anna" }] } } });
    expect(wrapper.findAll("[data-weight]").map((r) => r.attributes("data-weight"))).toEqual(["Anna.weight", "Anna.goal"]);
    (wrapper.findComponent('[data-weight="Anna.weight"] > :last-child') as any).vm.$emit("update:modelValue", "sensor.waage_gewicht");
    expect(last(wrapper).people).toEqual([{ name: "Anna", weight: "sensor.waage_gewicht" }]);
  });

  it("keeps a number only within its range", async () => {
    const wrapper = mount(MomentsPanel, { props: { modelValue: { on: true } } });
    await wrapper.find("#mo-air-rise").setValue("99");
    expect(wrapper.emitted("update:modelValue")).toBeUndefined();
    await wrapper.find("#mo-air-rise").setValue("10");
    expect(last(wrapper)).toEqual({ on: true, air: { rise: 10 } });
  });

  it("names every setting of the morning overview in both languages", () => {
    for (const words of [de, en] as any[]) {
      for (const name of ["from", "to", "minutes", "early", "greet"]) expect(words.editor.kachel_functions.moments.morning[name]).toBeTruthy();
    }
  });

  it("has no dim settings for the night with the whole screen", () => {
    const off = (show: string) => {
      const wrapper = mount(MomentsPanel, { props: { modelValue: { on: true, quiet: { show } } } });
      return ["dark_after", "tiles", "level"].map((name) => wrapper.find(`#mo-quiet-${name}`).attributes("disabled") !== undefined);
    };
    expect(off("clock")).toEqual([false, false, false]);
    expect(off("tiles")).toEqual([false, true, true]);
  });

  it("says what is still missing", () => {
    const wrapper = mount(MomentsPanel, { props: { modelValue: { on: true, people: [] } } });
    const warned = wrapper.findAll("[data-group-status].warn").length;
    expect(warned).toBeGreaterThanOrEqual(4);
  });
});
