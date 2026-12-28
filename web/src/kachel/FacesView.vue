<script setup lang="ts">
// Kachel Manager: "Wer war das?" – every face at the door nobody has named yet (wish of 2026-12-28), as on the tablet's
// doorbell card but also after that card was put away, and made for a phone first. #/faces, so a message on a phone can
// lead straight here.
import { computed, onMounted, reactive, ref } from "vue";
import { editorLanguage, t } from "../i18n";
import { useUiStore } from "../stores/ui";
import RingList from "./RingList.vue";
import { dropFace, loadFaces, nameFace, openFaces, pictureOf, type Face } from "./faces";

const ui = useUiStore();
const words = (key: string, values = {}) => t(`editor.settings.kachel_faces.open.${key}`, values);
const typed = reactive<Record<string, string>>({});
const missing = reactive<Record<string, boolean>>({});
const busy = ref(""); // the face being answered for
const sure = ref(""); // the one whose "not remembered" was tapped once
const loading = ref(true);
const list = ref<InstanceType<typeof RingList> | null>(null);

async function load() {
  loading.value = true;
  await Promise.all([loadFaces(), list.value?.load()]);
  loading.value = false;
}
onMounted(load);

const when = (at: number) => new Intl.DateTimeFormat(editorLanguage(), { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }).format(at * 1000);
// The faces of one ring stand together: the service dates them within seconds of each other.
const rings = computed(() => {
  const out: { at: number; faces: Face[] }[] = [];
  for (const face of openFaces.value?.faces || []) {
    const last = out[out.length - 1];
    if (last && last.at - face.at <= 30) last.faces.push(face);
    else out.push({ at: face.at, faces: [face] });
  }
  return out;
});
const others = (face: Face) => (openFaces.value?.names || []).filter((name) => name !== face.guess);
const empty = computed(() => {
  const all = openFaces.value;
  if (!all) return loading.value ? t("editor.common.loading") : words("away");
  if (!all.on) return words("off");
  if (all.why) return words(all.why);
  return all.faces.length ? "" : words("none");
});

async function answer(face: Face, what: () => Promise<string>) {
  if (busy.value) return;
  busy.value = face.id;
  try {
    ui.toast(await what());
    void list.value?.load(); // the name stands there too now
  } catch (error: any) {
    ui.toast(error.message);
    await loadFaces(); // named at the tablet meanwhile, perhaps
  } finally {
    busy.value = sure.value = "";
  }
}
const name = (face: Face, who: string) => { if (who.trim()) void answer(face, async () => words("saved", { name: await nameFace(face, who.trim()) })); };
function drop(face: Face) {
  if (sure.value !== face.id) { sure.value = face.id; return; }
  void answer(face, async () => { await dropFace(face); return words("dropped"); });
}
</script>

<template>
  <div class="panel wide faces" id="faces-page">
    <div class="panel-head">
      <div class="tx">
        <span class="eyebrow">{{ words("eyebrow") }}</span>
        <h1>{{ words("nav") }}</h1>
        <p>{{ words("intro") }}</p>
      </div>
      <button type="button" class="btn quiet" id="faces-again" :disabled="loading" @click="load">{{ words("again") }}</button>
    </div>
    <p v-if="empty" class="card faces-empty" role="status">{{ empty }}</p>
    <section v-for="ring in rings" :key="ring.at" class="faces-ring">
      <h2>{{ when(ring.at) }}</h2>
      <article v-for="face in ring.faces" :key="face.id" class="card face" :data-face="face.id" :aria-busy="busy === face.id">
        <div v-if="missing[face.id]" class="face-picture gone">{{ words("no_picture") }}</div>
        <img v-else class="face-picture" :src="pictureOf(face)" :alt="words('picture', { when: when(face.at) })" loading="lazy" @error="missing[face.id] = true" />
        <div class="face-answer">
          <div class="face-names">
            <button v-if="face.guess" type="button" class="btn primary" data-name="guess" :disabled="!!busy" @click="name(face, face.guess)">{{ words("maybe", { name: face.guess }) }}</button>
            <button v-for="who in others(face)" :key="who" type="button" class="btn" :data-name="who" :disabled="!!busy" @click="name(face, who)">{{ who }}</button>
          </div>
          <form class="face-new" @submit.prevent="name(face, typed[face.id] || '')">
            <input v-model="typed[face.id]" type="text" maxlength="40" autocomplete="off" autocapitalize="words" spellcheck="false" :placeholder="words('new')" :aria-label="words('new')" :disabled="!!busy" />
            <button type="submit" class="btn primary" :disabled="!!busy || !typed[face.id]?.trim()">{{ words("save") }}</button>
          </form>
          <button type="button" class="btn quiet face-drop" :class="{ danger: sure === face.id }" :disabled="!!busy" @click="drop(face)">{{ words(sure === face.id ? "sure" : "drop") }}</button>
        </div>
      </article>
    </section>
    <small v-if="rings.length" class="faces-note">{{ words("note") }}</small>
    <RingList v-if="openFaces?.on" ref="list" />
  </div>
</template>

<style scoped>
.faces { display: grid; gap: 16px; }
.faces-empty { margin: 0; color: var(--muted); }
.faces-ring { display: grid; gap: 10px; }
.faces-ring h2 { margin: 0 0 0 4px; font-size: 14px; font-weight: 600; color: var(--muted); }
.face { display: flex; gap: 16px; align-items: flex-start; margin: 0; }
.face-picture { flex: none; width: 132px; height: 132px; border-radius: 14px; object-fit: cover; background: var(--seg); }
.face-picture.gone { display: grid; place-items: center; padding: 8px; font-size: 12.5px; color: var(--muted); text-align: center; }
.face-answer { flex: 1; min-width: 0; display: grid; gap: 10px; }
.face-names { display: flex; flex-wrap: wrap; gap: 8px; }
.face-names .btn { min-height: 40px; max-width: 100%; overflow: hidden; text-overflow: ellipsis; border: 1px solid var(--line-strong); }
.face-new { display: flex; gap: 8px; }
.face-new input { flex: 1; min-width: 0; min-height: 40px; font-size: 16px; } /* 16px: a phone does not zoom into it */
.face-new .btn, .face-drop { min-height: 40px; }
.face-drop { justify-self: start; }
.faces-note { color: var(--muted); }
@media (max-width: 560px) {
  .face { flex-direction: column; align-items: stretch; }
  .face-picture { width: 100%; height: auto; max-height: 260px; object-fit: contain; }
  .face-drop { justify-self: stretch; }
}
</style>
