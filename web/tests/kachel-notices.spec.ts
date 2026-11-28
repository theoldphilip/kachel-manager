// Kachel Manager: which notices a Kachel device gets (src/kachel/NoticesCard.vue, screen_manager/app/kachel_notices.py, F4).
import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import NoticesCard from "../src/kachel/NoticesCard.vue";
import { getJson, send } from "../src/api";
import { openScreen } from "./helpers/fixtures";
import type { Screen } from "../src/types";

vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn() }));

const SCREEN = { id: "kachel:band", name: "Laufband", online: true, layout: { title: "", tiles: [] }, kachel_kind: "special" } as unknown as Screen;
const ALL = ["doorbell", "mailbox", "parcel", "other"];

describe("notices of a device", () => {
  it("shows the kinds, none on at first, and switches one on", async () => {
    vi.mocked(getJson).mockResolvedValue({ kinds: [], all: ALL });
    vi.mocked(send).mockResolvedValue({ kinds: ["doorbell"], all: ALL });
    openScreen(SCREEN);
    const wrapper = mount(NoticesCard);
    await flushPromises();
    expect(getJson).toHaveBeenCalledWith("screens/kachel%3Aband/kachel/notices");
    expect(wrapper.findAll("[data-notice]").map((row) => row.attributes("data-notice"))).toEqual(ALL);
    expect(wrapper.find("[data-notice=doorbell] button").attributes("aria-checked")).toBe("false");
    await wrapper.find("[data-notice=doorbell] button").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("screens/kachel%3Aband/kachel/notices", "PUT", { kinds: ["doorbell"] });
    expect(wrapper.find("[data-notice=doorbell] button").attributes("aria-checked")).toBe("true");
    expect(wrapper.find("[data-notice=doorbell]").text()).toContain("Doorbell");
  });

  it("is not there for a screen that is no Kachel device", async () => {
    vi.mocked(getJson).mockClear();
    openScreen({ ...SCREEN, kachel_kind: undefined } as unknown as Screen);
    const wrapper = mount(NoticesCard);
    await flushPromises();
    expect(getJson).not.toHaveBeenCalled();
    expect(wrapper.find("#settings-kachel-notices").exists()).toBe(false);
  });
});
