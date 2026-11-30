<script setup lang="ts">
// Kachel Manager: a device's health (F1) and its endurance test before stable (F2), from screen_manager/app/kachel_health.py:
// time since its last start, outages and restarts of the last 7 days (Home Assistant's history), battery, Wi-Fi, version
// and channel. A device on a test version says how long it has run without an outage; from 24 h on "ready for stable",
// only a hint for Philip. Read again every minute while the page is visible.
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useDocumentVisibility } from "@vueuse/core";
import { getJson } from "../api";
import { editorNumber, t } from "../i18n";
import { glyph } from "../model/topbar";
import { useScreenStore } from "../stores/screen";
import { span, type Health } from "./health";

const scr = useScreenStore();
const visible = useDocumentVisibility();
const health = ref<Health | null>(null);
let timer: ReturnType<typeof setInterval> | null = null;

async function load() {
  const screen = scr.currentScreen;
  // Only a Kachel device (its version and board reported, or one without an inbox): an ESP32 screen has no such health.
  if (!screen || screen.virtual || !(screen.kachel || screen.kachel_kind)) { health.value = null; return; }
  try { health.value = await getJson<Health>(`screens/${encodeURIComponent(screen.id)}/kachel/health`); }
  catch { health.value = null; }
}
watch(() => [scr.currentScreen?.id, visible.value], () => {
  if (timer) clearInterval(timer);
  timer = null;
  if (visible.value !== "visible") return;
  load();
  timer = setInterval(load, 60_000);
}, { immediate: true });
onBeforeUnmount(() => { if (timer) clearInterval(timer); });

const outages = computed(() => {
  const h = health.value;
  if (!h || !h.history || h.outages === null) return t("editor.kachel_health.no_history");
  if (!h.outages) return t("editor.kachel_health.no_outages", { days: h.days });
  return t("editor.kachel_health.outages", { count: h.outages, days: h.days, time: span(h.offline) });
});
// Kachel light (an Android app) says what it does not report, and only that: once it reports its battery, the battery row
// shows it and the hint names the Wi-Fi rejoins alone (Frühtest 30.11.: the app shows 62 % on the tablet).
const appHint = computed(() => {
  const h = health.value;
  if (!h?.app) return "";
  const battery = h.battery === null || h.battery === undefined, rejoins = h.rejoins === null || h.rejoins === undefined;
  if (battery && rejoins) return t("editor.kachel_light.health");
  if (rejoins) return t("editor.kachel_light.health_rejoins");
  if (battery) return t("editor.kachel_light.health_battery");
  return "";
});
const endurance = computed(() => {
  const h = health.value;
  if (!h?.test) return "";
  if (h.ready) return t("editor.kachel_health.ready", { hours: editorNumber(Math.floor(h.quiet_hours ?? 0)) });
  if (h.quiet_hours === null) return t("editor.kachel_health.test_unknown");
  return t("editor.kachel_health.quiet", { time: span(h.quiet_hours * 3600), hours: h.ready_hours });
});
</script>

<template>
  <section v-if="health" class="set-card" id="settings-kachel-health">
    <h4><span class="mdi">{{ glyph("F05D1") }}</span>{{ t("editor.kachel_health.title") }}</h4>
    <p v-if="endurance" :class="['kachel-endurance', health.ready ? 'ready' : '']" data-health="endurance">{{ endurance }}</p>
    <p v-if="appHint" class="hint" data-health="app">{{ appHint }}</p>
    <div class="srow" data-health="uptime"><span class="s-label">{{ t("editor.kachel_health.uptime") }}</span>
      <span class="s-status">{{ health.online ? span(health.uptime) : t("editor.kachel_health.offline") }}</span></div>
    <div class="srow" data-health="outages"><span class="s-label">{{ t("editor.kachel_health.outages_label") }}</span>
      <span class="s-status">{{ outages }}</span></div>
    <div v-if="health.restarts !== null" class="srow" data-health="restarts"><span class="s-label">{{ t("editor.kachel_health.restarts_label") }}</span>
      <span class="s-status">{{ editorNumber(health.restarts) }}</span></div>
    <div v-if="health.battery !== null" class="srow" data-health="battery"><span class="s-label">{{ t("editor.kachel_health.battery") }}</span>
      <span class="s-status">{{ editorNumber(Math.round(health.battery)) }} %</span></div>
    <div v-if="health.wifi !== null" class="srow" data-health="wifi"><span class="s-label">{{ t("editor.kachel_health.wifi") }}</span>
      <span class="s-status">{{ editorNumber(Math.round(health.wifi)) }} dBm</span></div>
    <div v-if="health.rejoins !== null && health.rejoins !== undefined" class="srow" data-health="rejoins"><span class="s-label">{{ t("editor.kachel_health.rejoins") }}</span>
      <span class="s-status">{{ editorNumber(health.rejoins) }}</span></div>
    <div v-if="health.version" class="srow" data-health="version"><span class="s-label">{{ t("editor.kachel_health.version") }}</span>
      <span class="s-status">{{ health.version }}{{ health.channel ? ` · ${health.channel}` : "" }}</span></div>
  </section>
</template>

<style scoped>
.kachel-endurance { margin: 4px 0 8px; padding: 8px 12px; border-radius: 12px; background: var(--surface-2); }
.kachel-endurance.ready { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
</style>
