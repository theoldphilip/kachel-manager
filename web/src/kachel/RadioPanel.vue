<script setup lang="ts">
// Kachel Manager 1.0.14: a small screen's radio page (kachel_radio.py): its look, the Music Assistant
// player it plays on, and the stations, found in Music Assistant, in the order the device shows them.
import { computed, ref, watch } from "vue";
import { getJson } from "../api";
import { t } from "../i18n";
import EntitySelect from "./EntitySelect.vue";

export type Station = { uri: string; name: string; sub?: string };
export type Radio = { on?: boolean; look?: string; player?: string; stations?: Station[]; titles?: boolean; sleep?: boolean };
const props = withDefaults(defineProps<{ modelValue: Radio | undefined; open?: boolean }>(), { open: true });
const emit = defineEmits<{ "update:modelValue": [Radio | undefined] }>();
const word = (key: string) => t(`editor.kachel_functions.radio.${key}`);

const LOOKS = ["tiles", "dial", "list"];
const MAX = 12;
const mine = computed<Radio>(() => props.modelValue || {});
const on = computed(() => Boolean(props.modelValue) && mine.value.on !== false);
const stations = computed(() => mine.value.stations || []);
function put(change: Partial<Radio>) { emit("update:modelValue", { on: true, ...mine.value, ...change }); }

const players = ref<[string, string][]>([]);
const playersFailed = ref(false);
async function loadPlayers() {
  try {
    players.value = (await getJson<{ players: [string, string][] }>("kachel/radio/players")).players || [];
    playersFailed.value = !players.value.length;
  } catch { playersFailed.value = true; }
}
watch(() => props.open && on.value, (show) => { if (show && !players.value.length) void loadPlayers(); }, { immediate: true });
const playerChoices = computed(() => {
  const chosen = mine.value.player || "";
  return [...(chosen && !players.value.some(([id]) => id === chosen) ? [[chosen, chosen] as [string, string]] : []), ...players.value];
});

const query = ref("");
const found = ref<Station[] | null>(null);
const failed = ref(false);
const busy = ref(false);
let turn = 0;
async function search() {
  const mineNow = ++turn;
  busy.value = true;
  failed.value = false;
  try {
    const answer = await getJson<{ stations: Station[]; failed?: boolean }>(
      `kachel/radio/stations?player=${encodeURIComponent(mine.value.player || "")}&q=${encodeURIComponent(query.value.trim())}`);
    if (mineNow !== turn) return;
    found.value = answer.stations || [];
    failed.value = Boolean(answer.failed);
  } catch { if (mineNow === turn) { found.value = []; failed.value = true; } }
  if (mineNow === turn) busy.value = false;
}
watch(() => mine.value.player, () => { turn++; found.value = null; busy.value = false; });
const has = (station: Station) => stations.value.some((s) => s.uri === station.uri);
function add(station: Station) {
  if (has(station) || stations.value.length >= MAX) return;
  put({ stations: [...stations.value, { uri: station.uri, name: station.name.slice(0, 40).trim() }] });
}
function change(index: number, part: Partial<Station>) { put({ stations: stations.value.map((s, i) => (i === index ? { ...s, ...part } : s)) }); }
function rename(index: number, event: Event) {
  const input = event.target as HTMLInputElement;
  const name = input.value.trim();
  if (name) change(index, { name }); else input.value = stations.value[index].name;
}
function move(index: number, by: number) {
  const list = [...stations.value];
  const [station] = list.splice(index, 1);
  list.splice(index + by, 0, station);
  put({ stations: list });
}
</script>

