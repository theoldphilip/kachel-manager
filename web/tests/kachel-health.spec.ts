// Kachel Manager: a device's health and endurance test (src/kachel/HealthCard.vue, screen_manager/app/kachel_health.py, F1/F2).
import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import HealthCard from "../src/kachel/HealthCard.vue";
import { getJson } from "../src/api";
import { span, type Health } from "../src/kachel/health";
import { openScreen } from "./helpers/fixtures";
import type { Screen } from "../src/types";

vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn() }));

const SCREEN = { id: "text.fire_kachel_inbox", name: "Fire", online: true, layout: { title: "", tiles: [] },
  kachel: { version: "1.0.2-b1", board: "fire8", device: "Fire" } } as unknown as Screen;
const HEALTH: Health = { online: true, last_boot: 1, uptime: 30 * 3600 + 120, history: true, days: 7, outages: 2, offline: 600,
  last_outage: 1, restarts: 1, battery: 52, wifi: -63, version: "1.0.2-b1", channel: "stable", test: true, quiet_hours: 28.4,
  ready_hours: 24, ready: true };

async function card(health: Partial<Health>) {
  vi.mocked(getJson).mockResolvedValue({ ...HEALTH, ...health });
  openScreen(SCREEN);
  const wrapper = mount(HealthCard);
  await flushPromises();
  expect(getJson).toHaveBeenLastCalledWith("screens/text.fire_kachel_inbox/kachel/health");
  return wrapper;
}

describe("a device's health", () => {
  it("says a time short", () => {
    expect(span(30 * 3600 + 120)).toBe("1 d 6 h");
    expect(span(5 * 3600 + 12 * 60)).toBe("5 h 12 min");
    expect(span(null)).toBe("–");
  });

  it("shows uptime, outages, battery, Wi-Fi and version, and a test version ready for stable", async () => {
    const wrapper = await card({});
    expect(wrapper.find("[data-health=uptime]").text()).toContain("1 d 6 h");
    expect(wrapper.find("[data-health=outages]").text()).toContain("2 in 7 days, 10 min in all");
    expect(wrapper.find("[data-health=battery]").text()).toContain("52 %");
    expect(wrapper.find("[data-health=version]").text()).toContain("1.0.2-b1 · stable");
    expect(wrapper.find("[data-health=endurance]").text()).toContain("ready for stable");
  });

  it("counts toward 24 h, and says nothing of a test on a released version", async () => {
    let wrapper = await card({ ready: false, quiet_hours: 5 });
    expect(wrapper.find("[data-health=endurance]").text()).toContain("5 h 0 min without an outage");
    wrapper = await card({ test: false, ready: false, version: "1.0.2" });
    expect(wrapper.find("[data-health=endurance]").exists()).toBe(false);
  });

  it("asks nothing for a screen that is no Kachel device", async () => {
    vi.mocked(getJson).mockClear();
    openScreen({ ...SCREEN, kachel: null } as unknown as Screen);
    const wrapper = mount(HealthCard);
    await flushPromises();
    expect(getJson).not.toHaveBeenCalled();
    expect(wrapper.find("#settings-kachel-health").exists()).toBe(false);
  });

  it("says when Home Assistant keeps no history", async () => {
    const wrapper = await card({ history: false, outages: null, offline: null });
    expect(wrapper.find("[data-health=outages]").text()).toContain("no history");
  });
});
