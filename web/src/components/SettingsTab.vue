<script setup lang="ts">
// Screen settings: the same groups and rows as the settings page on the screen itself. Every change applies at
// once, like on the screen; no Save needed.
import { computed, nextTick, ref, watch } from "vue";
import { usePressRepeat } from "../composables/usePressRepeat";
import { t } from "../i18n";
import { glyph } from "../model/topbar";
import FeedbackPanel from "./FeedbackPanel.vue";
import GridSettings from "./GridSettings.vue";
import ScreensaverCard from "./ScreensaverCard.vue";
import Icon from "./ui/Icon.vue";
import PluginSettings from "./PluginSettings.vue";
// Kachel Manager: the tablet's own device (screen_manager/app/kachel_device.py).
import KachelDevicePanel from "../kachel/DevicePanel.vue";
// Kachel Manager: every setting of the device as its own menu has it, with the search (screen_manager/app/kachel_settings.py).
import KachelAllSettings from "../kachel/AllSettings.vue";
import { GROUP_ICONS, type SettingsReport } from "../kachel/allSettings";
import KachelHealthCard from "../kachel/HealthCard.vue";
import KachelIssueCard from "../kachel/IssueCard.vue";
import { text } from "../model/plugins";
import { choiceText, SETTING_GROUPS, settingLabel, steppedSetting, type SettingRow } from "../model/settings";
import { useSettingsStore } from "../stores/settings";
import { usePluginsStore } from "../stores/plugins";
import { useScreenStore } from "../stores/screen";
import { pageReachWarning } from "../editor/pages";
import { useUiStore } from "../stores/ui";
import { useScreenIconsStore } from "../stores/screenIcons";
import { useInventoryStore } from "../stores/inventory";

const settings = useSettingsStore();
const plugins = usePluginsStore();
const scr = useScreenStore();
const ui = useUiStore();
const screenIcons = useScreenIconsStore();
// Kachel Manager: whether Tessera's own groups have a screen to belong to (editor_features.esp_screens).
const inv = useInventoryStore();

const view = computed(() => settings.settingsView());
// The plugins this screen runs that have settings: those are in each plugin's details on the Plugins tab (docs/PLUGINS.md).
// The settings the screen's board lists (boards.yaml `settings`, in its shape's catalog): its Extras card.
const boardExtras = computed(() => Boolean(scr.currentScreen?.shape?.catalog?.settings?.length));
const pluginsWithSettings = computed(() => {
  const screen = scr.currentScreen;
  if (!screen || screen.virtual) return [];
  return [...plugins.index.filter((plugin) => plugins.installedOn(screen, plugin.id)), ...plugins.testsOn(screen)]
    .filter((plugin, i, all) => all.findIndex((other) => other.id === plugin.id) === i)
    .filter((plugin) => plugin.settings?.length || (plugin.inputs || []).length || (plugin.parts || []).length);
});
// A plugin's details on the screen's Plugins tab, opened from here, where its settings used to be.
function openPlugin(id: string) {
  plugins.focus = id;
  ui.tab = "plugins";
}
// The choices of a row: the rotation offers the angles this screen's glass allows (the manager says which, app
// 0.2.94); an add-on from before said nothing, and then the four of the Guition stand.
const optionsOf = (row: SettingRow) => (row.key === "rotation" && view.value?.rotations?.length ? view.value.rotations : row.options!);
const values = computed(() => settings.settingValues());
const offline = computed(() => view.value?.owner === "screen" && !scr.currentScreen?.online);
// A screen whose backlight is lit or dark has no percentage for standby and night: the manager names those keys
// and they are drawn as the switch the screen draws (app 0.2.105). The row stays the number it is - one number
// underneath either way, 0 or 100 - only its control changes.
const asSwitch = (row: SettingRow) => Boolean(view.value?.switches?.includes(row.key));
const isSwitch = (row: SettingRow) => row.kind === "toggle" || asSwitch(row);
const groups = computed(() => SETTING_GROUPS.map((group) => ({ ...group, rows: (group.rows as readonly SettingRow[]).filter((row) => view.value?.keys.includes(row.key)) })).filter((g) => g.rows.length));
// What one tap on a switch writes: a plain switch flips true/false, a brightness drawn as a switch writes 0 or 100.
const flip = (row: SettingRow) => (asSwitch(row) ? (Number(values.value[row.key]) > 0 ? 0 : 100) : !values.value[row.key]);
// Page buttons and swiping off: the pages that only Go to page tiles could reach, and don't.
const reachWarning = computed(() => pageReachWarning());
const unavailable = (row: SettingRow) => offline.value || Boolean(view.value?.unavailable.includes(row.key));
const needs = (row: SettingRow) => (row.needs ? Boolean(values.value[row.needs]) : true);
const status = computed(() => offline.value
  ? t("editor.screen_settings.status.offline")
  : settings.settingPending
    ? t("editor.common.saving")
    : view.value?.owner === "screen"
      ? t("editor.screen_settings.status.screen")
      : t("editor.screen_settings.status.app"));
