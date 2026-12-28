<script setup lang="ts">
// Kachel Manager 1.0.8: „Morgen und Raum“ – what a small screen says by itself while somebody is in its room
// (kachel_moments.py, 2026-12-24): eight functions, each on or off by itself, and who counts as there. FIELDS names
// the settings of each function as kachel_moments.SETTINGS has them; what is not set shows its default.
import { computed, ref } from "vue";
import { t } from "../i18n";
import { useInventoryStore } from "../stores/inventory";
import UiSelect from "../components/ui/UiSelect.vue";
import EntitySelect from "./EntitySelect.vue";
import KachelGroup from "./KachelGroup.vue";

export type Shift = { word: string; leave: string; start?: string };
export type Person = { name: string; watch?: string; person?: string; words?: string[]; radio?: boolean; shifts?: Shift[]; weight?: string; goal?: string };
export type Moments = { on?: boolean; people?: Person[]; rooms?: string[]; dwell?: number; by?: string[]; motion?: string; light?: string;
  calendars?: string[]; weather?: string } & Record<string, any>;
type Pick = [string, string];

const props = defineProps<{ modelValue: Moments | undefined }>();
const emit = defineEmits<{ "update:modelValue": [Moments | undefined] }>();
const inv = useInventoryStore();
const word = (key: string) => t(`editor.kachel_functions.moments.${key}`);

type Field = { name: string; kind: "bool" | "int" | "number" | "time" | "text" | "choice" | "entity" | "entities"; def?: any; min?: number; max?: number;
  unit?: string; options?: (string | number)[]; domains?: string[]; words?: RegExp; most?: number; needs?: string; unless?: [string, string] };
const FUNCTIONS = ["morning", "leave", "hints", "weight", "air", "music", "brush", "quiet"] as const;
type Fn = (typeof FUNCTIONS)[number];
const WARNING = /^(binary_sensor\.warning_[a-z0-9_]+_\d+|sensor\.[a-z0-9_]+_(current|advance)_warning_level)$/;
const FIELDS: Record<Fn, Field[]> = {
  morning: [{ name: "from", kind: "time", def: "05:00" }, { name: "to", kind: "time", def: "11:00" }, { name: "minutes", kind: "int", def: 3, min: 1, max: 30, unit: "min" },
    { name: "early", kind: "bool", def: true }, { name: "greet", kind: "bool", def: true }],
  leave: [{ name: "ahead", kind: "int", def: 30, min: 5, max: 120, unit: "min" }, { name: "bar", kind: "bool", def: true },
    { name: "soon", kind: "int", def: 10, min: 2, max: 60, unit: "min", needs: "bar" }, { name: "gong", kind: "bool", def: true },
    { name: "buffer", kind: "int", def: 5, min: 0, max: 60, unit: "min" }],
  hints: [{ name: "rain", kind: "bool", def: true }, { name: "bins", kind: "bool", def: true },
    { name: "waste", kind: "entity", domains: ["calendar"], needs: "bins" }, { name: "birthday", kind: "bool", def: true },
    { name: "birthdays", kind: "entity", domains: ["calendar"], needs: "birthday" }, { name: "car", kind: "bool", def: true },
    { name: "car_soc", kind: "entity", domains: ["sensor"], words: /soc|battery|akku|ladestand|batterie/i, needs: "car" }, { name: "warning", kind: "bool", def: true },
    { name: "warnings", kind: "entities", domains: ["binary_sensor", "sensor"], words: WARNING, most: 8, needs: "warning" }, { name: "window", kind: "bool", def: true },
    { name: "windows", kind: "entities", domains: ["binary_sensor"], words: /window|door|opening|fenster|tür|tur|tfk/i, most: 8, needs: "window" },
    { name: "window_minutes", kind: "int", def: 30, min: 5, max: 240, unit: "min", needs: "window" },
    { name: "window_below", kind: "number", def: 12, min: -20, max: 30, unit: "°C", needs: "window" },
    { name: "power", kind: "bool", def: true }, { name: "power_use", kind: "entity", domains: ["sensor"], words: /power|energy|consum|leistung|energie|verbrauch|strom/i, needs: "power" },
    { name: "power_above", kind: "number", def: 0.5, min: 0.1, max: 10, unit: "kWh", needs: "power" },
    { name: "power_devices", kind: "entities", domains: ["sensor"], words: /power|energy|consum|leistung|energie|verbrauch|strom/i, most: 8, needs: "power" }],
  weight: [{ name: "curve", kind: "bool", def: true }],
  air: [{ name: "humidity", kind: "entity", domains: ["sensor"], words: /humid|feucht/i }, { name: "rise", kind: "int", def: 8, min: 3, max: 40, unit: "%" },
    { name: "button", kind: "entity", domains: ["button", "input_button", "script", "switch", "fan"] },
    { name: "minutes", kind: "int", def: 10, min: 1, max: 120, unit: "min" },
    { name: "remaining", kind: "entity", domains: ["sensor"], words: /restzeit|restlauf|remaining|time left/i }, { name: "auto", kind: "bool", def: false }],
  music: [{ name: "station", kind: "text", def: "" }, { name: "player", kind: "entity", domains: ["media_player"] },
    { name: "from", kind: "time", def: "06:00" }, { name: "to", kind: "time", def: "10:00" }, { name: "volume", kind: "int", def: 0, min: 0, max: 100, unit: "%" },
    { name: "fade", kind: "int", def: 20, min: 0, max: 120, unit: "s" }, { name: "empty", kind: "int", def: 30, min: 1, max: 240, unit: "min" }],
  brush: [{ name: "minutes", kind: "choice", def: 3, options: [2, 3] }, { name: "tones", kind: "bool", def: true }],
  quiet: [{ name: "show", kind: "choice", def: "clock", options: ["clock", "dark", "tiles"] }, { name: "dark_after", kind: "int", def: 120, min: 10, max: 1800, unit: "s" },
    { name: "tiles", kind: "int", def: 30, min: 10, max: 600, unit: "s", unless: ["show", "tiles"] }, { name: "level", kind: "int", def: 3, min: 1, max: 10, unless: ["show", "tiles"] },
    { name: "volume", kind: "int", def: 20, min: 0, max: 100, unit: "%" }],
};

