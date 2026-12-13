// Kachel Manager 0.3.9: the Heimdall way of writing (src/kachel/odin-heimdall.ts), checked against Heimdall 2.0.2's source
// (BridgeManager.cpp SendFile/BeginSession/EndSession, FlashAction.cpp) with the file that Heimdall wrote to the T510 on
// 2026-12-13 and libmjolnir 0.7.4 did not: cache-sparse16.img, 86 581 348 bytes.
import { beforeEach, describe, expect, it } from "vitest";
import { control, END_AFTER_WRITE, HeimdallSession, patience, sequences, timing } from "../src/kachel/odin-heimdall";
import { FakeBootloader } from "./helpers/odin-fake";

const MiB = 1048576;
const SPARSE16 = 86581348;
const CACHE = { partitionName: "CACHE", binaryType: 0, deviceType: 2, identifier: 9 };
// A file of the given size without holding it: every slice is zeros of the right length.
const lazyFile = (size: number) => ({ size, slice: (a = 0, b = size) => new Blob([new Uint8Array(Math.max(0, Math.min(b, size) - a))]) }) as unknown as Blob;
const words = (bytes: Uint8Array) => Array.from({ length: 8 }, (_, i) => new DataView(bytes.buffer).getUint32(i * 4, true));

beforeEach(() => { timing.sleep = async () => {}; });

describe("how Heimdall cuts a file", () => {
  it("sends the T510's sparse CACHE in 30 + 30 + 23 parts and names its real bytes only at the end", () => {
    expect(sequences(SPARSE16, MiB, 30)).toEqual([
      { parts: 30, announced: 30 * MiB, effective: 30 * MiB, last: false },
      { parts: 30, announced: 30 * MiB, effective: 30 * MiB, last: false },
      // libmjolnir 0.7.4 announced this sequence with 23 666 788 bytes and sent 23 MiB; Heimdall announces the 23 parts.
      { parts: 23, announced: 23 * MiB, effective: 23666788, last: true },
    ]);
  });

  it("matches Heimdall at the edges: a whole sequence, a whole part, one byte", () => {
    expect(sequences(60 * MiB, MiB, 30).map((s) => [s.parts, s.announced, s.effective, s.last])).toEqual([[30, 30 * MiB, 30 * MiB, false], [30, 30 * MiB, 30 * MiB, true]]);
    expect(sequences(31 * MiB, MiB, 30).at(-1)).toEqual({ parts: 1, announced: MiB, effective: MiB, last: true });
    expect(sequences(1, MiB, 30)).toEqual([{ parts: 1, announced: MiB, effective: 1, last: true }]);
    expect(sequences(4096, 131072, 800)).toEqual([{ parts: 1, announced: 131072, effective: 4096, last: true }]);
  });

  it("waits like Heimdall: the timeout six times and 250 … 1250 ms between", () => {
    expect(patience(3000)).toBe(21750);
    expect(patience(120000)).toBe(723750);
    expect(END_AFTER_WRITE).toBe(120000);
  });

  it("builds control packets of 1024 bytes with little-endian words", () => {
    const packet = control(0x66, 3, 0, 23666788, 0, 2, 9, 1);
    expect(packet.byteLength).toBe(1024);
    expect(words(packet)).toEqual([0x66, 3, 0, 23666788, 0, 2, 9, 1]);
    expect(packet.slice(32).every((b) => b === 0)).toBe(true);
  });
});

