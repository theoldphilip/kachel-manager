// Kachel Manager: "Wer klingelt?" under Settings (src/kachel/FacesCard.vue): address and key go in, the key never comes
// back, and the card says whether the service answers.
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import FacesCard from "../src/kachel/FacesCard.vue";
import { getJson, send } from "../src/api";

vi.mock("../src/api", () => ({ api: vi.fn(), getJson: vi.fn(), send: vi.fn() }));

afterEach(() => { vi.mocked(getJson).mockReset(); vi.mocked(send).mockReset(); });

async function card(view: object) {
  vi.mocked(getJson).mockResolvedValue(view);
  const wrapper = mount(FacesCard);
  await flushPromises();
  return wrapper;
}

describe("the service that knows who rings", () => {
  it("is off until address and key are saved, and then says whether it answers", async () => {
    const wrapper = await card({ address: "", key_set: false });
    expect(wrapper.find("#kachel-faces-status").text()).toBe("Off");
    expect(wrapper.find("#kachel-faces-save").attributes("disabled")).toBeDefined();
    expect(wrapper.find("#kachel-faces-check").exists()).toBe(false);
    await wrapper.find("#kachel-faces-address").setValue("http://mac.example:8770");
    await wrapper.find("#kachel-faces-key").setValue("made-up-key");
    vi.mocked(send).mockResolvedValue({ address: "http://mac.example:8770", key_set: true, check: "ok" });
    await wrapper.find("#kachel-faces-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("kachel/faces", "PUT", { address: "http://mac.example:8770", key: "made-up-key" });
    expect((wrapper.find("#kachel-faces-key").element as HTMLInputElement).value).toBe("");
    expect(wrapper.find("#kachel-faces-key").attributes("type")).toBe("password");
    expect(wrapper.find("#kachel-faces-status").text()).toBe("Connected");
    expect(wrapper.html()).not.toContain("made-up-key");
  });

  it("tells a refused key from a service that is away, and forgets both with an empty address", async () => {
    const wrapper = await card({ address: "http://mac.example:8770", key_set: true });
    expect(wrapper.find("#kachel-faces-status").text()).toBe("Set up");
    for (const [check, words] of [["key", "The key does not fit"], ["away", "Not reachable"]]) {
      vi.mocked(send).mockResolvedValue({ address: "http://mac.example:8770", key_set: true, check });
      await wrapper.find("#kachel-faces-check").trigger("click");
      await flushPromises();
      expect(wrapper.find("#kachel-faces-status").text()).toBe(words);
    }
    vi.mocked(send).mockResolvedValue({ address: "", key_set: false, check: "" });
    await wrapper.find("#kachel-faces-address").setValue("");
    await wrapper.find("#kachel-faces-save").trigger("click");
    await flushPromises();
    expect(send).toHaveBeenLastCalledWith("kachel/faces", "PUT", { address: "" });
    expect(wrapper.find("#kachel-faces-status").text()).toBe("Off");
  });
});