const mine = computed<Moments>(() => props.modelValue || {});
const on = computed(() => Boolean(props.modelValue) && mine.value.on !== false);
function put(change: Partial<Moments>) { emit("update:modelValue", { on: true, ...mine.value, ...change }); }
function get(fn: string, field: Field) { return mine.value[fn]?.[field.name] ?? field.def ?? (field.kind === "entities" ? [] : ""); }
function set(fn: string, name: string, value: unknown) { put({ [fn]: { ...(mine.value[fn] || {}), [name]: value } }); }
const fnOn = (fn: string) => mine.value[fn]?.on !== false;
const active = (fn: Fn, field: Field) => fnOn(fn) && !(field.unless && mine.value[fn]?.[field.unless[0]] === field.unless[1]) && (!field.needs || Boolean(get(fn, { ...FIELDS[fn].find((f) => f.name === field.needs)! })));
function setNumber(fn: string | null, name: string, raw: string, min: number, max: number, whole: boolean) {
  const given = Number(raw);
  if (raw === "" || !Number.isFinite(given) || given < min || given > max) return;
  const value = whole ? Math.round(given) : given;
  if (fn) set(fn, name, value); else put({ [name]: value });
}

// What is offered, worked out once for each field.
const label = (e: { id: string; name: string; area?: string }) => [e.id, `${e.name}${e.area ? ` · ${e.area}` : ""}`] as Pick;
function offered(domains: string[], words?: RegExp) {
  return inv.inventory.entities.filter((e: any) => domains.includes(e.id.split(".")[0]) && (!words || words.test(words === WARNING ? e.id : `${e.id} ${e.name} ${e.words || ""}`)))
    .slice(0, 400).map(label);
}
const lists = computed(() => {
  const out: Record<string, Pick[]> = {};
  for (const fn of FUNCTIONS) for (const field of FIELDS[fn]) if (field.domains) out[`${fn}.${field.name}`] = offered(field.domains, field.words);
  return out;
});
const WATCH = /_(area|room|raum|bereich)$/;
const watches = computed(() => inv.inventory.entities.filter((e) => (e.id.startsWith("sensor.") && WATCH.test(e.id)) || e.id.startsWith("device_tracker.")).map(label));
const persons = computed(() => offered(["person"]));
const calendars = computed(() => offered(["calendar"]));
const weathers = computed(() => offered(["weather"]));
const motions = computed(() => offered(["binary_sensor"], /motion|occupancy|presence|bewegung|anwesen|präsenz|belegung/i));
const lights = computed(() => offered(["light", "switch"]));
const weights = computed(() => offered(["sensor", "input_number"], /weight|gewicht/i));
const helpers = computed(() => offered(["input_datetime"]));
const none = (list: Pick[], id?: string): Pick[] => [["", word("none")], ...(id && !list.some(([k]) => k === id) ? [[id, id] as Pick] : []), ...list];
const nameOf = (id: string) => inv.inventory.entities.find((e) => e.id === id)?.name || id;

