// Kachel Manager: the device watcher's card (src/kachel/WatchCard.vue) and who rang (src/kachel/RingList.vue). Every
// name here is made up.
import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { getJson, send } from "../src/api";
import RingList from "../src/kachel/RingList.vue";
import WatchCard from "../src/kachel/WatchCard.vue";

vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn() }));
const settings = { on: true, phone: "mobile_app_a", offline: true, minutes: 30, battery: true, level: 20, update: true, quiet: true, without: [] as string[] };
const state = (change = {}) => ({ settings: { ...settings, ...change }, phones: [["mobile_app_a", "a"]], devices: [["t1", "Hall"], ["t2", "Bath"]] });

beforeEach(() => {
  setActivePinia(createPinia());
  vi.mocked(getJson).mockReset();
  vi.mocked(send).mockReset().mockImplementation(async (path: string, _m: string, body?: any) => (path.endsWith("test") ? { sent: true } : state(body)) as any);
});

describe("the device watcher", () => {
  async function card(found: any) {
    vi.mocked(getJson).mockResolvedValue(found);
    const wrapper = mount(WatchCard);
    await flushPromises();
    return wrapper;
  }
  it("keeps each switch, number and device at once", async () => {
    const wrapper = await card(state());
    await wrapper.find("[data-watch=battery]").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenLastCalledWith("kachel/watch", "PUT", { ...settings, battery: false });
    expect(wrapper.find("#kachel-watch-level").exists()).toBe(false);
    await wrapper.find("#kachel-watch-minutes").setValue("45");
    await flushPromises();
    expect(send).toHaveBeenLastCalledWith("kachel/watch", "PUT", { ...settings, battery: false, minutes: 45 });
    vi.mocked(send).mockClear();
    await wrapper.find("#kachel-watch-minutes").setValue("2");
    expect(send).not.toHaveBeenCalled();
    await wrapper.find("[data-device=t2]").trigger("click");
    await flushPromises();
    expect(vi.mocked(send).mock.calls[0][2]).toMatchObject({ without: ["t2"] });
    expect(wrapper.find("[data-device=t2]").attributes("aria-checked")).toBe("false");
    await wrapper.find("#kachel-watch-test").trigger("click");
    expect(send).toHaveBeenLastCalledWith("kachel/watch/test", "POST");
  });
  it("cannot be turned on without a phone", async () => {
    const wrapper = await card(state({ on: false, phone: "" }));
    expect(wrapper.find("[data-watch=on]").attributes("disabled")).toBeDefined();
    expect(wrapper.find("[data-watch=offline]").exists()).toBe(false);
    expect((await card({ ...state({ on: false, phone: "" }), phones: [] })).find("#kachel-watch-none").exists()).toBe(true);
  });
});

describe("who rang", () => {
  const now = Math.floor(Date.now() / 1000);
  const rings = [{ at: now, people: [{ name: "Anna", sure: true }, { name: "Ben", sure: false }, {}, {}] }, ...Array.from({ length: 14 }, (_, i) => ({ at: now - 86400 * 3 - i * 60, people: [] }))];
  async function list(found: any) {
    vi.mocked(getJson).mockResolvedValue(found);
    const wrapper = mount(RingList);
    await flushPromises();
    return wrapper;
  }
  it("says who, day by day, the newest first", async () => {
    const wrapper = await list({ can: true, on: true, rings });
    expect(wrapper.findAll("h3")[0].text()).toBe("Today");
    expect(wrapper.findAll("li span")[0].text()).toBe("Anna, maybe Ben, 2 × Unknown");
    expect(wrapper.findAll("li span")[1].text()).toBe("No face recognised");
    expect(wrapper.findAll("li")).toHaveLength(12);
    await wrapper.find("#ring-list-more").trigger("click");
    expect(wrapper.findAll("li")).toHaveLength(15);
  });
  it("is not there with a service from before, and its switch has the service keep or forget it", async () => {
    expect((await list({ can: false, on: false, rings: [] })).find("#ring-list").exists()).toBe(false);
    const wrapper = await list({ can: true, on: false, rings: [] });
    vi.mocked(send).mockResolvedValue({ can: true, on: true, rings: [] } as any);
    await wrapper.find("#ring-list-on").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenLastCalledWith("kachel/faces/rings", "PUT", { on: true });
    expect(wrapper.find(".rl-none").exists()).toBe(true);
  });
});
