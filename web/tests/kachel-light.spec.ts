// Kachel Manager: Kachel light (board `light`, kacheld as an Android app on a Galaxy Tab A11; fire-app 2026-11-30). Its
// health says it has no battery or Wi-Fi rejoin readings, its log has no start log of a firmware, and the other boards
// stay as they were.
import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import HealthCard from "../src/kachel/HealthCard.vue";
import LogPanel from "../src/kachel/LogPanel.vue";
import { getJson } from "../src/api";
import type { Health } from "../src/kachel/health";
import { openScreen } from "./helpers/fixtures";
import type { Screen } from "../src/types";

vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn() }));

const screen = (app: boolean) => ({ id: app ? "text.light_kachel_inbox" : "text.fire_kachel_inbox", name: app ? "Kachel light" : "Fire",
  online: true, layout: { title: "", tiles: [] },
  kachel: { version: "0.1.0-b1", board: app ? "light" : "fire8", device: app ? "Kachel light" : "Fire", ...(app ? { app: true } : {}) } }) as unknown as Screen;
const HEALTH: Health = { online: true, last_boot: 1, uptime: 3600, history: true, days: 7, outages: 0, offline: 0, last_outage: null,
  restarts: 0, battery: null, wifi: null, version: "0.1.0-b1", channel: null, test: true, quiet_hours: 1, ready_hours: 24, ready: false };

describe("Kachel light", () => {
  it("says why its health has no battery and no Wi-Fi rejoins", async () => {
    vi.mocked(getJson).mockResolvedValue({ ...HEALTH, app: true });
    openScreen(screen(true));
    const wrapper = mount(HealthCard);
    await flushPromises();
    expect(wrapper.find("[data-health=app]").text()).toContain("runs as an app");
    expect(wrapper.find("[data-health=battery]").exists()).toBe(false);
  });

  it("names only what is missing once the battery comes", async () => {
    vi.mocked(getJson).mockResolvedValue({ ...HEALTH, app: true, battery: 62 });
    openScreen(screen(true));
    const wrapper = mount(HealthCard);
    await flushPromises();
    expect(wrapper.find("[data-health=battery]").text()).toContain("62 %");
    expect(wrapper.find("[data-health=app]").text()).toContain("no Wi-Fi rejoins");
    expect(wrapper.find("[data-health=app]").text()).not.toContain("battery");
  });

  it("shows only kacheld's log; the Fire keeps both", async () => {
    openScreen(screen(true));
    const light = mount(LogPanel);
    await flushPromises();
    expect(light.findAll("[data-source]").map((b) => b.attributes("data-source"))).toEqual(["kacheld"]);
    openScreen(screen(false));
    const fire = mount(LogPanel);
    await flushPromises();
    expect(fire.findAll("[data-source]").map((b) => b.attributes("data-source"))).toEqual(["kacheld", "boot"]);
  });
});