const people = computed(() => mine.value.people || []);
function setPerson(index: number, change: Partial<Person>) { put({ people: people.value.map((p, i) => (i === index ? { ...p, ...change } : p)) }); }
const newName = ref("");
function addPerson() {
  const name = newName.value.trim();
  if (!name || people.value.some((p) => p.name.toLowerCase() === name.toLowerCase())) return;
  put({ people: [...people.value, { name, radio: false }] });
  newName.value = "";
}
function setShift(index: number, at: number, change: Partial<Shift>) {
  setPerson(index, { shifts: (people.value[index].shifts || []).map((s, i) => (i === at ? { ...s, ...change } : s)) });
}
const rooms = computed(() => mine.value.rooms || []);
const roomChoices = computed(() => [...new Set(inv.inventory.entities.map((e) => e.area || ""))].filter((r) => r && !rooms.value.includes(r))
  .sort((a, b) => a.localeCompare(b)).map((r) => [r, r] as Pick));
const by = computed(() => mine.value.by || ["watch"]);
function toggleBy(way: string) { put({ by: by.value.includes(way) ? by.value.filter((b) => b !== way) : [...by.value, way] }); }

// What is still missing for a function that is on: said in its group's head.
function missing(fn: Fn | "who"): string {
  if (fn === "who") {
    if (by.value.includes("watch") && !people.value.some((p) => p.watch)) return word("need.watch");
    return by.value.includes("watch") && !rooms.value.length ? word("need.room") : "";
  }
  if (!fnOn(fn)) return "";
  if (fn === "leave" && !(mine.value.calendars || []).length) return word("need.calendar");
  if (fn === "air" && !get("air", { name: "humidity", kind: "entity" })) return word("need.humidity");
  if (fn === "weight" && !people.value.some((p) => p.weight)) return word("need.weight");
  if (fn === "music" && !(get("music", { name: "station", kind: "text" }) && get("music", { name: "player", kind: "entity" }))) return word("need.station");
  if (fn === "music" && !people.value.some((p) => p.radio)) return word("need.radio");
  return "";
}
</script>

