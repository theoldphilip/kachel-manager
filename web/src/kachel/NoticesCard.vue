<script setup lang="ts">
// Kachel Manager: which notices this Kachel device gets (screen_manager/app/kachel_notices.py, F4): doorbell, mail, parcel,
// other. Home Assistant sends one event, kachel_notify, and the Kachel Manager hands it to the devices chosen here. Nothing
// is chosen at first. How the device shows it is its own (the Laufband: only the doorbell, a strip in its header).
import { ref, watch } from "vue";
import { getJson, send } from "../api";
import { t } from "../i18n";
import { glyph } from "../model/topbar";
import { useScreenStore } from "../stores/screen";

type Notices = { kinds: string[]; all: string[] };
const scr = useScreenStore();
const notices = ref<Notices | null>(null);
const busy = ref(false);
const route = (id: string) => `screens/${encodeURIComponent(id)}/kachel/notices`;

watch(() => scr.currentScreen?.id, async () => {
  notices.value = null;
  const screen = scr.currentScreen;
  if (!screen || screen.virtual || !(screen.kachel || screen.kachel_kind)) return;
  try { notices.value = await getJson<Notices>(route(screen.id)); } catch { notices.value = null; }
}, { immediate: true });

async function toggle(kind: string) {
  const screen = scr.currentScreen, now = notices.value;
  if (!screen || !now || busy.value) return;
  const kinds = now.kinds.includes(kind) ? now.kinds.filter((k) => k !== kind) : [...now.kinds, kind];
  busy.value = true;
  try { notices.value = await send<Notices>(route(screen.id), "PUT", { kinds }); } finally { busy.value = false; }
}
</script>

<template>
  <section v-if="notices" class="set-card" id="settings-kachel-notices">
    <h4><span class="mdi">{{ glyph("F009A") }}</span>{{ t("editor.kachel_notices.title") }}</h4>
    <p class="hint">{{ t("editor.kachel_notices.note") }}</p>
    <div v-for="kind in notices.all" :key="kind" class="srow" :data-notice="kind">
      <span class="s-label">{{ t(`editor.kachel_notices.kinds.${kind}`) }}</span>
      <button type="button" class="switch" role="switch" :aria-checked="notices.kinds.includes(kind) ? 'true' : 'false'" :disabled="busy"
        :aria-label="t(`editor.kachel_notices.kinds.${kind}`)" @click="toggle(kind)"></button>
    </div>
  </section>
</template>
