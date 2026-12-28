<script setup lang="ts">
// Kachel Manager: the tablet's own device under Screen settings (screen_manager/app/kachel_device.py): its updates, its
// battery and its screen, the tablet's own entities in Home Assistant, changed through Home Assistant at once. A row the
// tablet does not have is not there, and a card without rows is not drawn. Switches, choices and buttons look as the
// board's extras do (PluginSettings.vue); an update asks before it installs, since the tablet restarts. In the Kachel
// Manager it stands in for Tessera's own setting groups (SettingsTab.vue), whose entities only an ESP32 screen has.
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useDocumentVisibility } from "@vueuse/core";
import { getJson, send } from "../api";
import { editorLanguage, editorNumber, t } from "../i18n";
import { text, type Texts } from "../model/plugins";
import { glyph } from "../model/topbar";
import UiSelect from "../components/ui/UiSelect.vue";
import KachelGroup from "./KachelGroup.vue";
import { BATTERY_READINGS, grouped, SCREEN_GROUPS, UPDATE_MAIN } from "./groups";
import { useConfirm } from "../composables/useConfirm";
import { useUiStore } from "../stores/ui";
import { useScreenStore } from "../stores/screen";

type Row = {
  key: string; entity: string; label: Texts; available: boolean; writable: boolean;
  kind: "update" | "select" | "button" | "switch" | "light" | "flag" | "reading" | "outcome" | "number" | "pin" | null;
  value?: boolean | string | number | null; options?: string[]; unit?: string; only_off?: boolean; locks?: boolean;
  latest?: string | null; at?: string | null; pending?: boolean; installing?: boolean; progress?: number | null; brightness?: number | null;
};
type Section = { section: "updates" | "battery" | "screen" | "pages" | "android"; rows: Row[]; app?: boolean };

// `only` (0.3.31): the Settings tab's topic list shows one section at a time, without this card's own menu; left out, the
// card has its menu as before. It says which sections the tablet has (`sections`), for that list.
// `keys` (AllSettings.vue): only these rows of that section, without a heading of its own.
const props = defineProps<{ only?: string; keys?: string[] }>();
const emit = defineEmits<{ sections: [string[]] }>();
const ui = useUiStore();
const scr = useScreenStore();
const { confirm } = useConfirm();
const visible = useDocumentVisibility();
const sections = ref<Section[]>([]);
let events: EventSource | null = null;

const route = (screenId: string) => `screens/${encodeURIComponent(screenId)}/kachel/device`;
const titles = computed<Record<Section["section"], string>>(() => ({
  updates: t("editor.screen_settings.kachel_device.updates"),
  battery: t("editor.screen_settings.kachel_device.battery"),
  screen: t("editor.screen_settings.kachel_device.screen"),
  pages: t("editor.screen_settings.kachel_device.pages"),
  android: t("editor.screen_settings.kachel_device.android"),
}));

function listen() {
  events?.close(); events = null;
  sections.value = [];
  const screen = scr.currentScreen;
  if (!screen || screen.virtual || visible.value !== "visible" || typeof EventSource === "undefined") return;
  const stream = new EventSource(`api/${route(screen.id)}/events?language=${encodeURIComponent(editorLanguage())}`);
  events = stream;
  stream.onmessage = (event) => { if (events === stream) sections.value = shown(JSON.parse(event.data)); };
  stream.onerror = () => {
    if (events === stream) sections.value = sections.value.map((s) => ({ ...s, rows: s.rows.map((row) => ({ ...row, available: false })) }));
  };
}
// Settings that belong to a topic of the Functions tab are set there (FunctionsPanel.vue, Philip 2026-12-15): not twice.
const IN_FUNCTIONS = ["turn_pages_with", "off_when_the_room_is_empty", "screen_off_when_nobody_is_near"];
const shown = (list: Section[]) => list.map((s) => ({ ...s, rows: s.rows.filter((row) => !IN_FUNCTIONS.includes(row.key) && (!props.keys || props.keys.includes(row.key))) })).filter((s) => s.rows.length);
// Home Assistant pushes every change of the tablet's entities through this stream; a hidden view has none.
watch(() => [scr.currentScreen?.id, visible.value, editorLanguage()], listen, { immediate: true });
onBeforeUnmount(() => { events?.close(); events = null; });

