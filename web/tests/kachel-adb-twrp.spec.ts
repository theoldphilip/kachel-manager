// Kachel Manager: the Fire in TWRP over adb (src/kachel/adb-twrp.ts) and its images on the way to the add-on
// (fire-backup.ts): fixed words, the checks before anything is read, and pieces that go on where the add-on stands.
import { beforeAll, describe, expect, it, vi } from "vitest";
import type { AdbReader } from "../src/kachel/adb-webusb";
import { BACKUP, readTwrp, toFastboot, TWRP, TwrpRefused } from "../src/kachel/adb-twrp";
import { deviceId } from "../src/kachel/fastboot";
import { PIECE, saveAll } from "../src/kachel/fire-backup";
import { sha256Hex } from "../src/kachel/installer";
import { failure, fakeApi } from "./helpers/fake-api";
import { SERIAL } from "./helpers/fastboot-fake";

vi.setConfig({ testTimeout: 20_000 });
const image =(partition: keyof typeof BACKUP) => new Uint8Array(BACKUP[partition]).fill(partition === "boot" ? 3 : 4);
const sums: Record<string, string> = {};
beforeAll(async () => { for (const p of ["boot", "recovery"] as const) sums[p] = await sha256Hex(new Blob([image(p)])); });

/** A tablet in TWRP; `says` replaces an answer, `cut` ends every image early. */
function tablet(says: Record<string, string> = {}, cut = 0) {
  const heard: string[] = [];
  const name = (argv: readonly string[]) => argv[argv.length - 1].split("/").pop() as keyof typeof BACKUP;
  const link: AdbReader = {
    serial: SERIAL,
    run: async (argv) => {
      const line = argv.join(" ");
      heard.push(line);
      if (line in says) return says[line];
      if (argv[0] === "getprop") return "raspite\r\n";
      if (argv[0] === "cat") return "87\n";
      if (argv[0] === "blockdev") return `${BACKUP[name(argv)]}\n`;
      if (argv[0] === "sha256sum") return `${sums[name(argv)]}  ${argv[1]}\n`;
      return "";
    },
    read: async (argv, sink) => {
      heard.push(argv.join(" "));
      const bytes = image(name(argv));
      for (let at = 0; at < bytes.length - cut; at += 8 << 20) sink(bytes.subarray(at, Math.min(at + (8 << 20), bytes.length - cut)));
    },
    close: async () => {},
  };
  return { link, heard };
}

describe("reading the tablet", () => {
  it("checks model and battery, reads both images and then starts fastboot", async () => {
    const { link, heard } = tablet();
    const log: string[] = [];
    const read = await readTwrp(link, (line) => log.push(line));
    await toFastboot(link);
    expect(read).toMatchObject({ model: "raspite", battery: 87, device: await deviceId(SERIAL) });
    expect(read.images.map((i) => [i.partition, i.blob.size, i.sha256])).toEqual([["boot", 33554432, sums.boot], ["recovery", 50331648, sums.recovery]]);
    expect(heard[0]).toBe("getprop ro.product.device");
    expect(heard[heard.length - 1]).toBe("reboot bootloader");
    expect(log.join("\n")).not.toContain(SERIAL);
  });

  const battery = "cat /sys/class/power_supply/battery/capacity";
  const refusals: [string, Record<string, string>][] = [
    ["model", { "getprop ro.product.device": "karnak" }], ["battery", { [battery]: "49" }], ["battery", { [battery]: "cat: not found" }],
    ["size", { "blockdev --getsize64 /dev/block/by-name/boot": "67108864" }],
  ];
  it.each(refusals)("refuses a wrong %s before reading an image", async (reason, says) => {
    const { link, heard } = tablet(says);
    await expect(readTwrp(link)).rejects.toMatchObject({ reason });
    expect(heard.some((line) => line.startsWith("cat /dev/block"))).toBe(false);
  });

  it("refuses an image that is cut short or is not what the tablet has", async () => {
    await expect(readTwrp(tablet({}, 100).link)).rejects.toBeInstanceOf(TwrpRefused);
    await expect(readTwrp(tablet({ "sha256sum /dev/block/by-name/boot": "0".repeat(64) }).link)).rejects.toMatchObject({ reason: "read" });
  });

  it("knows no verb that writes and no other partition", () => {
    const lines = [TWRP.model(), TWRP.battery(), TWRP.size("boot"), TWRP.sha256("boot"), TWRP.read("boot"), TWRP.toFastboot()].map((argv) => argv[0]);
    expect(lines).toHaveLength(Object.keys(TWRP).length);
    expect(new Set(lines)).toEqual(new Set(["getprop", "cat", "blockdev", "sha256sum", "reboot"]));
    for (const partition of ["userdata", "../../../data", "boot; rm"]) expect(() => TWRP.read(partition as any)).toThrow("not allowed");
  });
});

describe("saving in the add-on", () => {
  it("sends pieces, goes on after one was lost, and gives boot's sha256", async () => {
    const read = await readTwrp(tablet().link);
    const received: Record<string, number> = {};
    const lose = vi.fn();
    const api = fakeApi({
      "POST kachel/installer-fire/backup": ({ body }) => ({ received: received[body.sha256] ||= 0, done: false }),
      "PUT kachel/installer-fire/backup/:sha": ({ params, query, body }) => {
        if (received[params.sha] === PIECE && !lose.mock.calls.length) { lose(); return failure(502, "gone"); }
        expect(Number(query.get("offset"))).toBe(received[params.sha]);
        return { received: (received[params.sha] += (body as Blob).size) };
      },
      "POST kachel/installer-fire/backup/:sha/finish": ({ params }) => ({ sha256: params.sha }),
    });
    expect(await saveAll(read)).toBe(sums.boot);
    expect(received).toEqual({ [sums.boot]: BACKUP.boot, [sums.recovery]: BACKUP.recovery });
    expect(lose).toHaveBeenCalledTimes(1);
    expect(JSON.stringify(api.calls.map((c) => c.body))).not.toContain(SERIAL);
  });
});
