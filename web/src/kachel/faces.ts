// Kachel Manager: the faces at the door nobody has named yet (screen_manager/app/kachel_faces.py). One list for the page,
// the sidebar's number and the overview's notice, so a name given on the page counts everywhere at once.
import { useEventListener } from "@vueuse/core";
import { onMounted, ref } from "vue";
import { getJson, send } from "../api";

export type Face = { id: string; at: number; guess?: string };
export type OpenFaces = { on: boolean; faces: Face[]; names: string[]; why?: "away" | "key" };

export const openFaces = ref<OpenFaces | null>(null);

let asking: Promise<void> | null = null;
export function loadFaces(): Promise<void> {
  asking ??= getJson<OpenFaces>("kachel/faces/open")
    .then((found) => { if (found && Array.isArray(found.faces)) openFaces.value = found; })
    .catch(() => { if (openFaces.value) openFaces.value = { ...openFaces.value, why: "away" }; })
    .finally(() => { asking = null; });
  return asking;
}

/** For App.vue: the list at the start, and again when a phone comes back to the app: somebody may have rung since. */
export function watchFaces() {
  onMounted(loadFaces);
  useEventListener(document, "visibilitychange", () => { if (document.visibilityState === "visible") void loadFaces(); });
}

const path = (face: Face) => `kachel/faces/open/${encodeURIComponent(face.id)}`;
export const pictureOf = (face: Face) => `api/${path(face)}.jpg`;

function over(face: Face) {
  if (openFaces.value) openFaces.value = { ...openFaces.value, faces: openFaces.value.faces.filter((f) => f.id !== face.id) };
}
/** Gives the face a name; what comes back is the known person's own spelling. */
export async function nameFace(face: Face, name: string): Promise<string> {
  const kept = (await send<{ name: string }>(path(face), "POST", { name })).name;
  over(face);
  if (openFaces.value && !openFaces.value.names.includes(kept)) openFaces.value.names = [...openFaces.value.names, kept];
  return kept;
}
export async function dropFace(face: Face) {
  await send(path(face), "DELETE");
  over(face);
}

/** Who rang (kachel_faces.rings): kept by the service, and only while it is turned on. */
export type Ring = { at: number; people: { name?: string; sure?: boolean }[] };
export type Rings = { can: boolean; on: boolean; rings: Ring[]; why?: "away" | "key" };
export const loadRings = () => getJson<Rings>("kachel/faces/rings");
export const keepRings = (on: boolean) => send<Rings>("kachel/faces/rings", "PUT", { on });
