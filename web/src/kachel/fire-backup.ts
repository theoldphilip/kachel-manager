// Kachel Manager: the images read from the Fire over TWRP, sent to the add-on (kachel_installer_fire.py), which keeps them.
// In pieces: Home Assistant's Supervisor takes at most 16 MB a request. A piece that did not arrive is sent again from
// where the add-on stands.
import { api, send } from "../api";
import type { TwrpRead } from "./adb-twrp";

/** A saved image as the add-on shows it. `way_back`: Amazon's own, intact boot; a saved Kachel boot never is one. */
export type SavedImage = { sha256: string; partition: string; size: number; device: string; saved: number;
  origin: "fireos" | "kachel" | "unknown" | "recovery"; way_back: boolean; fingerprint?: string; kernel_sha256?: string;
  /** Whether Kachel OS is known to run with this boot's kernel (kachel_bootimg.KERNELS); without that nothing is built. */
  kernel_known?: boolean };

export const BASE = "kachel/installer-fire";
export const PIECE = 4 << 20;

export async function saveImage(read: TwrpRead, index: number, onProgress: (bytes: number) => void = () => {}, attempts = 4): Promise<SavedImage | null> {
  const { partition, blob, sha256 } = read.images[index];
  const begin = () => send<{ received: number; done: boolean }>(`${BASE}/backup`, "POST",
    { partition, size: blob.size, sha256, device: read.device, model: read.model, battery: read.battery });
  let state = await begin();
  let tries = attempts;
  while (!state.done && state.received < blob.size) {
    const at = state.received;
    try {
      const answer = await api(`${BASE}/backup/${sha256}?offset=${at}`, { method: "PUT", body: blob.slice(at, at + PIECE),
        headers: { "Content-Type": "application/octet-stream" } });
      state = { ...state, received: (await answer.json()).received };
      tries = attempts;
    } catch (error) {
      if (--tries <= 0) throw error;
      state = await begin();
    }
    onProgress(state.received);
  }
  return state.done ? null : send<SavedImage>(`${BASE}/backup/${sha256}/finish`, "POST");
}

/** Save every image; the boot's sha256, by which the add-on knows it. */
export async function saveAll(read: TwrpRead, onProgress: (partition: string, bytes: number) => void = () => {}): Promise<string> {
  for (const [index, image] of read.images.entries()) await saveImage(read, index, (bytes) => onProgress(image.partition, bytes));
  return read.images.find((image) => image.partition === "boot")!.sha256;
}
