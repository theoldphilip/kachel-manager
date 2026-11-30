// Kachel Manager: the one PIN of the settings lock and of "Switch to Android", and Kachel light's Android mode
// (src/kachel/DevicePanel.vue, screen_manager/app/kachel_device.py): the PIN typed twice, sent once, never kept in the
// page; Android mode only ended from here; the return time with "never".
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import DevicePanel from "../src/kachel/DevicePanel.vue";
import UiSelect from "../src/components/ui/UiSelect.vue";
import { send } from "../src/api";
import { openScreen } from "./helpers/fixtures";
import { lastStream } from "./helpers/fake-event-source";
import { answerDialogs } from "./helpers/dialogs";
import type { Screen } from "../src/types";

vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn(async () => ({ ok: true })) }));

const SCREEN = { id: "text.light_kachel_inbox", name: "Kachel light", online: true, layout: { title: "", tiles: [] } } as unknown as Screen;
const pinRow = (value: boolean | null, locks = false) => ({ key: "pin", entity: null, kind: "pin", label: { en: "PIN" }, available: true, writable: true, value, locks });
const sections = (pin = pinRow(false)) => [
  { section: "screen", rows: [
    { key: "settings_lock", entity: "switch.l_settings_lock", kind: "switch", label: { en: "Settings lock" }, available: true, writable: true, value: false },
    pin,
  ] },
  { section: "android", rows: [
    { key: "android_mode", entity: "switch.l_android_mode", kind: "switch", label: { en: "Android mode" }, available: true, writable: true, value: true, only_off: true },
    { key: "android_minutes", entity: "number.l_android_return", kind: "number", label: { en: "Back to Kachel after" }, available: true, writable: true, value: 5, min: 0, max: 240, step: 1 },
    { key: "kiosk", entity: "sensor.l_kiosk", kind: "reading", label: { en: "Kiosk" }, available: true, writable: false, value: "android", unit: "" },
  ] },
];

async function panel(data = sections()) {
  openScreen(SCREEN);
  const wrapper = mount(DevicePanel);
  await flushPromises();
  lastStream()!.send(data);
  await flushPromises();
  return wrapper;
}
async function open(wrapper: Awaited<ReturnType<typeof panel>>, section: string) {
  if (wrapper.find(".kachel-back").exists()) await wrapper.find(".kachel-back").trigger("click");
  await wrapper.find(`[data-menu=${section}]`).trigger("click");
}

afterEach(() => { vi.mocked(send).mockClear(); });

describe("the one PIN", () => {
  it("is typed twice and sent once, then gone from the page", async () => {
    vi.mocked(send).mockResolvedValueOnce({ ok: true, pin_set: true });
    const wrapper = await panel();
    await open(wrapper, "screen");
    expect(wrapper.find("[data-pin=state]").text()).toBe("not set");
    await wrapper.find("[data-pin=open]").trigger("click");
    expect(wrapper.find("[data-pin=locks]").exists()).toBe(false);
    await wrapper.find("[data-pin=new]").setValue("4711");
    await wrapper.find("[data-pin=again]").setValue("4712");
    expect(wrapper.find("[data-pin=mismatch]").exists()).toBe(true);
    expect((wrapper.find("[data-pin=apply]").element as HTMLButtonElement).disabled).toBe(true);
    await wrapper.find("[data-pin=again]").setValue("4711");
    await wrapper.find("[data-pin=form]").trigger("submit");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("screens/text.light_kachel_inbox/kachel/device/pin", "POST", { pin: "4711" });
    expect(wrapper.find("[data-pin=form]").exists()).toBe(false);
    expect(wrapper.find("[data-pin=state]").text()).toBe("set");
    expect(wrapper.html()).not.toContain("4711");
  });

  it("says where a PIN also locks the settings, and is removed only after the question", async () => {
    const wrapper = await panel(sections(pinRow(true, true)));
    await open(wrapper, "screen");
    await wrapper.find("[data-pin=open]").trigger("click");
    expect(wrapper.find("[data-pin=locks]").exists()).toBe(true);
    let reply = false;
    const asked = answerDialogs(() => reply);
    await wrapper.find("[data-pin=clear]").trigger("click");
    await flushPromises();
    expect(asked.length).toBe(1);
    expect(send).not.toHaveBeenCalled();
    reply = true;
    await wrapper.find("[data-pin=clear]").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("screens/text.light_kachel_inbox/kachel/device/pin", "POST", { pin: "" });
  });

  it("is not sent when it is not 4 to 8 digits", async () => {
    const wrapper = await panel();
    await open(wrapper, "screen");
    await wrapper.find("[data-pin=open]").trigger("click");
    await wrapper.find("[data-pin=new]").setValue("12");
    await wrapper.find("[data-pin=again]").setValue("12");
    await wrapper.find("[data-pin=form]").trigger("submit");
    await flushPromises();
    expect(send).not.toHaveBeenCalled();
  });
});

describe("Android mode", () => {
  it("is only ended from here, with its return time and the kiosk in words", async () => {
    const wrapper = await panel();
    expect(wrapper.find("[data-menu=android]").text()).toContain("Android");
    await open(wrapper, "android");
    expect(wrapper.find("[data-setting=android_mode] .switch").exists()).toBe(false);
    await wrapper.find("[data-android=back]").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("screens/text.light_kachel_inbox/kachel/device", "POST", { entity: "switch.l_android_mode", value: false });
    const choice = wrapper.findComponent(UiSelect);
    const props = choice.props() as { options: [string, string][]; modelValue: string };
    expect(props.options[0]).toEqual(["0", "never"]);
    expect(props.modelValue).toBe("5");
    choice.vm.$emit("update:modelValue", "0");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("screens/text.light_kachel_inbox/kachel/device", "POST", { entity: "number.l_android_return", value: 0 });
    expect(wrapper.find("[data-setting=kiosk]").text()).toContain("Android");
  });

  it("offers no way to switch it on", async () => {
    const off = sections();
    off[1].rows[0] = { ...off[1].rows[0], value: false };
    const wrapper = await panel(off);
    await open(wrapper, "android");
    expect(wrapper.find("[data-android=back]").exists()).toBe(false);
    expect(wrapper.find("[data-setting=android_mode]").text()).toContain("No");
  });
});
