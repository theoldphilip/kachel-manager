// Kachel Manager: one Odin handshake per download mode (src/kachel/odin-link.ts). T510 2026-12-02: after the trial the
// bootloader took no second handshake ("unable to receive packet from device"); the writing now resumes the connection
// without it, as Heimdall's --resume does, and a device plugged in anew (a new USBDevice) gets the handshake again.
import { beforeEach, describe, expect, it, vi } from "vitest";

const calls: string[] = [];
vi.mock("@lineageos-infra/libmjolnir", () => ({
  OdinDevice: class {
    deviceOptions = { timeout: 1 };
    transport = { connect: async () => { calls.push("connect"); }, send: async () => {}, receive: async () => new Uint8Array([0xff, 0, 0, 0, 3, 0, 0, 0]) };
    async initialize() { calls.push("handshake"); }
    async beginSession() { calls.push("beginSession"); }
    async getPitData() { calls.push("getPitData"); return { entryCount: 0, entries: [] }; }
    async endSession() { calls.push("endSession"); }
    async close() { calls.push("close"); }
  },
}));
import { describeAnswer, openLink } from "../src/kachel/odin-link";
import { readPit } from "../src/kachel/odin-readonly";

beforeEach(() => { calls.length = 0; });

describe("the connection to a device in download mode", () => {
  it("shakes hands once: the trial a second time, and the writing after it, resume", async () => {
    const usb = {} as USBDevice;
    await readPit(usb);
    await readPit(usb);
    const link = await openLink(usb);
    expect(link.resumed).toBe(true);
    expect(calls.filter((c) => c === "handshake")).toHaveLength(1);
    expect(calls.filter((c) => c === "connect")).toHaveLength(2);
  });

  it("shakes hands again with a device plugged in anew", async () => {
    await readPit({} as USBDevice);
    await readPit({} as USBDevice);
    expect(calls.filter((c) => c === "handshake")).toHaveLength(2);
  });

  it("reads the wire along: bytes sent and the last answer, described as Odin reads it", async () => {
    const link = await openLink({} as USBDevice);
    await link.device.transport.send(new Uint8Array(10), 1);
    await link.device.transport.receive(8, 1);
    expect(link.wire.sent).toBe(10);
    expect(describeAnswer(link.wire.last)).toBe("type 255 (0xff), 8 bytes: ff 00 00 00 03 00 00 00");
    expect(describeAnswer(null)).toBe("none");
  });

  it("says in the log whether it shook hands afresh or resumed (0.3.11)", async () => {
    const usb = {} as USBDevice;
    const lines: string[] = [];
    await openLink(usb, (l) => lines.push(l));
    await openLink(usb, (l) => lines.push(l));
    expect(lines).toEqual(["fresh handshake: ODIN → LOKE", "fresh handshake: done",
      "resume: connected without a new handshake (a session already ran in this download mode)"]);
  });
});