describe("one session, the Heimdall way", () => {
  it("writes the T510's sparse CACHE byte for byte as Heimdall 2.0.2 does", async () => {
    const boot = new FakeBootloader();
    const odin = new HeimdallSession(boot);
    await odin.begin();
    await odin.totalBytes(SPARSE16 + 4096 + 33554432);
    await odin.writeFile(lazyFile(SPARSE16), CACHE);
    await odin.end(false, END_AFTER_WRITE);

    expect(boot.events.filter((e) => !e.startsWith("part ") || e === "part size 1048576")).toEqual([
      "begin", "part size 1048576", `total ${SPARSE16 + 4096 + 33554432}`, "file",
      `sequence ${30 * MiB}`, `end ${30 * MiB} id 9 last 0`,
      `sequence ${30 * MiB}`, `end ${30 * MiB} id 9 last 0`,
      `sequence ${23 * MiB}`, "end 23666788 id 9 last 1",
      "end session",
    ]);
    expect(boot.events.filter((e) => /^part \d+$/.test(e))).toHaveLength(83);
    // EndPhoneFileTransferPacket(effective, 0, deviceType, fileIdentifier, isLastSequence): the second field is 0, not binaryType.
    expect(boot.controls.find((w) => w[0] === 0x66 && w[1] === 3 && w[7] === 1)).toEqual([0x66, 3, 0, 23666788, 0, 2, 9, 1]);
    expect(boot.controls[0]).toEqual([0x64, 0, 4, 0, 0, 0, 0, 0]);
    expect(boot.controls[1]).toEqual([0x64, 5, MiB, 0, 0, 0, 0, 0]);
  });

  it("puts the empty transfers where Heimdall puts them", async () => {
    const boot = new FakeBootloader();
    const odin = new HeimdallSession(boot);
    await odin.begin();
    await odin.totalBytes(3 * MiB);
    boot.wire.length = 0;
    await odin.writeFile(lazyFile(3 * MiB), CACHE);
    // FileTransfer and FlashPart: the packet, then an empty one; the first part alone, every other part after an empty one;
    // the end of a sequence between two empty ones.
    expect(boot.wire).toEqual(["1024", "0", "1024", "0", String(MiB), "0", String(MiB), "0", String(MiB), "0", "1024", "0"]);
  });

  it("waits Heimdall's time on each answer, the long one after the end of a sequence", async () => {
    const boot = new FakeBootloader();
    const odin = new HeimdallSession(boot);
    await odin.begin();
    boot.waits.length = 0;
    await odin.writeFile(lazyFile(MiB), CACHE);
    expect(boot.waits).toEqual([21750, 21750, 21750, 723750]);
    boot.waits.length = 0;
    await odin.end(true, END_AFTER_WRITE);
    expect(boot.waits).toEqual([120000, 21750]);
    expect(boot.controls.slice(-2)).toEqual([[0x67, 0, 0, 0, 0, 0, 0, 0], [0x67, 1, 0, 0, 0, 0, 0, 0]]);
  });

  it("keeps 128 KiB parts when the device cannot change the part size", async () => {
    const boot = new FakeBootloader();
    boot.answer = ({ event }) => { if (event !== "begin") return undefined; const b = new Uint8Array(8); b[0] = 0x64; return b; };
    const odin = new HeimdallSession(boot);
    await odin.begin();
    expect(boot.events).toEqual(["begin"]);
    expect([odin.packetSize, odin.sequenceLength, odin.sequenceTimeout]).toEqual([131072, 800, 30000]);
  });

  it("stops on an answer of another type or a part index out of turn", async () => {
    const boot = new FakeBootloader();
    const odin = new HeimdallSession(boot);
    await odin.begin();
    boot.answer = ({ event }) => (event.startsWith("end ") ? new Uint8Array(8).fill(0xff) : undefined);
    await expect(odin.writeFile(lazyFile(MiB), CACHE)).rejects.toThrow("expected 0x66");
    const other = new FakeBootloader();
    const second = new HeimdallSession(other);
    await second.begin();
    other.answer = ({ event }) => { if (event !== "part 0") return undefined; const b = new Uint8Array(8); b[4] = 3; return b; };
    await expect(second.writeFile(lazyFile(MiB), CACHE)).rejects.toThrow("expected file part index 0, received 3");
  });
});

describe("empty transfers the device does not take in time (0.3.10)", () => {
  it("lets a late one before a packet go in front of it, where Heimdall puts it", async () => {
    const boot = new FakeBootloader();
    const odin = new HeimdallSession(boot);
    await odin.begin();
    boot.busyAfter = (event) => event === "part 0";
    await odin.writeFile(lazyFile(2 * MiB), CACHE);
    // The empty transfer before part 2 waits for the device and reaches it right before part 2: its place in Heimdall too.
    expect(odin.lateEmpty).toEqual(["before part 2"]);
    expect(boot.events).toContain("stray empty before packet");
  });

  it("without a way to take it back, says so in the log and goes on", async () => {
    const boot = new FakeBootloader();
    const lines: string[] = [];
    const odin = new HeimdallSession(boot, (l) => lines.push(l));
    await odin.begin();
    boot.busyAfter = (event) => event.startsWith("end ") && event.endsWith("last 1");
    await odin.writeFile(lazyFile(MiB), CACHE);
    await odin.end(false);
    expect(lines).toContain("empty transfer after End 1 (last) could not be taken back");
    expect(boot.events.slice(-2)).toEqual(["stray empty before packet", "end session"]);
  });

  it("does nothing when every empty transfer is taken at once", async () => {
    const boot = new FakeBootloader();
    const odin = new HeimdallSession(boot, () => {}, undefined, [async () => { throw new Error("must not be called"); }]);
    await odin.begin();
    await odin.writeFile(lazyFile(3 * MiB), CACHE);
    await odin.end(true);
    expect(odin.lateEmpty).toEqual([]);
  });
});