async function set(row: Row, value: boolean | number | string) {
  const screen = scr.currentScreen;
  if (!screen) return;
  const stream = events;
  if (row.kind === "switch" || (row.kind === "light" && typeof value === "boolean")) row.value = value as boolean;
  else if (row.kind === "select") row.value = value as string;
  else if (row.kind === "light") row.brightness = value as number;
  try {
    await send(route(screen.id), "POST", { entity: row.entity, value });
  } catch (error: any) {
    ui.toast(error.message);
    // A refused change may bring no state event: read once to undo what was shown.
    try { const data = await getJson<Section[]>(route(screen.id)); if (events === stream) sections.value = shown(data); }
    catch { /* The stream brings the values back when the connection returns. */ }
  }
}
// Kachel Manager: the one PIN of the settings lock and the Android mode (kachel_device.set_pin). Typed twice, sent once,
// never shown or kept: the fields are emptied whatever the answer.
const pinOpen = ref(false);
const pinNew = ref("");
const pinAgain = ref("");
const pinBusy = ref(false);
const pinOk = computed(() => /^[0-9]{4,8}$/.test(pinNew.value) && pinNew.value === pinAgain.value);
const pinMismatch = computed(() => pinAgain.value.length >= 4 && pinNew.value !== pinAgain.value);
watch(() => scr.currentScreen?.id, () => { pinOpen.value = false; pinNew.value = ""; pinAgain.value = ""; });
async function sendPin(row: Row, pin: string) {
  const screen = scr.currentScreen;
  if (!screen) return;
  if (!pin && !await confirm(t("editor.screen_settings.kachel_device.pin.confirm_clear"), { confirm: t("editor.screen_settings.kachel_device.pin.clear") })) return;
  pinBusy.value = true;
  try {
    const answer = await send<{ ok: boolean; pin_set: boolean | null }>(`${route(screen.id)}/pin`, "POST", { pin });
    if (typeof answer.pin_set === "boolean") row.value = answer.pin_set;
    ui.toast(t(pin ? "editor.screen_settings.kachel_device.pin.saved" : "editor.screen_settings.kachel_device.pin.cleared"));
    pinOpen.value = false;
  } catch (error: any) { ui.toast(error.message); }
  finally { pinBusy.value = false; pinNew.value = ""; pinAgain.value = ""; }
}
// Android return (0 = never): the usual times, and the tablet's own value when it is another one.
function returnChoices(row: Row): [string, string][] {
  const times = [0, 1, 5, 10, 15, 30, 60, 120, 240];
  const now = typeof row.value === "number" ? Math.round(row.value) : null;
  if (now !== null && !times.includes(now)) times.push(now);
  return times.sort((a, b) => a - b).map((m) => [String(m), m === 0 ? t("editor.screen_settings.kachel_device.never")
    : t("editor.screen_settings.kachel_device.minutes", { value: editorNumber(m) })]);
}
const kioskWord = (row: Row) => typeof row.value === "string" && ["kachel", "android", "pause", "off"].includes(row.value)
  ? t(`editor.screen_settings.kachel_device.kiosk.${row.value}`) : reading(row);
async function install(row: Row) {
  const name = scr.currentScreen?.name || "";
  const version = row.latest || "";
  if (!await confirm(t("editor.screen_settings.kachel_device.confirm_install", { version, name }),
    { confirm: t("editor.screen_settings.kachel_device.install") })) return;
  await set(row, "install");
}
function brighter(row: Row, by: number) {
  const next = Math.min(100, Math.max(10, Math.round(((row.brightness ?? 50) + by) / 10) * 10));
  if (next !== row.brightness) set(row, next);
}
const choices = (row: Row) => (row.options || []).map((option) => [option, option] as [string, string]);
const flag = (value: Row["value"]) => value === null || value === undefined ? "–"
  : value ? t("editor.screen_settings.kachel_device.yes") : t("editor.screen_settings.kachel_device.no");