const stepDisabled = (row: SettingRow, direction: number) => {
  const value = values.value[row.key];
  if (unavailable(row) || !needs(row) || value === null || value === undefined) return true;
  return row.kind !== "moment" && steppedSetting(row, value, direction, false, values.value) === value;
};
// A key held down steps again and again, faster after five steps, like the -/+ keys on the screen.
const hold = usePressRepeat({ delay: 450, interval: 180 });
function step(row: SettingRow, direction: number, held: boolean) {
  const v = settings.settingValues();
  const next = steppedSetting(row, v[row.key], direction, held, v);
  if (next !== v[row.key]) settings.setSetting(row.key, next, 600);
}
const down = (e: PointerEvent, row: SettingRow, direction: number) => hold.down(e, (repeats) => step(row, direction, repeats > 5));
const up = () => hold.up();
function click(e: MouseEvent, row: SettingRow, direction: number) {
  if (!hold.click(e)) step(row, direction, false);
}
// A setting ⌘K found: its row comes into sight, takes the focus on its control and is marked for a moment.
const marked = ref<string | null>(null);
let unmark = 0;
watch(() => settings.spotlight, async (key) => {
  if (!key) return;
  settings.spotlight = null;
  await nextTick();
  const row = document.querySelector<HTMLElement>(`[data-setting="${key}"]`);
  if (!row) return;
  row.scrollIntoView?.({ block: "center", behavior: matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  row.querySelector<HTMLElement>(`#setting-${key}, button:not(:disabled)`)?.focus({ preventScroll: true });
  marked.value = key;
  clearTimeout(unmark);
  unmark = window.setTimeout(() => { marked.value = null; }, 1600);
}, { immediate: true });
// Calibrate touch (app 0.2.117): the screen has to be there to show the crosses, whoever owns its settings.
const calibrateReady = computed(() => Boolean(scr.currentScreen?.online));
const startCalibration = () => scr.currentScreen && scr.calibrateTouch(scr.currentScreen);
// Kachel Manager 0.3.31 (Philip 2026-12-16, "work more with groups and sub-menus"): a Kachel tablet's settings as a list of
// topics at the left, one shown at a time; the ESP32 screens keep Tessera's grid of cards.
const kachelNav = computed(() => !inv.espScreens && Boolean(scr.currentScreen?.kachel || scr.currentScreen?.kachel_kind) && !scr.currentScreen?.virtual);
const deviceSections = ref<string[]>([]);
const settingsTopic = ref("");
// A device that says its own settings: its categories stand in place of the Device page's sections, whose rows they hold.
const report = ref<SettingsReport | null>(null);
const query = ref("");
const groupTopics = computed(() => (report.value?.groups || []).map((g) => `own-${g.id}`));
const ownGroup = computed(() => (shownTopic.value?.startsWith("own-") ? shownTopic.value.slice(4) : ""));
const searching = computed(() => Boolean(report.value && query.value.trim()));
const topicName = (topic: string) => topic.startsWith("own-") ? report.value?.groups.find((g) => `own-${g.id}` === topic)?.label || ""
  : t(`editor.screen_settings.kachel_device.nav.${topic}`);
const topicIcon = (topic: string) => (topic.startsWith("own-") ? GROUP_ICONS[topic.slice(4)]?.icon : SETTINGS_ICONS[topic]) || "F0493";
const topicColor = (topic: string) => (topic.startsWith("own-") ? GROUP_ICONS[topic.slice(4)]?.color : undefined);
// On a phone the list comes first and gives way to what was chosen, with a way back.
const picked = ref(false);
function openTopic(topic: string) { settingsTopic.value = topic; query.value = ""; picked.value = true; }
watch(() => scr.currentScreen?.id, () => { settingsTopic.value = ""; deviceSections.value = []; query.value = ""; picked.value = false; });
const settingsTopics = computed(() => [...(report.value ? groupTopics.value : deviceSections.value), "grid", "health", ...(screenIcons.view ? ["icons"] : []), "issue"]);
const shownTopic = computed(() => settingsTopics.value.includes(settingsTopic.value) ? settingsTopic.value : settingsTopics.value[0]);
const showing = (topic: string) => !kachelNav.value || (shownTopic.value === topic && !searching.value);
const SETTINGS_ICONS: Record<string, string> = { screen: "F00DF", pages: "F056E", updates: "F06B0", battery: "F0084", android: "F0032",
  grid: "F0570", health: "F05F6", icons: "F0832", issue: "F02D7" };
</script>

<template>
  <div class="settings" id="general-settings" :class="{ offline, 'kachel-settings': kachelNav, own: kachelNav && report, picked: picked || searching }">
    <!-- Kachel Manager 0.3.31: the topics of a Kachel tablet's settings. -->
    <nav v-if="kachelNav" class="kachel-settings-nav" role="tablist">
      <label v-if="report" class="kachel-settings-search">
        <span class="mdi" aria-hidden="true">{{ glyph("F0349") }}</span>
        <input v-model="query" type="search" autocomplete="off" :placeholder="t('editor.screen_settings.kachel_settings.search')"
          :aria-label="t('editor.screen_settings.kachel_settings.search')" @keydown.esc="query = ''" />
      </label>
      <button v-if="report" type="button" class="kachel-settings-topic back" @click="picked = false; query = ''">
        <span class="mdi">{{ glyph("F004D") }}</span>{{ t("editor.screen_settings.kachel_settings.back") }}
      </button>
      <button v-for="topic in settingsTopics" :key="topic" type="button" role="tab" class="kachel-settings-topic" :data-settings-topic="topic"
        :aria-selected="shownTopic === topic && !searching" :class="{ on: shownTopic === topic && !searching, first: report && topic === 'grid' }" @click="openTopic(topic)">
        <span class="mdi" :style="{ color: topicColor(topic) }">{{ glyph(topicIcon(topic)) }}</span>{{ topicName(topic) }}
      </button>
    </nav>
    <div class="kachel-settings-main">
    <span v-if="!scr.currentScreen?.virtual && !report" class="status" id="settings-status" role="status">{{ status }}</span>
    <div class="set-grid" id="settings-groups">
      <!-- The grid of the pages (GridSettings): a change of the draft, sent with the next save, so it is here also while
           the screen is offline, and the only card of a preview screen. -->
      <GridSettings v-show="showing('grid')" />
      <template v-if="view && !scr.currentScreen?.virtual">
      <template v-for="group in groups" :key="group.group">
      <!-- Kachel Manager: Tessera's groups need an ESP32 screen's entities; a Kachel tablet's are under Device. -->
      <section v-if="inv.espScreens" class="set-card">
        <h4><span class="mdi">{{ glyph(group.icon) }}</span>{{ t(`editor.screen_settings.groups.${group.group}`) }}</h4>
        <div v-for="row in group.rows" :key="row.key" class="srow" :class="[`setting-${isSwitch(row) ? 'toggle' : row.kind}`, { inactive: !needs(row) || unavailable(row), spotlit: marked === row.key }]" :data-setting="row.key"
          :title="unavailable(row) && !offline ? t('editor.screen_settings.unavailable') : ''"
          @click="isSwitch(row) && ($event.target as HTMLElement).closest('.srow') === $event.currentTarget && !($event.target as HTMLElement).closest('button') && !unavailable(row) && settings.setSetting(row.key, flip(row), 150)">
          <span class="s-label" :id="`setting-label-${row.key}`">{{ settingLabel(row) }}</span>
          <div class="s-control">
            <button v-if="isSwitch(row)" type="button" class="switch" :class="{ unknown: values[row.key] === null || values[row.key] === undefined }" role="switch"
              :id="`setting-${row.key}`" :aria-checked="Boolean(values[row.key]) ? 'true' : 'false'" :aria-labelledby="`setting-label-${row.key}`"
              :disabled="unavailable(row)" @click.stop="settings.setSetting(row.key, flip(row), 150)"></button>
            <div v-else-if="row.kind === 'choice'" class="seg" role="group" :aria-labelledby="`setting-label-${row.key}`">
              <button v-for="value in optionsOf(row)" :key="String(value)" type="button" :aria-pressed="values[row.key] === value ? 'true' : 'false'" :disabled="unavailable(row)" @click="settings.setSetting(row.key, value, 150)">{{ choiceText(row, value) }}</button>
            </div>
            <div v-else class="step">
              <button type="button" :aria-label="t('editor.screen_settings.lower', { name: settingLabel(row) })" :disabled="stepDisabled(row, -1)" @pointerdown="down($event, row, -1)" @pointerup="up" @pointercancel="up" @pointerleave="up" @click="click($event, row, -1)"><span class="mdi">{{ glyph("F0374") }}</span></button>
              <output :id="`setting-${row.key}`" :aria-labelledby="`setting-label-${row.key}`">{{ settings.settingText(row, values) }}</output>
              <button type="button" :aria-label="t('editor.screen_settings.higher', { name: settingLabel(row) })" :disabled="stepDisabled(row, 1)" @pointerdown="down($event, row, 1)" @pointerup="up" @pointercancel="up" @pointerleave="up" @click="click($event, row, 1)"><span class="mdi">{{ glyph("F0415") }}</span></button>
            </div>
          </div>
        </div>
        <p v-if="reachWarning && group.rows.some((row) => row.key === 'page_buttons')" class="hint warn" id="settings-page-reach">{{ reachWarning }}</p>
      </section>
      <!-- The screensaver (app 0.4.48) goes with standby, so it stands right after the group that turns standby on. -->
      <ScreensaverCard v-if="group.group === 'brightness'" />
      </template>
      <!-- Kachel Manager: the tablet's updates, battery and screen (kachel/DevicePanel.vue). -->
      <KachelAllSettings v-if="kachelNav" :group="ownGroup" :query="query" @report="(value: SettingsReport | null) => report = value" @open="(group: string) => openTopic(`own-${group}`)" />
      <KachelDevicePanel v-if="!report" :only="kachelNav ? (deviceSections.includes(shownTopic) ? shownTopic : '') : undefined" @sections="(list: string[]) => deviceSections = list" />
      <!-- Kachel Manager: the device's health and endurance test (kachel/HealthCard.vue, F1/F2). -->
      <KachelHealthCard v-show="showing('health')" />
      <!-- Kachel Manager: which notices this device gets moved to Functions → Notices (layout v2a, 0.3.25): Device holds only the tablet. -->
      <!-- The board's extras (docs/SETTINGS.md, "A board's own settings"): what only this board has, the same switches as
           on the screen's own settings page under Extras and in Home Assistant. -->
      <section v-if="boardExtras" v-show="showing('grid')" class="set-card" id="settings-extras">
        <h4><span class="mdi">{{ glyph("F0493") }}</span>{{ t("editor.screen_settings.extras.title") }}</h4>
        <p class="hint">{{ t("editor.screen_settings.extras.note") }}</p>
        <PluginSettings extras />
      </section>
      <!-- This screen: the group the screen's own page keeps its actions in. Only what this screen can do shows up,
           so a capacitive panel has no card here at all. -->
      <!-- The plugins' own settings (docs/PLUGINS.md) are in each plugin's details on the Plugins tab; this says where. -->
      <section v-if="pluginsWithSettings.length" v-show="showing('grid')" class="set-card" id="settings-plugins">
        <h4><span class="mdi">{{ glyph("F0A66") }}</span>{{ t("editor.screen_settings.plugins.title") }}</h4>
        <p class="hint">{{ t("editor.screen_settings.plugins.note") }}</p>
        <div class="s-action plugin-links">
          <button v-for="plugin in pluginsWithSettings" :key="plugin.id" type="button" class="btn quiet" :data-plugin="plugin.id" @click="openPlugin(plugin.id)">
            {{ text(plugin.name) }}<Icon name="arrow-right" />
          </button>
        </div>
      </section>
      <!-- The icons a screen takes on top of the fixed set (ScreenIconsPanel); a board with 4 MB of flash has no room for them. -->
      <section v-if="screenIcons.view && scr.currentScreen && !scr.currentScreen.virtual" v-show="showing('icons')" class="set-card" id="settings-icons">
        <h4><span class="mdi">{{ glyph("F0832") }}</span>{{ t("editor.screen_icons.card_title") }}</h4>
        <template v-if="screenIcons.view.room">
          <p class="hint">{{ t("editor.screen_icons.card_hint", { room: screenIcons.view.room }) }}</p>
          <p v-if="screenIcons.view.chosen.length" class="hint">{{ t("editor.screen_icons.card_count", { n: screenIcons.view.chosen.length }) }}<template v-if="screenIcons.view.waiting.length"> · {{ t("editor.screen_icons.card_waiting", { n: screenIcons.view.waiting.length }) }}</template></p>
          <div class="s-action">
            <button type="button" class="btn quiet" id="setting-icons" @click="ui.openIcons(scr.currentScreen!.id)">{{ t("editor.screen_icons.card_button") }}<Icon name="arrow-right" /></button>
          </div>
        </template>
        <p v-else class="hint">{{ t("editor.screen_icons.card_no_room") }}</p>
      </section>
      <section v-if="view.calibrate" v-show="showing('grid')" class="set-card" id="settings-this-screen">
        <h4><span class="mdi">{{ glyph("F02FD") }}</span>{{ t("editor.screen_settings.groups.this_screen") }}</h4>
        <div class="s-action">
          <button type="button" class="btn quiet" id="setting-calibrate" :disabled="!calibrateReady" @click="startCalibration()">
            <span class="mdi">{{ glyph("F01A3") }}</span>{{ t("editor.screen_settings.actions.calibrate.button") }}
          </button>
        </div>
        <p class="hint">{{ t("editor.screen_settings.actions.calibrate.hint") }}</p>
      </section>
      </template>
    </div>
    <!-- Does it work as you expect (app 0.3.10): always here, also for a screen that is offline or never got its tiles. -->
    <div v-if="scr.currentScreen && (scr.currentScreen.feedback?.available || !scr.currentScreen.virtual)" v-show="showing('issue')" class="set-grid feedback-grid">
      <FeedbackPanel v-if="scr.currentScreen.feedback?.available" :key="`settings-${scr.currentScreen.id}`" :screen="scr.currentScreen" mode="settings" />
      <!-- A screen that doesn't work right: the troubleshooting report (ReportPanel), also behind the screen's menu. -->
      <!-- Kachel Manager: nothing goes to Tessera's website; a problem is reported on GitHub (src/kachel/IssueCard.vue). -->
      <KachelIssueCard v-if="!scr.currentScreen.virtual && !inv.tesseraSite" />
      <section v-else-if="!scr.currentScreen.virtual" class="set-card" id="settings-report">
        <h4><span class="mdi">{{ glyph("F02D7") }}</span>{{ t("editor.report.card_title") }}</h4>
        <p class="hint">{{ t("editor.report.card_hint") }}</p>
        <div class="s-action">
          <button type="button" class="btn quiet" id="setting-report" @click="ui.openReport(scr.currentScreen.id)">{{ t("editor.report.button") }}<Icon name="arrow-right" /></button>
        </div>
      </section>
    </div>
    </div>
  </div>
</template>

<style scoped>
.feedback-grid { margin-top: 14px; }
/* Kachel Manager 0.3.31: topics at the left, the chosen one at the right. */
.kachel-settings { display: grid; grid-template-columns: minmax(200px, 260px) 1fr; gap: 16px; align-items: start; }
.kachel-settings > .status { grid-column: 1 / -1; }
.kachel-settings .set-grid { grid-template-columns: 1fr; }
.kachel-settings .feedback-grid { margin-top: 0; }
.kachel-settings-nav { display: grid; gap: 2px; padding: 6px; background: var(--surface); border: 1px solid var(--line); border-radius: 16px; }
.kachel-settings-topic { display: flex; gap: 10px; align-items: center; padding: 10px 12px; border: 0; border-radius: 12px; background: none;
  color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
.kachel-settings-topic.first { margin-top: 13px; }
.kachel-settings-topic.first::before { content: ""; position: absolute; inset: -7px 6px auto; border-top: 1px solid var(--line); }
.kachel-settings-topic { position: relative; }
.kachel-settings-search { display: flex; align-items: center; gap: 8px; margin: 4px 4px 8px; padding: 0 12px; min-height: 42px; border: 1px solid var(--line-strong); border-radius: 12px; }
.kachel-settings-search:focus-within { border-color: var(--accent); }
.kachel-settings-search .mdi { color: var(--muted); font-size: 18px; }
.kachel-settings-search input { flex: 1; min-width: 0; border: 0; outline: 0; background: none; color: var(--ink); font: inherit; font-size: 16px; }
.kachel-settings-topic:hover { background: var(--surface-2); }
.kachel-settings-topic.on { background: var(--accent-soft); font-weight: 600; }
.kachel-settings-topic .mdi { font-size: 18px; color: var(--muted); }
.kachel-settings-topic.on .mdi { color: var(--accent); }
.kachel-settings-topic.back { display: none; }
@media (max-width: 720px) {
  .kachel-settings { grid-template-columns: 1fr; }
  .kachel-settings.own:not(.picked) .kachel-settings-main { display: none; }
  .kachel-settings.own.picked .kachel-settings-topic { display: none; }
  .kachel-settings.own.picked .kachel-settings-topic.back { display: flex; }
}
.offline .feedback-grid { opacity: 1; }
.settings.offline .set-grid { opacity: 1; }
.settings.offline .set-grid > :not(.grid-card) { opacity: 0.6; }
</style>
