// Kachel Manager: the backup card (src/kachel/BackupCard.vue). Every name here is made up.
import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getJson, send } from "../src/api";
import BackupCard from "../src/kachel/BackupCard.vue";
import { arrangeTiles, emptyLayout, validatePages } from "../src/model/pages";

vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn(), setCsrf: vi.fn() }));
vi.mock("../src/composables/useConfirm", async (real) => ({ ...(await real<object>()), useConfirm: () => ({ confirm: async () => true }) }));

const backup = { id: "b1", made: 1767000000, kind: "hand", devices: [{ name: "Hall", parts: ["pages", "settings"] }] };
const state = { nightly: true, backups: [backup], targets: [["t1", "Hall"], ["t2", "Kitchen"]], job: null };
const layout = arrangeTiles(emptyLayout("Hall"), { columns: 3, rows: 3 }, [0, 2, 6, 7, 8].map((slot) => ({ tile: { entity: `light.l${slot}`, name: "", slot }, slot })));
let plan: any;

beforeEach(() => {
  vi.useFakeTimers();
  setActivePinia(createPinia());
  vi.mocked(getJson).mockReset().mockImplementation(async (path: string) => (path.includes("/plan") ? plan
    : path.endsWith("/job") ? { running: false, name: "Kitchen", result: { pages: { ok: true, left: ["light.9"] }, settings: { ok: false, error: "away" } } } : state) as any);
  vi.mocked(send).mockReset().mockImplementation(async (path: string) => (path.endsWith("restore") ? { running: true, part: "before" } : state) as any);
});
afterEach(() => vi.useRealTimers());

describe("the backup card", () => {
  async function chosen() {
    const wrapper = mount(BackupCard);
    await flushPromises();
    await wrapper.find("[data-backup=open]").trigger("click");
    wrapper.findAllComponents({ name: "UiSelect" }).at(-1)!.vm.$emit("update:modelValue", "t2");
    await flushPromises();
    return wrapper;
  }
  it("lays the pages out anew for another grid and says what became of each part", async () => {
    plan = { same: false, parts: ["pages", "settings"], why: {}, pages: { way: "adapt", grid: { columns: 2, rows: 2 }, most: { pages: 8, barItems: 6 }, layout, sourceGrid: { columns: 3, rows: 3 } } };
    const wrapper = await chosen();
    await wrapper.find("#kachel-backup-go").trigger("click");
    await flushPromises();
    const [path, method, body] = vi.mocked(send).mock.calls.at(-1)! as [string, string, any];
    expect([path, method, body.target, body.parts, body.grid]).toEqual(["kachel/backups/b1/restore", "POST", "t2", ["pages", "settings"], { columns: 2, rows: 2 }]);
    expect(() => validatePages(body.layout, { columns: 2, rows: 2 })).not.toThrow();
    expect(body.layout.pages.flatMap((p: any) => p.tiles).length).toBe(5);
    await vi.advanceTimersByTimeAsync(800);
    await flushPromises();
    const text = wrapper.find("#kachel-backup-job").text();
    expect(text).toContain("light.9");
    expect(text).toContain("away");
    wrapper.unmount();
  });
  it("offers no part that cannot be put back, and sends no layout when the grid fits", async () => {
    plan = { same: true, parts: ["pages", "settings"], why: { settings: "offline" }, pages: { way: "same", grid: { columns: 3, rows: 3 }, most: { pages: 8, barItems: 6 } } };
    const wrapper = await chosen();
    expect(wrapper.find("[data-part=settings]").attributes("disabled")).toBeDefined();
    await wrapper.find("#kachel-backup-go").trigger("click");
    await flushPromises();
    expect(vi.mocked(send).mock.calls.at(-1)![2]).toEqual({ device: 0, target: "t2", parts: ["pages"] });
    wrapper.unmount();
  });
  it("reads a file, and refuses one that is no JSON", async () => {
    const wrapper = mount(BackupCard);
    await flushPromises();
    const input = wrapper.find("#kachel-backup-file");
    const give = async (text: string) => {
      Object.defineProperty(input.element, "files", { value: [{ text: async () => text }], configurable: true });
      await input.trigger("change");
      await flushPromises();
    };
    await give("no");
    expect(send).not.toHaveBeenCalled();
    await give('{"kachel_backup":1}');
    expect(send).toHaveBeenCalledWith("kachel/backups/file", "POST", { kachel_backup: 1 });
    wrapper.unmount();
  });
});