// The last update's outcome and when it came, in the editor's language: "Installed · 19.11., 21:05".
function outcome(row: Row) {
  if (typeof row.value !== "string") return "–";
  const word = t(`editor.screen_settings.kachel_device.outcome.${row.value}`);
  const at = row.at ? new Date(row.at) : null;
  return at && !isNaN(at.getTime())
    ? `${word} · ${at.toLocaleString(editorLanguage(), { day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit" })}` : word;
}
// The menu (the redesign, 2026-11-20): one card per section as the tablet's own settings show them (kachel-zentrale
// design/einstellungen.png), a symbol in a circle, what is in it and how it stands now; a tap opens its rows.
const open = ref<Section["section"] | null>(null);
watch(() => scr.currentScreen?.id, () => { open.value = null; });
const opened = computed(() => sections.value.find((s) => s.section === (props.only !== undefined ? props.only : open.value)) || null);
const MENU: Record<Section["section"], { icon: string; tint: string }> = {
  screen: { icon: "F00DF", tint: "amber" }, pages: { icon: "F056E", tint: "blue" },
  updates: { icon: "F06B0", tint: "teal" }, battery: { icon: "F0084", tint: "green" }, android: { icon: "F0032", tint: "green" },
};
const about = computed<Record<Section["section"], string>>(() => ({
  screen: t("editor.screen_settings.kachel_device.menu.about.screen"), pages: t("editor.screen_settings.kachel_device.menu.about.pages"),
  updates: t("editor.screen_settings.kachel_device.menu.about.updates"), battery: t("editor.screen_settings.kachel_device.menu.about.battery"),
  android: t("editor.screen_settings.kachel_device.menu.about.android"),
}));
const ORDER: Section["section"][] = ["screen", "pages", "updates", "battery", "android"];
const menu = computed(() => ORDER.map((key) => sections.value.find((s) => s.section === key)).filter((s): s is Section => Boolean(s)));
watch(() => menu.value.map((s) => s.section).join(","), () => emit("sections", menu.value.map((s) => s.section)), { immediate: true });
// 0.3.31 (Philip 2026-12-16): a long section in groups. The screen's 17 rows in four (light, night, look, lock), the
// updates' details under one group, the battery's readings said in one line above its switches.
type Block = { group: string; rows: Row[]; open?: boolean };
function blocks(section: Section): Block[] {
  if (section.section === "screen") return grouped(section.rows, SCREEN_GROUPS).map((g, i) => ({ ...g, open: i === 0 || Boolean(props.keys) }));
  if (section.section === "updates") {
    const main = section.rows.filter((row) => UPDATE_MAIN.includes(row.key));
    const rest = section.rows.filter((row) => !UPDATE_MAIN.includes(row.key));
    return [{ group: "", rows: main }, ...(rest.length ? [{ group: "details", rows: rest }] : [])];
  }
  if (section.section === "battery") return [{ group: "", rows: section.rows.filter((row) => !BATTERY_READINGS.includes(row.key)) }];
  return [{ group: "", rows: section.rows }];
}
function batteryLine(section: Section) {
  return section.rows.filter((row) => BATTERY_READINGS.includes(row.key) && row.value !== null && row.value !== undefined)
    .map((row) => `${text(row.label)}: ${row.kind === "flag" ? flag(row.value) : reading(row)}`).join(" · ");
}
const rowOf = (section: Section, key: string) => section.rows.find((row) => row.key === key);
function standing(section: Section) {
  if (section.section === "screen") {
    const light = rowOf(section, "screen");
    return light && light.brightness !== null && light.brightness !== undefined && light.value ? t("editor.screen_settings.kachel_device.menu.brightness", { value: editorNumber(light.brightness) })
      : light && light.value === false ? t("editor.screen_settings.kachel_device.menu.off") : "";
  }
  if (section.section === "pages") { const start = rowOf(section, "start_page"); return start?.value ? t("editor.screen_settings.kachel_device.menu.start", { page: String(start.value) }) : ""; }
  if (section.section === "updates") {
    const fw = rowOf(section, "firmware");
    return fw?.pending && fw.latest ? t("editor.screen_settings.kachel_device.menu.offered", { version: fw.latest }) : fw?.value ? t("editor.screen_settings.kachel_device.menu.version", { version: String(fw.value) }) : "";
  }
  if (section.section === "android") { const kiosk = rowOf(section, "kiosk"); return kiosk?.value ? kioskWord(kiosk) : ""; }
  const level = rowOf(section, "battery_level"), charging = rowOf(section, "battery_charging");
  return level?.value ? `${reading(level)}${charging?.value ? ` · ${t("editor.screen_settings.kachel_device.menu.charging")}` : ""}` : "";
}
const reading = (row: Row) => row.value === null || row.value === undefined ? "–"
  : `${/^-?\d+(\.\d+)?$/.test(String(row.value)) ? editorNumber(Number(row.value)) : row.value}${row.unit ? ` ${row.unit}` : ""}`;
