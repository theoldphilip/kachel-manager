<script setup lang="ts">
// Kachel Manager: the device's own settings, category by category as on the device, and the search over all of them
// (wish of 2026-12-28; screen_manager/app/kachel_settings.py). The Settings tab draws the list of categories and says
// which one is open (`group`) and what is searched (`query`); this keeps the live connection: a change made at the
// device, by voice or in Home Assistant is here at once, and one made here is made by the device itself.
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useDocumentVisibility } from "@vueuse/core";
import { getJson, send } from "../api";
import { editorLanguage, t } from "../i18n";
import { text, type Texts } from "../model/plugins";
import { glyph } from "../model/topbar";
import { useScreenStore } from "../stores/screen";
import { useUiStore } from "../stores/ui";
import DevicePanel from "./DevicePanel.vue";
import SettingLine from "./SettingLine.vue";
import { extraGroup, folded, GROUP_EXTRAS, GROUP_ICONS, searched, type ExtraRow, type SettingsReport, type SettingsRow } from "./allSettings";

const props = defineProps<{ group: string; query: string }>();
const emit = defineEmits<{ report: [SettingsReport | null]; open: [string] }>();
const scr = useScreenStore();
const ui = useUiStore();
const visible = useDocumentVisibility();
const report = ref<SettingsReport | null>(null);
const offline = ref(false);
let events: EventSource | null = null;
const route = (id: string) => `screens/${encodeURIComponent(id)}/kachel/settings`;

function take(data: SettingsReport) {
  report.value = data.available ? data : null;
  offline.value = false;
  emit("report", report.value);
}
let of = "";
function listen() {
  events?.close(); events = null;
  const screen = scr.currentScreen;
  if (of !== (screen?.id || "")) { of = screen?.id || ""; report.value = null; extras.value = null; emit("report", null); }
  if (!screen || screen.virtual || visible.value !== "visible" || typeof EventSource === "undefined") return;
  const stream = new EventSource(`api/${route(screen.id)}/events`);
  events = stream;
  stream.onmessage = (event) => {
    if (events !== stream) return;
    const data = JSON.parse(event.data);
    if (data.offline) offline.value = true; else take(data);
  };
  stream.onerror = () => { if (events === stream) offline.value = true; };
}
const extras = ref<ExtraRow[] | null>(null);
watch(() => [scr.currentScreen?.id, visible.value], listen, { immediate: true });
onBeforeUnmount(() => { events?.close(); events = null; });

// One change at a time for a row, the newest wins: a slider let go twice does not come back to the first.
let asked = 0;
async function set(row: SettingsRow, value: string) {
  const screen = scr.currentScreen;
  if (!screen) return;
  const mine = ++asked;
  if (row.kind === "switch") row.on = value === "on";
  else if (row.kind === "choice") row.current = Number(value);
  try {
    const data = await send<SettingsReport>(route(screen.id), "POST", { id: row.id, value });
    if (mine === asked && scr.currentScreen?.id === screen.id) take(data);
  } catch (error: any) {
    ui.toast(error.message);
    try { const data = await getJson<SettingsReport>(route(screen.id)); if (mine === asked && scr.currentScreen?.id === screen.id) take(data); }
    catch { /* The stream brings the values back when the device answers again. */ }
  }
}

const rows = computed(() => (report.value?.rows || []).filter((row) => row.group === props.group));
const cards = computed(() => {
  const out: { section: string; rows: SettingsRow[] }[] = [];
  for (const row of rows.value) {
    const card = out.find((c) => c.section === row.section);
    if (card) card.rows.push(row); else out.push({ section: row.section, rows: [row] });
  }
  return out;
});
const title = (id: string) => report.value?.groups.find((g) => g.id === id)?.label || "";
const path = (row: SettingsRow) => [title(row.group), row.section].filter(Boolean).join(" › ");

