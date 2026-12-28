// Kachel Manager: "Wer war das?" (src/kachel/FacesView.vue, FacesLink.vue): the faces nobody has named, with the names one
// tap away, and the ways there. Every name here is made up.
import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import FacesLink from "../src/kachel/FacesLink.vue";
import FacesView from "../src/kachel/FacesView.vue";
import { loadFaces, openFaces } from "../src/kachel/faces";
import { getJson, send } from "../src/api";
import { router } from "../src/router";
import { useUiStore } from "../src/stores/ui";

vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn() }));

const NOW = 1_767_000_000;
const all = () => ({ on: true, names: ["Anna", "Ben"], faces: [{ id: "b", at: NOW, guess: "Anna" }, { id: "a", at: NOW - 2 }, { id: "c", at: NOW - 9000 }] });

beforeEach(() => {
  setActivePinia(createPinia());
  openFaces.value = null;
  vi.mocked(getJson).mockReset().mockResolvedValue(all());
  vi.mocked(send).mockReset();
});
async function page() {
  const wrapper = mount(FacesView);
  await flushPromises();
  return wrapper;
}

describe("the faces nobody has named", () => {
  it("shows them ring by ring with the guess first", async () => {
    const wrapper = await page();
    expect(wrapper.findAll(".faces-ring").map((r) => r.findAll("[data-face]").map((f) => f.attributes("data-face")))).toEqual([["b", "a"], ["c"]]);
    expect(wrapper.find("[data-face=b] img").attributes("src")).toBe("api/kachel/faces/open/b.jpg");
    expect(wrapper.findAll("[data-face=b] [data-name]").map((b) => b.text())).toEqual(["Maybe Anna", "Ben"]);
    expect(wrapper.findAll("[data-face=a] [data-name]").map((b) => b.text())).toEqual(["Anna", "Ben"]);
  });

  it("names a face with a tap or a new name, which the next face offers too", async () => {
    const wrapper = await page();
    const toast = vi.spyOn(useUiStore(), "toast");
    vi.mocked(send).mockResolvedValueOnce({ name: "Anna" });
    await wrapper.find("[data-face=b] [data-name=guess]").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenLastCalledWith("kachel/faces/open/b", "POST", { name: "Anna" });
    expect(toast).toHaveBeenLastCalledWith("Anna remembered");
    expect(wrapper.find("[data-face=b]").exists()).toBe(false);
    vi.mocked(send).mockResolvedValueOnce({ name: "Carla" });
    await wrapper.find("[data-face=a] input").setValue("  Carla ");
    await wrapper.find("[data-face=a] form").trigger("submit");
    await flushPromises();
    expect(send).toHaveBeenLastCalledWith("kachel/faces/open/a", "POST", { name: "Carla" });
    expect(wrapper.findAll("[data-face=c] [data-name]").map((b) => b.text())).toEqual(["Anna", "Ben", "Carla"]);
  });

  it("deletes one only at the second tap", async () => {
    const wrapper = await page();
    await wrapper.find("[data-face=c] .face-drop").trigger("click");
    expect(send).not.toHaveBeenCalled();
    expect(wrapper.find("[data-face=c] .face-drop").text()).toBe("Really delete?");
    await wrapper.find("[data-face=c] .face-drop").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("kachel/faces/open/c", "DELETE");
    expect(wrapper.find("[data-face=c]").exists()).toBe(false);
  });

  it("says what went wrong and looks again", async () => {
    const wrapper = await page();
    const toast = vi.spyOn(useUiStore(), "toast");
    vi.mocked(send).mockRejectedValueOnce(new Error("named already"));
    vi.mocked(getJson).mockResolvedValue({ on: true, names: [], faces: [] });
    await wrapper.find("[data-face=a] [data-name=Ben]").trigger("click");
    await flushPromises();
    expect(toast).toHaveBeenCalledWith("named already");
    expect(wrapper.find(".faces-empty").text()).toContain("All assigned");
  });

  it("tells off, away and a refused key apart", async () => {
    for (const [view, said] of [[{ on: false }, "not set up"], [{ on: true, why: "away" }, "does not answer"], [{ on: true, why: "key" }, "refuses the key"]] as const) {
      vi.mocked(getJson).mockResolvedValue({ faces: [], names: [], ...view });
      const wrapper = await page();
      expect(wrapper.find(".faces-empty").text()).toContain(said);
      wrapper.unmount();
    }
  });
});

describe("the ways there", () => {
  it("are a row with a number and a notice, and nothing without the service or without a face", async () => {
    await loadFaces();
    const row = mount(FacesLink), notice = mount(FacesLink, { props: { notice: true } });
    await flushPromises();
    expect(row.find(".faces-count").text()).toBe("3");
    expect(notice.text()).toContain("3 faces without a name");
    await notice.find("button").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/faces");
    openFaces.value = { on: true, faces: [], names: [] };
    await flushPromises();
    expect(row.find(".faces-count").exists()).toBe(false);
    expect(row.find("#open-faces").exists()).toBe(true);
    expect(notice.find("button").exists()).toBe(false);
    openFaces.value = { on: false, faces: [], names: [] };
    await flushPromises();
    expect(row.find("button").exists()).toBe(false);
  });
});