<template>
  <div data-radio-panel>
    <div class="ra-row">
      <span class="ra-label">{{ word("title") }}<small>{{ word("about") }}</small></span>
      <button type="button" class="switch" role="switch" data-radio-on :aria-checked="on ? 'true' : 'false'" :aria-label="word('title')" @click="put({ on: !on })"></button>
    </div>
    <template v-if="on">
      <div class="ra-row"><span class="ra-label">{{ word("look") }}<small>{{ word("look_about") }}</small></span>
        <div class="seg" role="group"><button v-for="look in LOOKS" :key="look" type="button" :data-look="look" :aria-pressed="(mine.look || 'tiles') === look ? 'true' : 'false'"
          @click="put({ look })">{{ word(`looks.${look}`) }}</button></div></div>
      <div class="ra-row" data-radio-player><span class="ra-label">{{ word("player") }}<small>{{ word("player_about") }}</small></span>
        <EntitySelect :model-value="mine.player || ''" :options="playerChoices" :placeholder="word('player_choose')" @update:model-value="(id: string) => put({ player: id })" /></div>
      <p v-if="playersFailed" class="hint warn" data-radio-no-players>{{ word("no_players") }}</p>

      <h4>{{ word("stations") }} <small>{{ t("editor.kachel_functions.radio.count", { n: stations.length, max: MAX }) }}</small></h4>
      <p class="hint">{{ word("stations_about") }}</p>
      <div v-for="(station, index) in stations" :key="station.uri" class="ra-row ra-station" :data-station="index">
        <span class="ra-order">
          <button type="button" class="ra-x" :disabled="index === 0" :aria-label="t('editor.kachel_functions.radio.up', { name: station.name })" @click="move(index, -1)">↑</button>
          <button type="button" class="ra-x" :disabled="index === stations.length - 1" :aria-label="t('editor.kachel_functions.radio.down', { name: station.name })" @click="move(index, 1)">↓</button></span>
        <input class="ra-input" maxlength="40" :value="station.name" :aria-label="word('name')" @change="rename(index, $event)" />
        <input class="ra-input" maxlength="30" :value="station.sub || ''" :placeholder="word('sub')" :aria-label="word('sub')"
          @change="change(index, { sub: ($event.target as HTMLInputElement).value.trim() })" />
        <button type="button" class="ra-x" :aria-label="t('editor.kachel_functions.remove')" @click="put({ stations: stations.filter((_, i) => i !== index) })">×</button>
      </div>
      <form v-if="stations.length < MAX" class="ra-row" @submit.prevent="search">
        <input v-model="query" class="ra-input ra-wide" maxlength="80" :disabled="!mine.player" :placeholder="word('search_about')" :aria-label="word('search_about')" data-radio-query />
        <button type="submit" class="btn quiet mini" :disabled="!mine.player || busy" data-radio-search>{{ word(busy ? "searching" : query.trim() ? "search" : "library") }}</button>
      </form>
      <p v-if="!mine.player" class="hint">{{ word("player_first") }}</p>
      <p v-else-if="failed" class="hint warn" data-radio-failed>{{ word("failed") }}</p>
      <p v-else-if="found && !found.length" class="hint">{{ word("nothing") }}</p>
      <div v-if="found?.length && stations.length < MAX" class="ra-found">
        <button v-for="station in found" :key="station.uri" type="button" class="ra-pick" :disabled="has(station)" :data-found="station.uri" @click="add(station)">
          <span>{{ station.name }}</span><b>{{ has(station) ? "✓" : "+" }}</b></button>
      </div>

      <h4>{{ word("extras") }}</h4>
      <div v-for="extra in ['titles', 'sleep'] as const" :key="extra" class="ra-row"><span class="ra-label">{{ word(extra) }}<small>{{ word(`${extra}_about`) }}</small></span>
        <button type="button" class="switch" role="switch" :data-radio-extra="extra" :aria-checked="mine[extra] !== false ? 'true' : 'false'" :aria-label="word(extra)"
          @click="put({ [extra]: mine[extra] === false })"></button></div>
    </template>
  </div>
</template>

<style scoped>
.ra-row { display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 9px 0; flex-wrap: wrap; }
.ra-label { display: grid; flex: 1 1 200px; font-weight: 500; }
.ra-label small, h4 small { color: var(--muted); font-weight: 400; font-size: 12px; }
h4 { margin: 18px 0 2px; font-size: 15px; }
.ra-station { flex-wrap: nowrap; gap: 8px; padding: 4px 0; }
.ra-order { display: inline-flex; flex: none; }
.ra-input { flex: 1 1 0; min-width: 0; padding: 6px 8px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); color: var(--ink); font: inherit; }
.ra-wide { flex: 1 1 220px; }
.ra-x { border: 0; background: none; color: var(--muted); font-size: 17px; cursor: pointer; min-width: 32px; min-height: 36px; }
.ra-x:disabled { opacity: 0.3; cursor: default; }
.ra-found { max-height: 300px; overflow-y: auto; border: 1px solid var(--line); border-radius: 12px; }
.ra-pick { display: flex; justify-content: space-between; gap: 12px; width: 100%; padding: 10px 14px; border: 0; border-bottom: 1px solid var(--line); background: none; color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
.ra-pick:last-child { border-bottom: 0; }
.ra-pick:disabled { color: var(--muted); cursor: default; }
</style>