</script>

<template>
  <section v-if="sections.length && (props.only === undefined || opened)" class="set-card" id="settings-kachel-device">
    <h4 v-if="!(props.keys && props.only === 'screen')"><span class="mdi">{{ glyph(props.only ? MENU[props.only as Section["section"]]?.icon || "F0493" : "F0493") }}</span>{{ props.only ? titles[props.only as Section["section"]] : t("editor.screen_settings.kachel_device.title") }}</h4>
    <p v-if="props.only === undefined" class="hint">{{ t("editor.screen_settings.kachel_device.note") }}</p>
    <div v-if="!opened && props.only === undefined" class="kachel-menu">
      <button v-for="section in menu" :key="section.section" type="button" class="kachel-menu-card" :data-menu="section.section" @click="open = section.section">
        <span class="kachel-circle" :class="MENU[section.section].tint"><span class="mdi">{{ glyph(MENU[section.section].icon) }}</span></span>
        <span class="kachel-menu-text">
          <b>{{ titles[section.section] }}</b>
          <small>{{ about[section.section] }}</small>
          <em v-if="standing(section)" :class="MENU[section.section].tint">{{ standing(section) }}</em>
        </span>
        <span class="mdi kachel-menu-go">{{ glyph("F0142") }}</span>
      </button>
    </div>
    <div v-for="section in opened ? [opened] : []" :key="section.section" class="plugin-settings kachel-device" :data-section="section.section">
      <h5 v-if="props.only === undefined" class="kachel-back-row"><button type="button" class="kachel-back" :aria-label="t('editor.screen_settings.kachel_device.menu.back')" @click="open = null"><span class="mdi">{{ glyph("F004D") }}</span></button>{{ titles[section.section] }}</h5>
      <!-- Kachel Manager: Kachel light updates as an app (kachel_board.APP_BOARDS): a new APK, no slot, no channel. -->
      <p v-if="section.app" class="hint" data-device="app">{{ t("editor.kachel_light.update") }}</p>
      <p v-if="section.section === 'battery' && batteryLine(section)" class="hint" data-device="battery-line">{{ batteryLine(section) }}</p>
      <component :is="block.group ? KachelGroup : 'div'" v-for="block in blocks(section)" :key="block.group || 'main'" :id="`device-${block.group || 'main'}`"
        :title="block.group ? t(`editor.screen_settings.kachel_device.groups.${block.group}`) : undefined" :open="block.open" :data-block="block.group || 'main'">
      <div v-for="row in block.rows" :key="row.key" class="srow" :class="{ inactive: !row.available, 'kachel-pin-row': row.kind === 'pin' }" :data-setting="row.key"
        :title="row.available ? '' : t('editor.screen_settings.unavailable')">
        <span class="s-label">{{ text(row.label) }}</span>
        <div class="s-control">
          <template v-if="row.kind === 'update'">
            <span class="s-status">{{ row.value || "–" }}</span>
            <span v-if="row.installing" class="s-status" aria-live="polite">{{ t("editor.screen_settings.kachel_device.installing") }}{{ row.progress !== null && row.progress !== undefined ? ` ${editorNumber(row.progress)} %` : "" }}</span>
            <template v-else-if="row.pending && row.latest">
              <span class="s-status">{{ t("editor.screen_settings.kachel_device.offered", { version: row.latest }) }}</span>
              <button type="button" class="btn primary mini" :disabled="!row.available" @click="install(row)">{{ t("editor.screen_settings.kachel_device.install") }}</button>
            </template>
            <span v-else class="s-status">{{ t("editor.screen_settings.kachel_device.up_to_date") }}</span>
          </template>
          <!-- Kachel Manager: Android mode is only ended from here (F4): "Back to Kachel" while it is on. -->
          <template v-else-if="row.kind === 'switch' && row.only_off">
            <span class="s-status">{{ flag(row.value) }}</span>
            <button v-if="row.value" type="button" class="btn primary mini" :disabled="!row.available" data-android="back" @click="set(row, false)">
              {{ t("editor.screen_settings.kachel_device.back_to_kachel") }}</button>
          </template>
          <UiSelect v-else-if="row.kind === 'number' && row.key === 'android_minutes'" :id="`kachel-device-${row.key}`"
            :model-value="row.value === null || row.value === undefined ? '' : String(Math.round(Number(row.value)))" :options="returnChoices(row)"
            :disabled="!row.available" @update:model-value="(value: string) => set(row, Number(value))" />
          <template v-else-if="row.kind === 'pin'">
            <span class="s-status" data-pin="state">{{ row.value === true ? t("editor.screen_settings.kachel_device.pin.set")
              : row.value === false ? t("editor.screen_settings.kachel_device.pin.not_set") : "–" }}</span>
            <button v-if="!pinOpen" type="button" class="btn quiet mini" data-pin="open" :disabled="!row.available" @click="pinOpen = true">
              {{ t("editor.screen_settings.kachel_device.pin.change") }}</button>
          </template>
          <button v-else-if="row.kind === 'switch' && row.writable" type="button" class="switch" role="switch" :aria-checked="row.value ? 'true' : 'false'"
            :disabled="!row.available" :aria-label="text(row.label)" @click="set(row, !row.value)"></button>
          <template v-else-if="row.kind === 'select'">
            <div v-if="(row.options || []).length <= 5" class="seg" role="group" :aria-label="text(row.label)">
              <button v-for="option in row.options" :key="option" type="button" :aria-pressed="row.value === option ? 'true' : 'false'" :disabled="!row.available" @click="set(row, option)">{{ option }}</button>
            </div>
            <UiSelect v-else :id="`kachel-device-${row.key}`" :model-value="String(row.value ?? '')" :options="choices(row)" :disabled="!row.available"
              @update:model-value="(value: string) => set(row, value)" />
          </template>
          <button v-else-if="row.kind === 'button'" type="button" class="btn quiet mini" :disabled="!row.available" @click="set(row, true)">{{ text(row.label) }}</button>
          <template v-else-if="row.kind === 'light'">
            <div class="step">
              <button type="button" :aria-label="t('editor.screen_settings.lower', { name: t('editor.screen_settings.kachel_device.brightness') })"
                :disabled="!row.available || !row.value || (row.brightness ?? 0) <= 10" @click="brighter(row, -10)"><span class="mdi">{{ glyph("F0374") }}</span></button>
              <output>{{ row.brightness === null || row.brightness === undefined ? "–" : `${editorNumber(row.brightness)} %` }}</output>
              <button type="button" :aria-label="t('editor.screen_settings.higher', { name: t('editor.screen_settings.kachel_device.brightness') })"
                :disabled="!row.available || !row.value || (row.brightness ?? 100) >= 100" @click="brighter(row, 10)"><span class="mdi">{{ glyph("F0415") }}</span></button>
            </div>
            <button type="button" class="switch" role="switch" :aria-checked="row.value ? 'true' : 'false'" :disabled="!row.available"
              :aria-label="text(row.label)" @click="set(row, !row.value)"></button>
          </template>
          <span v-else-if="row.kind === 'outcome'" class="s-status">{{ outcome(row) }}</span>
          <span v-else-if="row.key === 'kiosk'" class="s-status">{{ kioskWord(row) }}</span>
          <span v-else-if="row.kind === 'flag' || row.kind === 'switch'" class="s-status">{{ flag(row.value) }}</span>
          <span v-else class="s-status">{{ reading(row) }}</span>
        </div>
        <form v-if="row.kind === 'pin' && pinOpen" class="kachel-pin" data-pin="form" autocomplete="off" @submit.prevent="pinOk && sendPin(row, pinNew)">
          <p class="hint">{{ t("editor.screen_settings.kachel_device.pin.hint") }}</p>
          <p v-if="row.locks" class="hint warn" data-pin="locks">{{ t("editor.screen_settings.kachel_device.pin.locks") }}</p>
          <input v-model="pinNew" class="input" type="password" inputmode="numeric" maxlength="8" autocomplete="new-password" data-pin="new"
            :placeholder="t('editor.screen_settings.kachel_device.pin.new')" :aria-label="t('editor.screen_settings.kachel_device.pin.new')" />
          <input v-model="pinAgain" class="input" type="password" inputmode="numeric" maxlength="8" autocomplete="new-password" data-pin="again"
            :placeholder="t('editor.screen_settings.kachel_device.pin.again')" :aria-label="t('editor.screen_settings.kachel_device.pin.again')" />
          <p v-if="pinMismatch" class="hint warn" data-pin="mismatch">{{ t("editor.screen_settings.kachel_device.pin.mismatch") }}</p>
          <div class="kachel-pin-bar">
            <button v-if="row.value === true" type="button" class="btn quiet mini" data-pin="clear" :disabled="pinBusy" @click="sendPin(row, '')">
              {{ t("editor.screen_settings.kachel_device.pin.clear") }}</button>
            <button type="button" class="btn quiet mini" @click="pinOpen = false; pinNew = ''; pinAgain = ''">{{ t("editor.screen_settings.kachel_device.pin.cancel") }}</button>
            <button type="submit" class="btn primary mini" data-pin="apply" :disabled="!pinOk || pinBusy">{{ t("editor.screen_settings.kachel_device.pin.apply") }}</button>
          </div>
        </form>
      </div>
      </component>
    </div>
  </section>