// The search: the device's rows, changed right there, and the rows only Home Assistant has, which lead to their place.
const hits = computed(() => (report.value && props.query.trim() ? searched(report.value, props.query) : []));
watch(() => props.query.trim() !== "", async (searching) => {
  const screen = scr.currentScreen;
  if (!searching || extras.value || !screen) return;
  try {
    const data = await getJson<{ section: string; rows: { key: string; label: Texts }[] }[]>(`screens/${encodeURIComponent(screen.id)}/kachel/device?language=${encodeURIComponent(editorLanguage())}`);
    if (scr.currentScreen?.id !== screen.id) return;
    extras.value = data.flatMap((s) => s.rows.map((row) => ({ key: row.key, label: text(row.label), group: extraGroup(s.section, row.key) || "" }))).filter((row) => row.group);
  } catch { /* The device's own rows are found all the same. */ }
});
const links = computed(() => {
  const words = folded(props.query).split(/\s+/).filter(Boolean);
  return words.length ? (extras.value || []).filter((row) => words.every((word) => folded(`${row.label} ${title(row.group)}`).includes(word))) : [];
});
const count = computed(() => hits.value.length + links.value.length);
</script>

<template>
  <div v-if="report" class="all-settings">
    <template v-if="query.trim()">
      <p class="hint" role="status" data-settings="count">{{ count === 0 ? t("editor.screen_settings.kachel_settings.nothing")
        : count === 1 ? t("editor.screen_settings.kachel_settings.hit") : t("editor.screen_settings.kachel_settings.hits", { n: count }) }}</p>
      <section v-if="count" class="set-card" data-settings="hits">
        <SettingLine v-for="row in hits" :key="`${row.group}-${row.id || row.label}`" :row="row" :path="path(row)" :disabled="offline" @set="(value: string) => set(row, value)" />
        <button v-for="row in links" :key="row.key" type="button" class="kset-link" :data-link="row.key" @click="emit('open', row.group)">
          <span><b>{{ row.label }}</b><small>{{ title(row.group) }}</small></span><span class="mdi">{{ glyph("F0142") }}</span>
        </button>
      </section>
    </template>
    <template v-else-if="title(group)">
      <header class="kset-head">
        <span class="mdi" :style="{ color: GROUP_ICONS[group]?.color }">{{ glyph(GROUP_ICONS[group]?.icon || "F0493") }}</span>
        <h3>{{ title(group) }}</h3>
        <span class="kset-pill" :class="{ off: offline }" data-settings="sync">{{ t(`editor.screen_settings.kachel_settings.${offline ? "offline" : "same"}`) }}</span>
      </header>
      <template v-for="card in cards" :key="card.section">
        <h4 v-if="card.section" class="kset-section">{{ card.section }}</h4>
        <section class="set-card"><SettingLine v-for="row in card.rows" :key="row.id || row.label" :row="row" :disabled="offline" @set="(value: string) => set(row, value)" /></section>
      </template>
      <DevicePanel v-for="extra in GROUP_EXTRAS[group] || []" :key="`${group}-${extra.only}`" :only="extra.only" :keys="extra.keys" />
    </template>
  </div>
</template>

<style scoped>
.all-settings { display: grid; gap: 10px; }
.kset-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.kset-head .mdi { font-size: 24px; }
.kset-head h3 { margin: 0; font-size: 20px; }
.kset-pill { font-size: 12.5px; font-weight: 600; padding: 4px 12px; border-radius: 999px; color: #1c8a57; background: rgba(63, 191, 127, 0.16); }
.kset-pill.off { color: var(--muted); background: var(--surface-2); }
.kset-section { margin: 8px 0 0 4px; font-size: 13px; color: var(--muted); }
.kset-link { display: flex; align-items: center; justify-content: space-between; width: 100%; padding: 12px 0; border: 0; border-top: 1px solid var(--line);
  background: none; color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
.kset-link > span:first-child { display: grid; gap: 2px; }
.kset-link small { color: var(--muted); font-size: 12.5px; }
</style>
