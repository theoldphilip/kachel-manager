// Kachel Manager: a Fire HD 8 Plus as fastboot over WebUSB shows it (tests of fastboot.ts). It reads every packet, keeps the
// commands in `heard` and what was written in `flashed`, and answers like kaeru. `answer` replaces an answer; `breakAt` pulls
// the cable at a command or in the middle of a download.
export const SERIAL = "G0TEST0000000001";

export class FakeFire {
  vendorId = 0x1949; productId = 0x0650; opened = false; configuration: any;
  heard: string[] = [];
  flashed: { partition: string; size: number }[] = [];
  vars: Record<string, string | undefined> = {
    product: "raspite", unlocked: "yes", "kaeru-version": "2.0.0", "max-download-size": "0x8000000", serialno: SERIAL,
    "partition-size:boot": "2000000", "partition-size:cache": "21c00000",
  };
  answer: (command: string) => string[] | undefined = () => undefined;
  /** The cable is pulled when this command comes, or ("data:<bytes>") once so many bytes of a download have arrived. */
  breakAt = "";
  private queue: string[] = [];
  private expected = 0; private got = 0; private memory = 0; private gone = false;

  constructor(proto = 0x03) {
    this.configuration = { interfaces: [{ interfaceNumber: 0, alternate: { alternateSetting: 0 }, alternates: [{ alternateSetting: 0,
      interfaceClass: 0xff, interfaceSubclass: 0x42, interfaceProtocol: proto,
      endpoints: [{ type: "bulk", direction: "in", endpointNumber: 1, packetSize: 512 }, { type: "bulk", direction: "out", endpointNumber: 2, packetSize: 512 }] }] }] };
  }
  get usb() { return this as unknown as USBDevice; }
  async open() { this.opened = true; }
  async close() { this.opened = false; }
  async selectConfiguration() {}
  async claimInterface() {}
  async releaseInterface() {}
  async selectAlternateInterface() {}

  private pull(): never { this.gone = true; throw new Error("The device was disconnected."); }

  async transferOut(_endpoint: number, data: Uint8Array) {
    if (this.gone) this.pull();
    const ok = { status: "ok", bytesWritten: data.byteLength };
    if (this.expected) {
      this.got += data.byteLength;
      if (this.breakAt.startsWith("data:") && this.got >= Number(this.breakAt.slice(5))) this.pull();
      if (this.got > this.expected) throw new Error("fake fire: more bytes than announced");
      if (this.got === this.expected) { this.memory = this.got; this.expected = 0; this.queue.push(...(this.answer("data") || ["OKAY"])); }
      return ok;
    }
    const command = new TextDecoder().decode(data);
    this.heard.push(command);
    if (command === this.breakAt) this.pull();
    const own = this.answer(command);
    if (own) { this.queue.push(...own); return ok; }
    const [verb, ...rest] = command.split(":");
    const what = rest.join(":");
    if (verb === "getvar") this.queue.push(this.vars[what] === undefined ? "FAILunknown variable" : `OKAY${this.vars[what]}`);
    else if (verb === "download") { this.expected = parseInt(what, 16); this.got = 0; this.queue.push(`DATA${what}`); }
    else if (verb === "flash") { this.flashed.push({ partition: what, size: this.memory }); this.queue.push("INFOwriting", "OKAY"); }
    else if (command === "reboot") this.queue.push("OKAY");
    else this.queue.push("FAILunknown command");
    return ok;
  }

  async transferIn() {
    if (this.gone) this.pull();
    const next = this.queue.shift();
    if (next === undefined) return new Promise<never>(() => {});
    return { status: "ok", data: new DataView(new TextEncoder().encode(next).buffer) };
  }
}
