// Kachel Manager: a Samsung bootloader in download mode, as far as the writing needs one (tests of odin-write.ts and
// odin-heimdall.ts). It reads every packet sent, writes down what it understood in `events`, the sizes on the wire in `wire`
// ("0" = an empty transfer) and the wait of every receive in `waits`, and answers the way Odin answers. `answer` can replace an
// answer (bytes) or hold it back (null: the receive times out, like the T510 did on 2026-12-13).
export type Heard = { event: string; words: number[] };

export class FakeBootloader {
  wire: string[] = [];
  waits: number[] = [];
  controls: number[][] = [];
  packetSize = 131072;
  private queue: (Uint8Array | null)[] = [];
  private part = -1;
  answer: (heard: Heard) => Uint8Array | null | undefined = () => undefined;

  constructor(readonly events: string[] = []) {}

  private reply(heard: Heard, ...words: number[]) {
    this.events.push(heard.event);
    const own = this.answer(heard);
    if (own === null) { this.queue.push(null); return; }
    if (own) { this.queue.push(own); return; }
    const bytes = new Uint8Array(8);
    const view = new DataView(bytes.buffer);
    words.forEach((w, i) => view.setInt32(i * 4, w, true));
    this.queue.push(bytes);
  }

  async send(data: Uint8Array, _timeout: number) {
    this.wire.push(String(data.byteLength));
    if (!data.byteLength) return;
    if (this.part >= 0 && data.byteLength === this.packetSize) {
      this.reply({ event: `part ${this.part}`, words: [] }, 0, this.part);
      this.part += 1;
      return;
    }
    if (data.byteLength !== 1024) throw new Error(`fake bootloader: packet of ${data.byteLength} bytes`);
    const view = new DataView(data.buffer, data.byteOffset, data.byteLength);
    const w = Array.from({ length: 8 }, (_, i) => view.getUint32(i * 4, true));
    this.controls.push(w);
    const [type, request] = w;
    if (type === 0x64 && request === 0) return this.reply({ event: "begin", words: w }, 0x64, 0x1000);
    if (type === 0x64 && request === 5) { this.packetSize = w[2]; return this.reply({ event: `part size ${w[2]}`, words: w }, 0x64, 0); }
    if (type === 0x64 && request === 2) return this.reply({ event: `total ${w[2]}`, words: w }, 0x64, 0);
    if (type === 0x66 && request === 0) return this.reply({ event: "file", words: w }, 0x66, 0);
    if (type === 0x66 && request === 2) { this.part = 0; return this.reply({ event: `sequence ${w[2]}`, words: w }, 0x66, 0); }
    if (type === 0x66 && request === 3) { this.part = -1; return this.reply({ event: `end ${w[3]} id ${w[6]} last ${w[7]}`, words: w }, 0x66, 0); }
    if (type === 0x67) return this.reply({ event: w[1] === 1 ? "reboot" : "end session", words: w }, 0x67, 0);
    throw new Error(`fake bootloader: unknown packet ${type}/${request}`);
  }

  async receive(_length: number, timeout: number): Promise<Uint8Array> {
    this.waits.push(timeout);
    const next = this.queue.shift();
    if (!next) throw new Error("[device] unable to receive packet from device");
    return next;
  }
}
