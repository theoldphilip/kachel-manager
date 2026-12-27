<script setup lang="ts">
// Kachel Manager 1.0.19: „Energie und Auto“ – solar power and the electric car as cards of a device's screensaver
// (kachel_energy.py). Each card has its own switch and says what it still needs; FIELDS names its sensors as
// kachel_energy.PARTS has them.
import { computed } from "vue";
import { t } from "../i18n";
import { useInventoryStore } from "../stores/inventory";
import EntitySelect from "./EntitySelect.vue";
import KachelGroup from "./KachelGroup.vue";

type Part = "solar" | "car";
export type Energy = Partial<Record<Part, Record<string, any>>>;
type Field = { name: string; domains: string[]; words: RegExp; units?: string[] };
const NUMBERS = ["sensor", "number", "input_number"], SWITCHES = ["binary_sensor", "input_boolean", "switch"];
const FIELDS: Record<Part, Field[]> = {
  solar: [{ name: "now", domains: NUMBERS, words: /pv|solar|photovolta|dach/i, units: ["W", "kW", "MW"] },
    { name: "today", domains: NUMBERS, words: /pv|solar|photovolta|erzeug|ertrag|yield|production/i, units: ["Wh", "kWh", "MWh"] },
    { name: "house", domains: NUMBERS, words: /home|haus|heim|verbrauch|consumption|load/i, units: ["W", "kW", "MW"] },
    { name: "battery", domains: NUMBERS, words: /batter|akku|speicher|soc|state_of_charge/i, units: ["%"] }],
  car: [{ name: "soc", domains: NUMBERS, words: /batter|akku|soc|ladestand|state_of_charge/i, units: ["%"] },
    { name: "range", domains: NUMBERS, words: /range|reichweite/i, units: ["km", "mi", "m"] },
    { name: "plugged", domains: SWITCHES, words: /connect|verbunden|plug|kabel|angesteckt/i },
    { name: "charging", domains: SWITCHES, words: /charg|l(ä|ae|a)dt|laden/i },
    { name: "power", domains: NUMBERS, words: /charg|lade|wallbox/i, units: ["W", "kW", "MW"] },
    { name: "limit", domains: [...NUMBERS, "select"], words: /limit|target|ziel/i },
    { name: "remaining", domains: NUMBERS, words: /remaining|rest/i, units: ["s", "min", "h", "d"] }],
};
const NEEDED: Record<Part, string> = { solar: "now", car: "soc" };
const PARTS: Part[] = ["solar", "car"];
const PEAK = 10;

const props = defineProps<{ modelValue: Energy | undefined }>();
const emit = defineEmits<{ "update:modelValue": [Energy | undefined] }>();
const inv = useInventoryStore();
const word = (key: string) => t(`editor.kachel_functions.energy.${key}`);
const get = (part: Part, name: string): any => props.modelValue?.[part]?.[name];
function set(part: Part, name: string, value: unknown) {
  emit("update:modelValue", { ...(props.modelValue || {}), [part]: { ...(props.modelValue?.[part] || {}), [name]: value } });
}
const on = (part: Part) => Boolean(props.modelValue?.[part]) && get(part, "on") !== false;
const missing = (part: Part) => on(part) && !get(part, NEEDED[part]);

const lists = computed(() => {
  const out: Record<string, [string, string][]> = {};
  for (const part of PARTS) for (const field of FIELDS[part]) {
    const fits = inv.inventory.entities.filter((e: any) => field.domains.includes(e.id.split(".")[0]) && (!field.units || !e.unit || field.units.includes(e.unit)));
    // The likely ones first, for the rest is long.
    const likely = (e: any) => (field.words.test(`${e.id} ${e.name}`) ? 0 : 1);
    out[`${part}.${field.name}`] = fits.map((e: any) => [likely(e), e] as const).sort((a, b) => a[0] - b[0]).slice(0, 400)
      .map(([, e]) => [e.id, `${e.name}${e.area ? ` · ${e.area}` : ""}`] as [string, string]);
  }
  return out;
});
function options(part: Part, name: string): [string, string][] {
  const list = lists.value[`${part}.${name}`], chosen = get(part, name) || "";
  return [["", t("editor.kachel_functions.none")], ...(chosen && !list.some(([id]) => id === chosen) ? [[chosen, chosen] as [string, string]] : []), ...list];
}
function setPeak(event: Event) {
  const input = event.target as HTMLInputElement, given = Number(input.value);
  if (input.value !== "" && Number.isFinite(given) && given >= 0.1 && given <= 1000) set("solar", "peak", given);
  else input.value = String(get("solar", "peak") ?? PEAK);
}
</script>

<template>
  <div data-energy-panel>
    <p class="hint">{{ word("about") }}</p>
    <KachelGroup v-for="part in PARTS" :key="part" :id="`energy-${part}`" :title="word(`${part}.title`)" :warn="missing(part)"
      :status="missing(part) ? word(`${part}.need`) : word(on(part) ? 'is_on' : 'is_off')" open>
      <div class="en-row"><span class="en-label">{{ word("show") }}<small>{{ word(`${part}.about`) }}</small></span>
        <button type="button" class="switch" role="switch" :data-energy-on="part" :aria-checked="on(part) ? 'true' : 'false'" :aria-label="word(`${part}.title`)"
          @click="set(part, 'on', !on(part))"></button></div>
      <template v-if="on(part)">
        <div v-for="field in FIELDS[part]" :key="field.name" class="en-row" :data-energy-field="`${part}.${field.name}`">
          <span class="en-label">{{ word(`${part}.${field.name}`) }}</span>
          <EntitySelect :model-value="get(part, field.name) || ''" :options="options(part, field.name)" @update:model-value="(id: string) => set(part, field.name, id)" /></div>
        <div v-if="part === 'solar'" class="en-row"><label class="en-label" for="energy-peak">{{ word("solar.peak") }}<small>{{ word("solar.peak_about") }}</small></label>
          <span><input id="energy-peak" class="en-input" type="number" min="0.1" max="1000" step="0.1" :value="get('solar', 'peak') ?? PEAK" @change="setPeak" /> kW</span></div>
      </template>
    </KachelGroup>
  </div>
</template>

<style scoped>
.en-row { display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 9px 0; flex-wrap: wrap; }
.en-label { display: grid; flex: 1 1 200px; font-weight: 500; }
.en-label small { color: var(--muted); font-weight: 400; font-size: 12px; }
.en-input { width: 90px; padding: 6px 8px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); color: var(--ink); font: inherit; }
</style>