<template>
  <div class="moments" data-moments>
    <div class="mo-row">
      <span class="mo-label">{{ word("title") }}<small>{{ word("about") }}</small></span>
      <button type="button" class="switch" role="switch" data-moments-on :aria-checked="on ? 'true' : 'false'" :aria-label="word('title')"
        @click="put({ on: !on })"></button>
    </div>
    <template v-if="on">
      <KachelGroup id="moments-who" :title="word('who.title')" :status="missing('who') || people.map((p) => p.name).join(', ')" :warn="Boolean(missing('who'))" open>
        <div v-for="(person, index) in people" :key="person.name" class="mo-person" :data-person="person.name">
          <div class="mo-row"><strong>{{ person.name }}</strong>
            <button type="button" class="mo-x" :aria-label="t('editor.kachel_functions.remove')" @click="put({ people: people.filter((_, i) => i !== index) })">×</button></div>
          <div class="mo-row"><span class="mo-label">{{ word("who.watch") }}</span>
            <EntitySelect :model-value="person.watch || ''" :options="none(watches, person.watch)" @update:model-value="(id: string) => setPerson(index, { watch: id })" /></div>
          <div class="mo-row"><span class="mo-label">{{ word("who.person") }}<small>{{ word("who.person_about") }}</small></span>
            <EntitySelect :model-value="person.person || ''" :options="none(persons, person.person)" @update:model-value="(id: string) => setPerson(index, { person: id })" /></div>
          <div class="mo-row"><label class="mo-label" :for="`mo-words-${index}`">{{ word("who.words") }}<small>{{ word("who.words_about") }}</small></label>
            <input :id="`mo-words-${index}`" class="mo-input mo-wide" :value="(person.words || []).join(', ')"
              @change="setPerson(index, { words: ($event.target as HTMLInputElement).value.split(',').map((w) => w.trim()).filter(Boolean).slice(0, 8) })" /></div>
          <div v-for="(shift, at) in person.shifts || []" :key="at" class="mo-row mo-shift">
            <input class="mo-input" :value="shift.word" :aria-label="word('who.shift_word')" @change="setShift(index, at, { word: ($event.target as HTMLInputElement).value.trim() })" />
            <EntitySelect :model-value="shift.leave" :options="helpers" :placeholder="word('who.shift_leave')" @update:model-value="(id: string) => setShift(index, at, { leave: id })" />
            <EntitySelect :model-value="shift.start || ''" :options="none(helpers, shift.start)" :placeholder="word('who.shift_start')" @update:model-value="(id: string) => setShift(index, at, { start: id })" />
            <button type="button" class="mo-x" :aria-label="t('editor.kachel_functions.remove')" @click="setPerson(index, { shifts: (person.shifts || []).filter((_, i) => i !== at) })">×</button>
          </div>
          <button v-if="(person.shifts || []).length < 6 && helpers.length" type="button" class="btn quiet mini" data-add-shift
            @click="setPerson(index, { shifts: [...(person.shifts || []), { word: word('who.shift_example'), leave: helpers[0][0] }] })">{{ word("who.shift_add") }}</button>
        </div>
        <div v-if="people.length < 4" class="mo-row">
          <input v-model="newName" class="mo-input mo-wide" maxlength="30" :placeholder="word('who.name')" :aria-label="word('who.name')" data-new-person @keyup.enter="addPerson" />
          <button type="button" class="btn quiet mini" data-add-person :disabled="!newName.trim()" @click="addPerson">{{ word("who.add") }}</button>
        </div>
        <div class="mo-row"><span class="mo-label">{{ word("who.rooms") }}<small>{{ word("who.rooms_about") }}</small></span>
          <span class="mo-chips"><span v-for="room in rooms" :key="room" class="mo-chip">{{ room }}
            <button type="button" class="mo-x" :aria-label="t('editor.kachel_functions.remove')" @click="put({ rooms: rooms.filter((r) => r !== room) })">×</button></span>
            <UiSelect v-if="rooms.length < 4" :model-value="''" :options="roomChoices" :placeholder="t('editor.kachel_functions.presence.add_room')"
              @update:model-value="(room: string) => room && put({ rooms: [...rooms, room] })" /></span></div>
        <div class="mo-row"><label class="mo-label" for="mo-dwell">{{ word("who.dwell") }}<small>{{ word("who.dwell_about") }}</small></label>
          <span><input id="mo-dwell" class="mo-input" type="number" min="0" max="300" :value="mine.dwell ?? 20"
            @change="setNumber(null, 'dwell', ($event.target as HTMLInputElement).value, 0, 300, true)" /> s</span></div>
        <div class="mo-row"><span class="mo-label">{{ word("who.by") }}<small>{{ word("who.by_about") }}</small></span>
          <div class="seg" role="group"><button v-for="way in ['watch', 'motion', 'light']" :key="way" type="button" :data-by="way" :aria-pressed="by.includes(way) ? 'true' : 'false'"
            @click="toggleBy(way)">{{ word(`who.by_${way}`) }}</button></div></div>
        <div v-if="by.includes('motion')" class="mo-row"><span class="mo-label">{{ word("who.by_motion") }}</span>
          <EntitySelect :model-value="mine.motion || ''" :options="none(motions, mine.motion)" @update:model-value="(id: string) => put({ motion: id })" /></div>
        <div v-if="by.includes('light')" class="mo-row"><span class="mo-label">{{ word("who.by_light") }}</span>
          <EntitySelect :model-value="mine.light || ''" :options="none(lights, mine.light)" @update:model-value="(id: string) => put({ light: id })" /></div>
        <div class="mo-row"><span class="mo-label">{{ word("calendars") }}</span>
          <span class="mo-chips"><span v-for="id in mine.calendars || []" :key="id" class="mo-chip">{{ nameOf(id) }}
            <button type="button" class="mo-x" :aria-label="t('editor.kachel_functions.remove')" @click="put({ calendars: (mine.calendars || []).filter((c) => c !== id) })">×</button></span>
            <EntitySelect v-if="(mine.calendars || []).length < 4" id="mo-calendars" :model-value="''" :options="calendars.filter(([id]) => !(mine.calendars || []).includes(id))"
              :placeholder="word('add')" @update:model-value="(id: string) => id && put({ calendars: [...(mine.calendars || []), id] })" /></span></div>
        <div class="mo-row"><span class="mo-label">{{ word("weather") }}</span>
          <EntitySelect :model-value="mine.weather || ''" :options="none(weathers, mine.weather)" @update:model-value="(id: string) => put({ weather: id })" /></div>
      </KachelGroup>

      <KachelGroup v-for="fn in FUNCTIONS" :key="fn" :id="`moments-${fn}`" :title="word(`${fn}.title`)" :warn="Boolean(missing(fn))"
        :status="missing(fn) || word(fnOn(fn) ? 'on' : 'off')">
        <div class="mo-row"><span class="mo-label"><small>{{ word(`${fn}.about`) }}</small></span>
          <button type="button" class="switch" role="switch" :data-moment="fn" :aria-checked="fnOn(fn) ? 'true' : 'false'" :aria-label="word(`${fn}.title`)"
            @click="set(fn, 'on', !fnOn(fn))"></button></div>
        <template v-if="fn === 'music'">
          <div v-for="(person, index) in people" :key="person.name" class="mo-row" :class="{ 'mo-off': !fnOn(fn) }" :data-radio="person.name">
            <span class="mo-label">{{ t("editor.kachel_functions.moments.music.person", { name: person.name }) }}</span>
            <button type="button" class="switch" role="switch" :disabled="!fnOn(fn)" :aria-checked="person.radio ? 'true' : 'false'" :aria-label="person.name"
              @click="setPerson(index, { radio: !person.radio })"></button></div>
        </template>
        <template v-if="fn === 'weight'">
          <template v-for="(person, index) in people" :key="person.name">
            <div v-for="kind in ['weight', 'goal'] as const" :key="kind" class="mo-row" :class="{ 'mo-off': !fnOn(fn), 'mo-in': kind === 'goal' }" :data-weight="`${person.name}.${kind}`">
              <span class="mo-label">{{ t(`editor.kachel_functions.moments.weight.${kind}`, { name: person.name }) }}</span>
              <EntitySelect :model-value="person[kind] || ''" :options="none(weights, person[kind])" :disabled="!fnOn(fn)"
                @update:model-value="(id: string) => setPerson(index, { [kind]: id })" /></div>
          </template>
        </template>
        <div v-for="field in FIELDS[fn]" :key="field.name" class="mo-row" :class="{ 'mo-off': !active(fn, field), 'mo-in': field.needs }" :data-field="`${fn}.${field.name}`">
          <label class="mo-label" :for="`mo-${fn}-${field.name}`">{{ word(`${fn}.${field.name}`) }}</label>
          <button v-if="field.kind === 'bool'" type="button" class="switch" role="switch" :disabled="!active(fn, field)" :aria-checked="get(fn, field) ? 'true' : 'false'"
            :aria-label="word(`${fn}.${field.name}`)" @click="set(fn, field.name, !get(fn, field))"></button>
          <span v-else-if="field.kind === 'int' || field.kind === 'number'"><input :id="`mo-${fn}-${field.name}`" class="mo-input" type="number" :min="field.min" :max="field.max"
            :disabled="!active(fn, field)" :value="get(fn, field)"
            @change="setNumber(fn, field.name, ($event.target as HTMLInputElement).value, field.min!, field.max!, field.kind === 'int')" /> {{ field.unit }}</span>
          <input v-else-if="field.kind === 'time'" :id="`mo-${fn}-${field.name}`" class="mo-input" type="time" :disabled="!active(fn, field)" :value="get(fn, field)"
            @change="($event.target as HTMLInputElement).value && set(fn, field.name, ($event.target as HTMLInputElement).value)" />
          <input v-else-if="field.kind === 'text'" :id="`mo-${fn}-${field.name}`" class="mo-input mo-wide" maxlength="120" :disabled="!active(fn, field)" :value="get(fn, field)"
            @change="set(fn, field.name, ($event.target as HTMLInputElement).value.trim())" />
          <div v-else-if="field.kind === 'choice'" class="seg" role="group"><button v-for="option in field.options" :key="option" type="button" :disabled="!active(fn, field)"
            :aria-pressed="get(fn, field) === option ? 'true' : 'false'" :data-choice="option" @click="set(fn, field.name, option)">{{ word(`${fn}.${field.name}_${option}`) }}</button></div>
          <EntitySelect v-else-if="field.kind === 'entity'" :model-value="get(fn, field)" :options="none(lists[`${fn}.${field.name}`], get(fn, field))" :disabled="!active(fn, field)"
            @update:model-value="(id: string) => set(fn, field.name, id)" />
          <span v-else class="mo-chips"><span v-for="id in get(fn, field)" :key="id" class="mo-chip">{{ nameOf(id) }}
            <button type="button" class="mo-x" :aria-label="t('editor.kachel_functions.remove')" @click="set(fn, field.name, get(fn, field).filter((e: string) => e !== id))">×</button></span>
            <EntitySelect v-if="get(fn, field).length < field.most!" :model-value="''" :disabled="!active(fn, field)" :placeholder="word('add')"
              :options="lists[`${fn}.${field.name}`].filter(([id]) => !get(fn, field).includes(id))" @update:model-value="(id: string) => id && set(fn, field.name, [...get(fn, field), id])" /></span>
        </div>
      </KachelGroup>
    </template>
  </div>
</template>

<style scoped>
.mo-row { display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 9px 0; flex-wrap: wrap; }
.mo-label { display: grid; flex: 1 1 200px; font-weight: 500; }
.mo-label small { color: var(--muted); font-weight: 400; font-size: 12px; }
.mo-off { opacity: 0.45; }
.mo-in { padding-left: 16px; }
.mo-person { border: 1px solid var(--line); border-radius: 12px; padding: 4px 14px 10px; margin: 8px 0; }
.mo-shift { justify-content: flex-start; }
.mo-input { min-width: 90px; padding: 6px 8px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); color: var(--ink); font: inherit; }
.mo-wide { min-width: 220px; }
.mo-chips { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; justify-content: flex-end; }
.mo-chip { display: inline-flex; align-items: center; gap: 4px; padding: 3px 6px 3px 10px; border-radius: 999px; background: var(--surface-2); font-size: 13px; }
.mo-x { border: 0; background: none; color: var(--muted); font-size: 17px; cursor: pointer; padding: 0 4px; }
</style>