</template>

<style scoped>
/* The version and its word beside it ("0.0.9 · Aktuell") need room between them, as the buttons beside a choice do. */
.kachel-device .s-status + .s-status, .kachel-device .s-status + .btn { margin-left: 8px; }
.kachel-pin-row { flex-wrap: wrap; }
.kachel-pin { display: grid; gap: 8px; flex-basis: 100%; max-width: 360px; margin: 4px 0 0 auto; }
.kachel-pin-bar { display: flex; gap: 8px; justify-content: flex-end; }
</style>

<style scoped>
.kachel-menu { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 12px; padding: 6px 0 4px; }
.kachel-menu-card { display: flex; align-items: center; gap: 14px; padding: 14px 16px; border-radius: 16px; background: var(--surface-2);
  border: 1px solid var(--line); text-align: left; color: var(--ink); }
.kachel-menu-card:hover { border-color: var(--line-strong); }
.kachel-circle { width: 44px; height: 44px; border-radius: 50%; display: grid; place-items: center; font-size: 22px; flex: none; }
.kachel-menu-text { display: grid; min-width: 0; flex: 1; }
.kachel-menu-text b { font-size: 15px; }
.kachel-menu-text small { color: var(--muted); font-size: 12px; }
.kachel-menu-text em { font-style: normal; font-size: 12.5px; }
.kachel-menu-go { color: var(--muted); font-size: 20px; }
.amber { color: #d8941c; } .kachel-circle.amber { background: rgba(224, 160, 58, 0.16); }
.blue { color: #4f86f0; } .kachel-circle.blue { background: rgba(80, 140, 255, 0.16); }
.teal { color: var(--accent); } .kachel-circle.teal { background: var(--accent-soft); }
.green { color: #2fa86c; } .kachel-circle.green { background: rgba(63, 191, 127, 0.16); }
.kachel-back-row { display: flex; align-items: center; gap: 10px; }
.kachel-back { width: 32px; height: 32px; border-radius: 50%; background: var(--surface-2); display: grid; place-items: center; font-size: 18px; color: var(--ink); }
</style>
