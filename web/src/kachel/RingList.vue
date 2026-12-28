<script setup lang="ts">
// Kachel Manager: "Wer war da?" under "Wer war das?" (FacesView.vue): who rang in the last seven days, day by day. The
// service in the house keeps the list, only while the switch is on; a service from before does not have it, and then
// nothing stands here.
import { computed, onMounted, ref } from "vue";
import { editorLanguage, t } from "../i18n";
import { useUiStore } from "../stores/ui";
import { keepRings, loadRings, type Ring, type Rings } from "./faces";

const FIRST = 12; // rings shown before "show all"
const ui = useUiStore();
const words = (key: string, values = {}) => t(`editor.settings.kachel_faces.rings.${key}`, values);
const all = ref<Rings | null>(null);
const busy = ref(false);
const whole = ref(false);

async function load() {
  try { all.value = await loadRings(); } catch { if (all.value) all.value = { ...all.value, why: "away" }; }
}
defineExpose({ load });
onMounted(load);

const format = (options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat(editorLanguage(), options);
const midnight = (days: number) => { const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - days); return d.getTime(); };
function dayOf(at: number) {
  if (at * 1000 >= midnight(0)) return words("today");
  if (at * 1000 >= midnight(1)) return words("yesterday");
  return format({ weekday: "long", day: "numeric", month: "long" }).format(at * 1000);
}
const clock = (at: number) => format({ hour: "2-digit", minute: "2-digit" }).format(at * 1000);
function who(ring: Ring) {
  if (!ring.people.length) return words("nobody");
  const known = ring.people.filter((p) => p.name).map((p) => (p.sure ? p.name! : words("maybe", { name: p.name })));
  const strangers = ring.people.length - known.length;
  return [...known, ...(strangers ? [strangers > 1 ? `${strangers} × ${words("unknown")}` : words("unknown")] : [])].join(", ");
}
const days = computed(() => {
  const out: { day: string; rings: Ring[] }[] = [];
  for (const ring of (all.value?.rings || []).slice(0, whole.value ? undefined : FIRST)) {
    const day = dayOf(ring.at);
    if (out[out.length - 1]?.day !== day) out.push({ day, rings: [] });
    out[out.length - 1].rings.push(ring);
  }
  return out;
});
async function turn() {
  busy.value = true;
  try {
    all.value = await keepRings(!all.value!.on);
    ui.toast(words(all.value.on ? "on" : "off"));
  } catch (error: any) {
    ui.toast(error.message);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section v-if="all && (all.can || all.why)" class="card" id="ring-list">
    <div class="rl-head">
      <h2>{{ words("title") }}</h2>
      <button v-if="all.can" type="button" class="switch" role="switch" id="ring-list-on" :aria-checked="all.on" :aria-label="words('title')" :disabled="busy" @click="turn"></button>
    </div>
    <p>{{ words(all.why ? "away" : "about") }}</p>
    <template v-if="all.on && !all.why">
      <p v-if="!all.rings.length" class="rl-none">{{ words("none") }}</p>
      <template v-for="day in days" :key="day.day">
        <h3>{{ day.day }}</h3>
        <ul>
          <li v-for="ring in day.rings" :key="ring.at"><time>{{ clock(ring.at) }}</time><span>{{ who(ring) }}</span></li>
        </ul>
      </template>
      <button v-if="!whole && all.rings.length > FIRST" type="button" class="btn quiet" id="ring-list-more" @click="whole = true">{{ words("more") }}</button>
    </template>
  </section>
</template>

<style scoped>
#ring-list { margin: 0; }
.rl-head { display: flex; align-items: center; justify-content: space-between; gap: 14px; }
.rl-none { color: var(--muted); }
#ring-list h3 { margin: 14px 0 4px; font-size: 14px; color: var(--muted); }
#ring-list ul { list-style: none; margin: 0; padding: 0; }
#ring-list li { display: flex; gap: 14px; min-height: 40px; align-items: center; border-top: 1px solid var(--line); }
#ring-list time { flex: none; width: 52px; color: var(--muted); font-variant-numeric: tabular-nums; }
#ring-list li span { min-width: 0; overflow-wrap: anywhere; }
</style>
