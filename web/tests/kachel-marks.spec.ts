// Kachel Manager: the Kachel marks in the icon choice (src/kachel/marks.ts, IconChoices.vue, F3): only for a device that
// draws them (hello word kachel_icons), picked as text with the prefix, drawn from their path.
import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import IconChoices from "../src/components/IconChoices.vue";
import { isMark, MARKS } from "../src/kachel/marks";
import { validatePageShape } from "../src/model/page-validation";
import { openScreen } from "./helpers/fixtures";
import type { Screen } from "../src/types";

const SCREEN = { id: "text.fire_kachel_inbox", name: "Fire", online: true, layout: { title: "", tiles: [] } } as unknown as Screen;

describe("the Kachel marks", () => {
  it("are offered to a device that draws them, and picked as kachel:<name>", async () => {
    openScreen({ ...SCREEN, kachel_icons: true } as Screen);
    const wrapper = mount(IconChoices, { props: { selected: "auto", automatic: "F0335", autoLabel: "Auto" } });
    expect(wrapper.findAll("[data-mark]").map((b) => b.attributes("data-mark"))).toEqual(["kachel:mark", "kachel:duo", "kachel:tablet"]);
    expect(wrapper.find("[data-mark='kachel:duo'] path[opacity]").exists()).toBe(true);
    await wrapper.find("[data-mark='kachel:mark']").trigger("click");
    expect(wrapper.emitted("pick")?.[0]).toEqual(["kachel:mark"]);
  });

  it("are not offered to a device that does not say it draws them", () => {
    openScreen(SCREEN);
    const wrapper = mount(IconChoices, { props: { selected: "auto", automatic: "F0335", autoLabel: "Auto" } });
    expect(wrapper.find("[data-group=kachel]").exists()).toBe(false);
  });

  it("pass the page check, other prefixed names do not", () => {
    expect(Object.keys(MARKS).every(isMark)).toBe(true);
    expect(isMark("kachel:other") || isMark("mdi:home")).toBe(false);
    const page = (icon: string) => ({ title: "", homePageId: "p", pages: [{ id: "p", navigation: { excludeFromPagination: false },
      topbar: { leading: [], title: { source: "screen" }, trailing: [] }, tiles: [],
      sections: [{ id: "s", title: "S", placement: { row: 1, column: 1, columns: 1, rows: 1 }, icon }] }] });
    expect(() => validatePageShape(page("lightbulb") as any)).not.toThrow();
    expect(() => validatePageShape(page("kachel:mark") as any)).not.toThrow();
    expect(() => validatePageShape(page("kachel:other") as any)).toThrow();
  });
});
