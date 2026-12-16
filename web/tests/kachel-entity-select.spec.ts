// Kachel Manager 0.3.32: every choice of an entity shows its entity id under its name and finds it by id (src/kachel/EntitySelect.vue).
import { flushPromises, mount } from "@vue/test-utils";
import { beforeAll, describe, expect, it, vi } from "vitest";
import EntitySelect from "../src/kachel/EntitySelect.vue";

const OPTIONS = [["", "Off"], ["sensor.evcc_grid_power", "Netz"], ["sensor.evcc_pv_power", "PV-Leistung"]] as const;

// jsdom has no scrollIntoView; Reka's list scrolls its highlighted item into view (unhandled on a slow runner, CI 16.12.).
beforeAll(() => { Element.prototype.scrollIntoView = () => {}; });

describe("a choice of an entity", () => {
  it("shows the chosen one's id under its name, and copies it", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    const wrapper = mount(EntitySelect, { props: { modelValue: "sensor.evcc_pv_power", options: OPTIONS, id: "pick" }, attachTo: document.body });
    expect(wrapper.find("#pick .kes-name").text()).toBe("PV-Leistung");
    expect(wrapper.find("#pick .kes-id").text()).toBe("sensor.evcc_pv_power");
    await wrapper.find("[data-copy-id]").trigger("click");
    expect(writeText).toHaveBeenCalledWith("sensor.evcc_pv_power");
    wrapper.unmount();
    vi.unstubAllGlobals();
  });

  it("lists every option with its id and finds one by its id", async () => {
    const wrapper = mount(EntitySelect, { props: { modelValue: "", options: OPTIONS, placeholder: "Add" }, attachTo: document.body });
    expect(wrapper.find(".kes-id").exists()).toBe(false);
    expect(wrapper.find("[data-copy-id]").exists()).toBe(false);
    await wrapper.find("button").trigger("click");
    await flushPromises();
    const ids = () => [...document.body.querySelectorAll("[data-option]")].map((item) => item.getAttribute("data-option"));
    expect(ids()).toEqual(["", "sensor.evcc_grid_power", "sensor.evcc_pv_power"]);
    expect(document.body.querySelector('[data-option="sensor.evcc_grid_power"] .kes-id')?.textContent).toBe("sensor.evcc_grid_power");
    const search = document.body.querySelector(".ui-picker-search input") as HTMLInputElement;
    search.value = "evcc_grid";
    search.dispatchEvent(new Event("input"));
    await flushPromises();
    expect(ids()).toEqual(["sensor.evcc_grid_power"]);
    (document.body.querySelector('[data-option="sensor.evcc_grid_power"]') as HTMLElement).click();
    await flushPromises();
    expect(wrapper.emitted("update:modelValue")?.[0]).toEqual(["sensor.evcc_grid_power"]);
    wrapper.unmount();
  });
});
