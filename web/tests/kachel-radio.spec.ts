// Kachel Manager 1.0.14: the radio page (kachel_radio.py). The topic comes with the device; stations are found, ordered,
// named and removed, and what is set is what the add-on takes. Stations and players are made up.
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import FunctionsPanel from "../src/kachel/FunctionsPanel.vue";
import RadioPanel from "../src/kachel/RadioPanel.vue";
import { getJson } from "../src/api";
import { openScreen } from "./helpers/fixtures";
import type { Screen } from "../src/types";
import de from "../../screen_manager/translations/de.json";
import en from "../../screen_manager/translations/en.json";

vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn() }));
beforeEach(() => setActivePinia(createPinia()));
afterEach(() => { vi.mocked(getJson).mockReset(); });

const last = (wrapper: any) => { const all = wrapper.emitted("update:modelValue"); return all[all.length - 1][0]; };
const ONE = { uri: "probe://1", name: "Radio Beispiel" }, TWO = { uri: "probe://2", name: "Welle Muster", sub: "Pop" };
const PLAYER = "media_player.beispiel";

describe("Radio page", () => {
  it("is a topic only of a device that has it", async () => {
    vi.mocked(getJson).mockImplementation(async (path: string) => path.endsWith("/functions")
      ? { functions: { radio: { on: true, player: PLAYER, stations: [ONE, TWO] } }, supported: true, delivered: true } : path.includes("radio/players") ? { players: [] } : { kinds: [], all: [] });
    const screen = { id: "text.bad", name: "Bad", online: true, layout: { title: "", tiles: [] }, kachel: { version: "0.1.0", board: "checkers" } } as unknown as Screen;
    openScreen(screen);
    let wrapper = mount(FunctionsPanel);
    await flushPromises();
    expect(wrapper.find('[data-topic="radio"]').exists()).toBe(false);
    openScreen({ ...screen, kachel_radio: true } as unknown as Screen);
    wrapper = mount(FunctionsPanel);
    await flushPromises();
    expect(wrapper.find('[data-topic="radio"]').text()).toContain("2 ");
    expect(vi.mocked(getJson).mock.calls.some(([path]) => path.includes("radio/"))).toBe(false); // asked for when it opens
    await wrapper.find('[data-topic="radio"]').trigger("click");
    await flushPromises();
    expect(vi.mocked(getJson).mock.calls.some(([path]) => path === "kachel/radio/players")).toBe(true);
    expect(wrapper.findAll("[data-station]").length).toBe(2);
  });

  it("finds stations and adds each once", async () => {
    vi.mocked(getJson).mockImplementation(async (path: string) => path.includes("players") ? { players: [[PLAYER, "Beispiel"]] } : { stations: [ONE, TWO] });
    const wrapper = mount(RadioPanel, { props: { modelValue: { on: true, player: PLAYER, stations: [TWO] } } });
    await flushPromises();
    await wrapper.find("[data-radio-query]").setValue("Bei & spiel");
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    expect(vi.mocked(getJson).mock.calls.at(-1)![0]).toBe(`kachel/radio/stations?player=${PLAYER}&q=Bei%20%26%20spiel`);
    expect(wrapper.find('[data-found="probe://2"]').attributes("disabled")).toBeDefined();
    await wrapper.find('[data-found="probe://1"]').trigger("click");
    expect(last(wrapper).stations).toEqual([TWO, ONE]);
  });

  it("orders, names, removes and chooses the look and the extras", async () => {
    vi.mocked(getJson).mockResolvedValue({ players: [[PLAYER, "Beispiel"]] });
    const wrapper = mount(RadioPanel, { props: { modelValue: { on: true, player: PLAYER, stations: [ONE, TWO] } } });
    const row = () => wrapper.find('[data-station="0"]');
    await row().findAll("button")[1].trigger("click");
    expect(last(wrapper).stations).toEqual([TWO, ONE]);
    await row().findAll("input")[0].setValue("Kurz");
    expect(last(wrapper).stations[0]).toEqual({ uri: "probe://1", name: "Kurz" });
    const calls = wrapper.emitted("update:modelValue")!.length;
    await row().findAll("input")[0].setValue("  ");
    expect(wrapper.emitted("update:modelValue")!.length).toBe(calls); // a station keeps a name
    await row().findAll("button").at(-1)!.trigger("click");
    expect(last(wrapper).stations).toEqual([TWO]);
    await wrapper.find('[data-look="dial"]').trigger("click");
    expect(last(wrapper).look).toBe("dial");
    await wrapper.find('[data-radio-extra="sleep"]').trigger("click");
    expect(last(wrapper).sleep).toBe(false);
    await wrapper.find("[data-radio-on]").trigger("click");
    expect(last(wrapper).on).toBe(false);
  });

  it("needs a player first, says when Music Assistant is away, and holds twelve", async () => {
    vi.mocked(getJson).mockImplementation(async (path: string) => path.includes("players") ? { players: [] } : { stations: [], failed: true });
    let wrapper = mount(RadioPanel, { props: { modelValue: { on: true } } });
    await flushPromises();
    expect(wrapper.find("[data-radio-no-players]").exists()).toBe(true);
    expect(wrapper.find("[data-radio-search]").attributes("disabled")).toBeDefined();
    wrapper = mount(RadioPanel, { props: { modelValue: { on: true, player: PLAYER } } });
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    expect(wrapper.find("[data-radio-failed]").exists()).toBe(true);
    wrapper = mount(RadioPanel, { props: { modelValue: { on: true, player: PLAYER, stations: Array.from({ length: 12 }, (_, i) => ({ uri: `u${i}`, name: `S${i}` })) } } });
    expect(wrapper.find("form").exists()).toBe(false);
  });

  it("has the same words in both languages", () => {
    const keys = (value: any, at = ""): string[] => Object.entries(value).flatMap(([k, v]) => typeof v === "object" ? keys(v, `${at}${k}.`) : [`${at}${k}`]);
    const [a, b] = [de, en].map((l: any) => l.editor.kachel_functions);
    expect(keys(a.radio).sort()).toEqual(keys(b.radio).sort());
    expect(a.topics.radio && b.topics.radio).toBeTruthy();
  });
});
