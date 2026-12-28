<script setup lang="ts">
// Kachel Manager: the device watcher under Settings (screen_manager/app/kachel_watch.py, wish of 2026-12-28): a message
// on a phone when a display is away, its battery low or an update failed. Every change is kept at once.
import { computed, onMounted, ref } from "vue";
import { getJson, send } from "../api";
import UiSelect from "../components/ui/UiSelect.vue";
import { t } from "../i18n";
import { useUiStore } from "../stores/ui";

type Settings = { on: boolean; phone: string; offline: boolean; minutes: number; battery: boolean; level: number; update: boolean; quiet: boolean; without: string[] };
type State = { settings: Settings; phones: [string, string][]; devices: [string, string][] };
type Flag = "offline" | "battery" | "update" | "quiet";

const ui = useUiStore();
const state = ref<State | null>(null);
const busy = ref(false);
const word = (key: string) => t(`editor.settings.kachel_watch.${key}`);
const mine = computed(() => state.value?.settings);
const phones = computed(() => {
  const all = state.value?.phones || [];
  const kept = mine.value?.phone || "";
  return [["", word("phone_none")], ...(kept && !all.some(([id]) => id === kept) ? [[kept, kept]] : []), ...all] as [string, string][];
});
onMounted(async () => {
  try { state.value = await getJson<State>("kachel/watch"); } catch { /* the card says it is still loading */ }
});
async function put(change: Partial<Settings>) {
  if (!mine.value || busy.value) return;
  busy.value = true;
  try {
    const settings = { ...mine.value, ...change };
    if (!settings.phone) settings.on = false;
    state.value = await send<State>("kachel/watch", "PUT", settings);
  } catch (error: any) {
    ui.toast(error.message);
  } finally {
    busy.value = false;
  }
}
function number(name: "minutes" | "level", raw: string, min: number, max: number) {
  const given = Math.round(Number(raw));
  if (raw !== "" && Number.isFinite(given) && given >= min && given <= max) void put({ [name]: given });
}
const watched = (id: string) => !mine.value!.without.includes(id);
const toggle = (id: string) => put({ without: watched(id) ? [...mine.value!.without, id] : mine.value!.without.filter((d) => d !== id) });
async function test() {
  busy.value = true;
  try {
    await send("kachel/watch/test", "POST");
    ui.toast(word("tested"));
  } catch (error: any) {
    ui.toast(error.message);
  } finally {
    busy.value = false;
  }
}
const ROWS: { flag: Flag; number?: { name: "minutes" | "level"; min: number; max: number; unit: string } }[] = [
  { flag: "offline", number: { name: "minutes", min: 5, max: 1440, unit: "min" } },
  { flag: "battery", number: { name: "level", min: 5, max: 60, unit: "%" } },
  { flag: "update" },
  { flag: "quiet" },
];
</script>

<template>
  <section class="card" id="kachel-watch">
    <h2>{{ word("title") }}</h2>
    <p>{{ word("text") }}</p>
    <p v-if="!mine" role="status">{{ t("editor.common.loading") }}</p>
    <template v-else>
      <p v-if="phones.length < 2" id="kachel-watch-none">{{ word("no_phones") }}</p>
      <template v-else>
        <div class="kw-row">
          <span class="kw-label">{{ word("phone") }}</span>
          <UiSelect id="kachel-watch-phone" :model-value="mine.phone" :options="phones" :disabled="busy" @update:model-value="put({ phone: $event, on: Boolean($event) })" />
        </div>
        <div class="kw-row">
          <span class="kw-label">{{ word("on") }}</span>
          <button type="button" class="switch" role="switch" data-watch="on" :aria-checked="mine.on" :aria-label="word('on')" :disabled="busy || !mine.phone" @click="put({ on: !mine.on })"></button>
        </div>
      </template>
      <template v-if="mine.on">
        <template v-for="row in ROWS" :key="row.flag">
          <div class="kw-row">
            <span class="kw-label">{{ word(row.flag) }}<small v-if="row.flag === 'quiet'">{{ word("quiet_about") }}</small></span>
            <button type="button" class="switch" role="switch" :data-watch="row.flag" :aria-checked="mine[row.flag]" :aria-label="word(row.flag)" :disabled="busy" @click="put({ [row.flag]: !mine[row.flag] })"></button>
          </div>
          <div v-if="row.number && mine[row.flag]" class="kw-row under">
            <label class="kw-label" :for="`kachel-watch-${row.number.name}`">{{ word(row.number.name) }}</label>
            <span class="kw-number"><input :id="`kachel-watch-${row.number.name}`" type="number" inputmode="numeric" :min="row.number.min" :max="row.number.max" :value="mine[row.number.name]"
              :disabled="busy" @change="number(row.number.name, ($event.target as HTMLInputElement).value, row.number.min, row.number.max)" />{{ row.number.unit }}</span>
          </div>
        </template>
        <h3>{{ word("devices") }}</h3>
        <div v-for="[id, name] in state!.devices" :key="id" class="kw-row">
          <span class="kw-label">{{ name }}</span>
          <button type="button" class="switch" role="switch" :data-device="id" :aria-checked="watched(id)" :aria-label="name" :disabled="busy" @click="toggle(id)"></button>
        </div>
        <div class="actions"><button type="button" id="kachel-watch-test" class="btn quiet" :disabled="busy" @click="test">{{ word("test") }}</button></div>
      </template>
    </template>
  </section>
</template>

<style scoped>
.kw-row { display: flex; align-items: center; justify-content: space-between; gap: 14px; min-height: 48px; border-top: 1px solid var(--line); }
.kw-row.under { padding-left: 18px; }
.kw-label { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.kw-label small { display: block; color: var(--muted); }
/* The select stands in its own component, below a root that draws nothing: only :deep reaches it. */
.kw-row :deep(.ui-select) { width: auto; flex: 0 1 60%; }
.kw-number { display: inline-flex; align-items: center; gap: 8px; color: var(--muted); }
.kw-number input { width: 84px; min-height: 40px; font-size: 16px; text-align: right; }
#kachel-watch h3 { margin: 18px 0 6px; font-size: 14px; color: var(--muted); }
</style>
