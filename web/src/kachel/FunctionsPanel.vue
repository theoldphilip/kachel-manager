<script setup lang="ts">
// Kachel Manager: what is set up for a Kachel device, its tab "Functions" (screen_manager/app/kachel_functions.py). The
// tablet shows a setting only when its function is set up here: the presence sensor that turns the screen off, the ways
// to turn pages, the voice assistant, the kinds of notices. Saved, the add-on hands it to the tablet in its session.
// Layout v2a (Philip, 2026-12-15): a few topics at the left, each with its state in plain words, the chosen one at the
// right; names in the pickers, the entity small and grey; one save bar. The notices Home Assistant sends to this device
// (kachel_notices.py, until 0.3.24 the card "Notices" under Device) and the keys (kachel_sources.py, until then the tab
// "Sources" of a tablet with pages) are topics here too, saved by the same bar; what is stored stays as it was.
import { computed, ref, watch } from "vue";
import { getJson, send } from "../api";
import { t } from "../i18n";
import { glyph } from "../model/topbar";
import UiSelect from "../components/ui/UiSelect.vue";
import EntitySelect from "./EntitySelect.vue";
import KachelSourcesPanel from "./SourcesPanel.vue";
import PhotoFolderPicker from "./PhotoFolderPicker.vue";
import EnergyPanel, { type Energy } from "./EnergyPanel.vue";
import FootballTeamPicker, { type Team } from "./FootballTeamPicker.vue";
import KachelGroup from "./KachelGroup.vue";
import MomentsPanel, { type Moments } from "./MomentsPanel.vue";
import RadioPanel, { type Radio } from "./RadioPanel.vue";
import { EXTRA_GROUPS, IDEA_KEYS } from "./groups";
import { useInventoryStore } from "../stores/inventory";
import { useScreenStore } from "../stores/screen";
import { useUiStore } from "../stores/ui";

type Functions = {
  presence?: { entities: string[]; rooms?: string[] };
  page_turn?: { ways: string[] };
  assist?: { ways: string[]; pipeline?: string };
  notices?: Record<string, string | string[] | boolean>;
  check?: { extra: string[] };
  extras?: Record<string, Record<string, boolean>>;
  extra_values?: Record<string, Record<string, string | number>>;
  photo_folder?: string;
  football_team?: Team;
  moments?: Moments;
  radio?: Radio;
  energy?: Energy;
};
type Assistant = { entity: string; value: string | null; options: string[] };
type View = { functions: Functions; supported: boolean; delivered: boolean; assistant?: Assistant | null; online?: boolean };

const inv = useInventoryStore();
const scr = useScreenStore();
const ui = useUiStore();
const view = ref<View | null>(null);
const draft = ref<Functions>({});
const busy = ref(false);
const PAGE_WAYS = ["swipe", "buttons", "remote"] as const;
const ASSIST_WAYS = ["tap_clock", "wake_word"] as const;
// Weather warnings: a weather entity, NINA's slots (binary_sensor.warning_<place>_<n>) or the DWD's warning level, up to five
// (kachel_functions.WARNINGS; the living room took its warnings from NINA, 2026-12-14).
const WARNING_SOURCE = /^(weather\.[a-z0-9_]+|binary_sensor\.warning_[a-z0-9_]+_\d+|sensor\.[a-z0-9_]+_(current|advance)_warning_level)$/;
const MAX_WARNINGS = 5;
type Notice = "doorbell" | "post" | "parcels" | "waste" | "weather";
// The kinds of notice the tablet watches itself (an entity each) beside the topic "Warnings", which has the weather's.
const WATCHED = ["doorbell", "post", "parcels", "waste"] as const;

const route = () => `screens/${encodeURIComponent(scr.currentScreen!.id)}/kachel/functions`;
// The notices Home Assistant sends here (kachel_notify): only for a Kachel device, as the card under Device asked before.
type Sent = { kinds: string[]; all: string[] };
const sent = ref<Sent | null>(null);
const sentDraft = ref<string[]>([]);
const sentRoute = () => `screens/${encodeURIComponent(scr.currentScreen!.id)}/kachel/notices`;
async function load() {
  view.value = null;
  sent.value = null;
  const screen = scr.currentScreen;
  if (!screen || screen.virtual) return;
  try {
    view.value = await getJson<View>(route());
    draft.value = JSON.parse(JSON.stringify(view.value.functions || {}));
    assistant.value = view.value.assistant?.value || "";
  } catch (error: any) { ui.toast(error.message); }
  if (screen.kachel || screen.kachel_kind) {
    try { sent.value = await getJson<Sent>(sentRoute()); sentDraft.value = [...(sent.value?.kinds || [])]; } catch { sent.value = null; }
  }
}
watch(() => scr.currentScreen?.id, load, { immediate: true });
// The tablet's own settings that belong to a topic here (Philip, 2026-12-15; until 0.3.26 under Device): which way turns
// the pages now, and when the screen goes off in an empty room. They are the tablet's entities (kachel_device.py), set
// through Home Assistant when the bar saves.
type DeviceRow = { key: string; entity: string; kind: string | null; value?: unknown; options?: string[]; available: boolean; writable: boolean };
const MOVED = ["turn_pages_with", "off_when_the_room_is_empty", "screen_off_when_nobody_is_near"] as const;
const device = ref<Record<string, DeviceRow>>({});
const deviceDraft = ref<Record<string, unknown>>({});
const deviceRoute = () => `screens/${encodeURIComponent(scr.currentScreen!.id)}/kachel/device`;
async function loadDevice() {
  device.value = {};
  deviceDraft.value = {};
  const screen = scr.currentScreen;
  if (!screen || screen.virtual || !(screen.kachel || screen.kachel_kind)) return;
  try {
    const sections = await getJson<{ rows: DeviceRow[] }[]>(deviceRoute());
    if (!Array.isArray(sections)) return;
    for (const row of sections.flatMap((section) => section.rows || [])) {
      if ((MOVED as readonly string[]).includes(row.key) && row.writable) {
        device.value[row.key] = row;
        deviceDraft.value[row.key] = row.value;
      }
    }
  } catch { /* Without the tablet's settings the topics show only the functions. */ }
}
watch(() => scr.currentScreen?.id, loadDevice, { immediate: true });
const deviceChanged = computed(() => Object.keys(device.value).filter((key) => deviceDraft.value[key] !== device.value[key].value));
// The tablet names its choices in English ("5 minutes", "Volume keys"): said in the editor's words, sent as they are.
function choiceWord(option: string) {
  const minutes = /^(\d+) minutes?$/.exec(option);
  if (minutes) return t("editor.kachel_functions.device.minutes", Number(minutes[1]));
  const words: Record<string, string> = { "Off": t("editor.kachel_functions.device.off"), "Remote control": t("editor.kachel_functions.ways.remote"),
    "Volume keys": t("editor.kachel_functions.ways.buttons") };
  return words[option] || option;
}
const deviceChoices = (key: string) => (device.value[key]?.options || []).map((option) => [option, choiceWord(option)] as [string, string]);
// The minutes until the screen goes off with nobody near (a number 0–60 on the tablet; 0 = never).
function minuteChoices(key: string): [string, string][] {
  const times = [0, 1, 2, 5, 10, 15, 30, 60];
  const now = Number(deviceDraft.value[key]);
  if (Number.isFinite(now) && !times.includes(Math.round(now))) times.push(Math.round(now));
  return times.sort((a, b) => a - b).map((m) => [String(m), m === 0 ? t("editor.kachel_functions.device.off") : t("editor.kachel_functions.device.minutes", m)]);
}
const sends = (kind: string) => sentDraft.value.includes(kind);
function toggleSent(kind: string) {
  sentDraft.value = sends(kind) ? sentDraft.value.filter((k) => k !== kind) : [...sentDraft.value, kind];
}
const sentChanged = computed(() => Boolean(sent.value)
  && JSON.stringify([...sentDraft.value].sort()) !== JSON.stringify([...(sent.value?.kinds || [])].sort()));

// The assistant is the Kachel integration's own choice (select.<device>_assistant, kachel-verbindung 0.4.0): there once
// the tablet offers the voice assistant, set through the add-on with the rest.
const assistant = ref("");
const assistantChoices = computed(() => (view.value?.assistant?.options || []).map((option) =>
  [option, option === "preferred" ? t("editor.kachel_functions.assist.preferred") : option] as [string, string]));
const functionsChanged = computed(() => JSON.stringify(draft.value) !== JSON.stringify(view.value?.functions || {})
  || (Boolean(view.value?.assistant) && assistant.value !== (view.value?.assistant?.value || "")));
// The keys (W6 P4): a tablet with pages that offers sources sets them here; a Spezialanzeige keeps its own tab.
const keysPanel = ref<InstanceType<typeof KachelSourcesPanel> | null>(null);
const keyed = computed(() => Boolean(scr.currentScreen?.kachel_sources) && scr.currentScreen?.kachel_kind !== "special");
const keysChanged = computed(() => Boolean(keysPanel.value?.changed));
const changed = computed(() => functionsChanged.value || sentChanged.value || keysChanged.value || deviceChanged.value.length > 0 || wifiChanged.value);
// The lists offered, worked out once per inventory (Philip, test 0.0.9-dev7: the tab took up to 30 s, every list of all of
// Home Assistant's entities): only what fits each function, by its domain and what Home Assistant calls it (its words,
// the device class among them) or its name.
type Pick = [string, string];
const label = (e: { id: string; name: string; area?: string }) => [e.id, `${e.name}${e.area ? ` · ${e.area}` : ""}`] as Pick;
const PRESENCE_WORDS = /motion|occupancy|presence|bewegung|anwesen|präsenz|belegung/i;
// Room sensors (W6 M4): Bermuda's sensor.<device>_area and the like name the room someone is in; near is one of the rooms chosen.
const ROOM_SENSOR = /^sensor\.[a-z0-9_]+_(area|room|raum|bereich)$/;
const MAX_ROOMS = 4;
const FITS: Record<Notice, { domains: string[]; words: RegExp }> = {
  doorbell: { domains: ["event", "binary_sensor"], words: /doorbell|klingel|türklingel|ring/i },
  post: { domains: ["sensor", "binary_sensor", "calendar"], words: /post|brief|mail|letter/i },
  parcels: { domains: ["sensor", "calendar"], words: /paket|parcel|zustell|deliver|sendung|dhl|dpd|ups|hermes|gls|amazon/i },
  waste: { domains: ["calendar", "sensor"], words: /müll|abfall|waste|tonne|garbage|recycl|gwa|abfuhr/i },
  weather: { domains: ["weather", "binary_sensor", "sensor"], words: /./ },
};
const lists = computed(() => {
  const entities = inv.inventory.entities;
  const text = (e: { name: string; words?: string; id: string }) => `${e.id} ${e.name} ${e.words || ""}`;
  const presence = entities.filter((e) => {
    const domain = e.id.split(".")[0];
    return domain === "person" || domain === "device_tracker" || (domain === "binary_sensor" && PRESENCE_WORDS.test(text(e)))
      || (domain === "sensor" && ROOM_SENSOR.test(e.id));
  }).map(label);
  const notices = {} as Record<Notice, Pick[]>;
  for (const kind of Object.keys(FITS) as Notice[]) {
    const { domains, words } = FITS[kind];
    notices[kind] = entities.filter((e) => domains.includes(e.id.split(".")[0]) && words.test(text(e))
      && (kind !== "weather" || WARNING_SOURCE.test(e.id))).slice(0, 200).map(label);
  }
  return { presence, notices };
});

// Presence: the sensors whose "on" means someone is near.
const presence = computed(() => draft.value.presence?.entities || []);
const sensors = computed(() => lists.value.presence.filter(([id]) => !presence.value.includes(id)));
const rooms = computed(() => draft.value.presence?.rooms || []);
const roomSensors = computed(() => presence.value.some((id) => id.startsWith("sensor.")));
function setPresence(entities: string[], chosen: string[]) {
  if (!entities.length) { delete draft.value.presence; return; }
  const keep = entities.some((id) => id.startsWith("sensor.")) ? chosen : [];
  draft.value.presence = keep.length ? { entities, rooms: keep } : { entities };
}
function addSensor(id: string) { setPresence([...presence.value, id].slice(0, 4), rooms.value); }
function dropSensor(id: string) { setPresence(presence.value.filter((e) => e !== id), rooms.value); }
// The rooms offered: what the chosen room sensors say now and Home Assistant's areas.
const roomChoices = computed(() => {
  const said = presence.value.filter((id) => id.startsWith("sensor.")).map((id) => inv.inventory.entities.find((e) => e.id === id)?.state || "");
  const areas = inv.inventory.entities.map((e) => e.area || "");
  const all = [...new Set([...said, ...areas])].filter((r) => r && !["unknown", "unavailable", "not_home", "away"].includes(r) && !rooms.value.includes(r));
  return all.sort((a, b) => a.localeCompare(b)).map((r) => [r, r] as Pick);
});
function addRoom(room: string) { setPresence(presence.value, [...rooms.value, room].slice(0, MAX_ROOMS)); }
function dropRoom(room: string) { setPresence(presence.value, rooms.value.filter((r) => r !== room)); }
// The good-night check (W6 P5): what it looks at beside the lights, shutters, lock and windows on the device's pages –
// screens and players that should be off, appliances whose state it shows.
const MAX_CHECK = 12;
const checked = computed(() => draft.value.check?.extra || []);
const checkChoices = computed(() => inv.inventory.entities
  .filter((e) => ["media_player", "sensor"].includes(e.id.split(".")[0]) && !checked.value.includes(e.id)
    && (e.id.startsWith("media_player.") || /betrieb|status|zustand|programm|wasch|trockn|spül|operation|state/i.test(`${e.id} ${e.name}`)))
  .slice(0, 300).map(label));
function setCheck(ids: string[]) { if (ids.length) draft.value.check = { extra: ids }; else delete draft.value.check; }
function addCheck(id: string) { setCheck([...checked.value, id].slice(0, MAX_CHECK)); }
function dropCheck(id: string) { setCheck(checked.value.filter((e) => e !== id)); }
const nameOf = (id: string) => inv.inventory.entities.find((e) => e.id === id)?.name || id;

// Ways: a way is on while it is in the list; the last one off turns the function off.
function toggleWay(key: "page_turn" | "assist", way: string) {
  const current = draft.value[key]?.ways || [];
  const ways = current.includes(way) ? current.filter((w) => w !== way) : [...current, way];
  if (key === "page_turn") { if (ways.length) draft.value.page_turn = { ways }; else delete draft.value.page_turn; }
  else draft.value.assist = { ...(draft.value.assist || {}), ways };
}
const assistOn = computed(() => Boolean(draft.value.assist));
function setAssist(on: boolean) { if (on) draft.value.assist = { ways: ["tap_clock"] }; else delete draft.value.assist; }

function notice(kind: Notice) { const value = draft.value.notices?.[kind]; return Array.isArray(value) ? value.join(",") : String(value || ""); }
// The weather warnings' sources, several: one is stored as the entity, more as a list.
const warnings = computed(() => { const value = draft.value.notices?.weather; return Array.isArray(value) ? value : value ? [String(value)] : []; });
const warningChoices = computed(() => lists.value.notices.weather.filter(([id]) => !warnings.value.includes(id)));
function setWarnings(ids: string[]) { setNotice("weather", ids.length > 1 ? ids : ids[0] || ""); }
function addWarning(id: string) { setWarnings([...warnings.value, id].slice(0, MAX_WARNINGS)); }
function dropWarning(id: string) { setWarnings(warnings.value.filter((e) => e !== id)); }
function setNotice(kind: Notice | "missed", value: string | string[] | boolean) {
  const notices = { ...(draft.value.notices || {}) };
  if (value === "" || value === false) delete notices[kind]; else notices[kind] = value;
  if (Object.keys(notices).length) draft.value.notices = notices; else delete draft.value.notices;
}
const noticeLabels = computed<Record<Notice, string>>(() => ({
  doorbell: t("editor.kachel_functions.notices.doorbell"), post: t("editor.kachel_functions.notices.post"),
  parcels: t("editor.kachel_functions.notices.parcels"), waste: t("editor.kachel_functions.notices.waste"),
  weather: t("editor.kachel_functions.notices.weather"),
}));
const wayLabels = computed<Record<string, string>>(() => ({
  swipe: t("editor.kachel_functions.ways.swipe"), buttons: t("editor.kachel_functions.ways.buttons"), remote: t("editor.kachel_functions.ways.remote"),
  tap_clock: t("editor.kachel_functions.ways.tap_clock"), wake_word: t("editor.kachel_functions.ways.wake_word"),
}));

// One bar saves all three: the functions, the notices sent here and the keys, each only when it changed.
async function save() {
  busy.value = true;
  try {
    if (functionsChanged.value) {
      const body = view.value?.assistant && assistant.value && assistant.value !== view.value.assistant.value
        ? { ...draft.value, assistant: assistant.value } : draft.value;
      view.value = await send<View>(route(), "PUT", body);
      draft.value = JSON.parse(JSON.stringify(view.value!.functions || {}));
      assistant.value = view.value!.assistant?.value || assistant.value;
    }
    if (sentChanged.value) {
      sent.value = await send<Sent>(sentRoute(), "PUT", { kinds: sentDraft.value });
      sentDraft.value = [...(sent.value?.kinds || [])];
    }
    if (keysChanged.value) await keysPanel.value!.save(true);
    if (wifiChanged.value) {
      wifi.value = await send<Wifi>(WIFI_ROUTE, "PUT", { ...wifiDraft.value, password: wifiDraft.value.password || null });
      wifiDraft.value = { ...wifi.value!, password: "" };
    }
    for (const key of deviceChanged.value) {
      const row = device.value[key];
      await send(deviceRoute(), "POST", { entity: row.entity, value: deviceDraft.value[key] });
      row.value = deviceDraft.value[key];
    }
    ui.toast(t("editor.kachel_functions.saved"));
  } catch (error: any) { ui.toast(error.message); }
  finally { busy.value = false; }
}
function discard() {
  draft.value = JSON.parse(JSON.stringify(view.value?.functions || {}));
  assistant.value = view.value?.assistant?.value || "";
  sentDraft.value = [...(sent.value?.kinds || [])];
  keysPanel.value?.discard();
  deviceDraft.value = Object.fromEntries(Object.entries(device.value).map(([key, row]) => [key, row.value]));
  if (wifi.value) wifiDraft.value = { ...wifi.value, password: "" };
}

// The extras (kachel_extras.py, Philip 2026-12-15: every new idea can be turned off by itself): one entry per idea with
// its sub-points – a new idea is one more line here and in kachel_extras.IDEAS, and its texts. Shown are the ideas the
// tablet's hello offers (screen.kachel_extras); all are on unless turned off, and only what is off is stored.
const EXTRAS: { key: string; subs: string[] }[] = [
  { key: "morning", subs: [] },
  { key: "leave", subs: ["gong", "car_climate"] },
  // The ideas' build (0.3.30, Philip 2026-12-15 20:14).
  ...["shopping", "bins_eve", "birthdays", "guest_wifi", "window_open", "door_cam", "welcome_back", "rain_soon", "pv_light",
    "charge_plan", "month_review", "photo_frame"].map((key) => ({ key, subs: [] })),
  // B7 the parcels' briefing (0.3.33, Philip 2026-12-16).
  { key: "parcel_brief", subs: ["doorbell", "evening"] },
  // A football club's match on the screensaver (1.0.7, Philip 2026-12-23).
  { key: "football", subs: [] },
  // Headlines on the screensaver (1.0.20, wish of 2026-12-27).
  { key: "news", subs: ["pictures"] },
  // Four more cards on the screensaver (1.0.21, wish of 2026-12-27).
  ...["card_bins", "card_warning", "card_house", "card_trip"].map((key) => ({ key, subs: [] })),
  // Two pills in the kitchen tablet's top bar (1.0.22, wish of 2026-12-27).
  ...["good_night", "bath_busy"].map((key) => ({ key, subs: [] })),
];
// The values of an idea (kachel_extras.VALUES): kept only when set and not the default; the tablet takes its default.
type ExtraValue = { name: string; kind: "time" | "int" | "number"; def: string | number; min: string | number; max: string | number; step?: number; unit?: string };
const VALUES: Record<string, ExtraValue[]> = {
  bins_eve: [{ name: "at", kind: "time", def: "19:00", min: "15:00", max: "22:00" }],
  card_bins: [{ name: "at", kind: "time", def: "17:00", min: "12:00", max: "22:00" }],
  card_warning: [{ name: "level", kind: "int", def: 2, min: 1, max: 4 }],
  card_house: [{ name: "at", kind: "time", def: "20:00", min: "15:00", max: "23:00" }, { name: "minutes", kind: "int", def: 10, min: 0, max: 240, unit: "min" }],
  card_trip: [{ name: "reserve", kind: "int", def: 30, min: 0, max: 200, unit: "km" }],
  good_night: [{ name: "from", kind: "time", def: "22:30", min: "18:00", max: "23:59" }, { name: "to", kind: "time", def: "06:00", min: "00:00", max: "12:00" }],
  parcel_brief: [{ name: "at", kind: "time", def: "18:00", min: "12:00", max: "22:00" }],
  window_open: [{ name: "minutes", kind: "int", def: 30, min: 5, max: 240, unit: "min" }, { name: "below", kind: "number", def: 12, min: -20, max: 30, step: 0.5, unit: "°C" }],
  pv_light: [{ name: "green_w", kind: "int", def: 1500, min: 0, max: 20000, step: 100, unit: "W" }, { name: "yellow_w", kind: "int", def: 300, min: 0, max: 20000, step: 100, unit: "W" },
    { name: "cheap", kind: "number", def: 0.2, min: 0, max: 1, step: 0.01, unit: "€/kWh" }],
};
function extraValue(idea: string, value: ExtraValue) {
  return draft.value.extra_values?.[idea]?.[value.name] ?? value.def;
}
function setValue(idea: string, value: ExtraValue, raw: string) {
  let given: string | number | null = raw === "" ? null : value.kind === "time" ? raw : Number(raw);
  if (typeof given === "number" && (!Number.isFinite(given) || given < Number(value.min) || given > Number(value.max))) given = null;
  if (typeof given === "number" && value.kind === "int") given = Math.round(given);
  if (typeof given === "string" && (given < String(value.min) || given > String(value.max))) given = null;
  const all = { ...(draft.value.extra_values || {}) };
  const mine = { ...(all[idea] || {}) };
  if (given === null || given === value.def) delete mine[value.name]; else mine[value.name] = given;
  if (Object.keys(mine).length) all[idea] = mine; else delete all[idea];
  if (Object.keys(all).length) draft.value.extra_values = all; else delete draft.value.extra_values;
}
const photoFolder = computed({
  get: () => draft.value.photo_folder || "",
  set: (id: string) => { if (id) draft.value.photo_folder = id; else delete draft.value.photo_folder; },
});
const footballTeam = computed({
  get: () => draft.value.football_team || null,
  set: (team: Team | null) => { if (team) draft.value.football_team = team; else delete draft.value.football_team; },
});
// A6 the guests' Wi-Fi: the house's one (kachel_ideas.GuestWifi), its own route; the password is never shown, only
// whether one is kept – typed anew, it replaces it.
type Wifi = { ssid: string; security: string; hidden: boolean; password_set: boolean };
const WIFI_ROUTE = "kachel/guest_wifi";
const wifi = ref<Wifi | null>(null);
const wifiDraft = ref<Wifi & { password: string }>({ ssid: "", security: "WPA", hidden: false, password_set: false, password: "" });
const wifiChanged = computed(() => Boolean(wifi.value) && (wifiDraft.value.ssid !== wifi.value!.ssid || wifiDraft.value.security !== wifi.value!.security
  || wifiDraft.value.hidden !== wifi.value!.hidden || Boolean(wifiDraft.value.password)));
const wifiChoices = computed(() => (["WPA", "WEP", "nopass"] as const).map((v) => [v, t(`editor.kachel_functions.extras.guest_wifi.security_${v}`)] as [string, string]));
async function loadWifi() {
  wifi.value = null;
  if (!(scr.currentScreen?.kachel_extras || []).includes("guest_wifi")) return;
  try { wifi.value = await getJson<Wifi>(WIFI_ROUTE); wifiDraft.value = { ...wifi.value, password: "" }; } catch { wifi.value = null; }
}
watch(() => scr.currentScreen?.id, loadWifi, { immediate: true });
const extras = computed(() => EXTRAS.filter((idea) => (scr.currentScreen?.kachel_extras || []).includes(idea.key)));
function extraOn(idea: string, sub?: string) {
  const mine = draft.value.extras?.[idea] || {};
  return mine.on !== false && (!sub || mine[sub] !== false);
}
function setExtra(idea: string, sub: string | null, on: boolean) {
  const all = { ...(draft.value.extras || {}) };
  let mine = { ...(all[idea] || {}) };
  if (!sub) mine = on ? Object.fromEntries(Object.entries(mine).filter(([k]) => k !== "on")) : { on: false };
  else if (on) delete mine[sub]; else mine[sub] = false;
  if (Object.keys(mine).length) all[idea] = mine; else delete all[idea];
  if (Object.keys(all).length) draft.value.extras = all; else delete draft.value.extras;
}

// The topics at the left, each with its state in plain words; one that is not set up says so in red.
type Topic = "presence" | "controls" | "notices" | "warnings" | "night" | "moments" | "radio" | "energy" | "keys" | "extras";
const topic = ref<Topic>("presence");
watch(() => scr.currentScreen?.id, () => { topic.value = "presence"; });
const ICONS: Record<Topic, string> = { presence: "F0013", controls: "F0741", notices: "F009C", warnings: "F002A", night: "F0594", moments: "F059A", radio: "F0439", energy: "F0D9B", keys: "F11D9", extras: "F04D2" };
const topics = computed(() => {
  const list: { key: Topic; status: string; off: boolean }[] = [];
  const n = presence.value.length;
  list.push({ key: "presence", off: !n, status: n ? t("editor.kachel_functions.status.sensors", n) : "" });
  const ways = [...(draft.value.page_turn?.ways || []).map((w) => wayLabels.value[w] || w), ...(assistOn.value ? [t("editor.kachel_functions.status.assist")] : [])];
  list.push({ key: "controls", off: !ways.length, status: ways.join(", ") });
  const shown = WATCHED.filter((kind) => notice(kind)).map((kind) => noticeLabels.value[kind]);
  const pushed = sentDraft.value.length;
  list.push({ key: "notices", off: !shown.length && !pushed, status: [shown.join(", "),
    pushed ? t("editor.kachel_functions.status.sent", pushed) : ""].filter(Boolean).join(" · ") });
  list.push({ key: "warnings", off: !warnings.value.length, status: warnings.value.length ? t("editor.kachel_functions.status.sources", warnings.value.length) : "" });
  list.push({ key: "night", off: false, status: checked.value.length ? t("editor.kachel_functions.status.night_more", checked.value.length) : t("editor.kachel_functions.status.night_pages") });
  if (scr.currentScreen?.kachel_moments) {
    const moments = draft.value.moments;
    list.push({ key: "moments", off: !moments || moments.on === false, status: (moments?.people || []).map((p) => p.name).join(", ") || t("editor.kachel_functions.moments.on") });
  }
  if (scr.currentScreen?.kachel_radio) {
    const radio = draft.value.radio;
    const ready = Boolean(radio && radio.on !== false && radio.player && radio.stations?.length);
    list.push({ key: "radio", off: !ready, status: ready ? t("editor.kachel_functions.radio.status", radio!.stations!.length) : "" });
  }
  if (scr.currentScreen?.kachel_energy) {
    const { solar, car } = draft.value.energy || {};
    const cards = [solar && solar.on !== false && solar.now ? "solar" : "", car && car.on !== false && car.soc ? "car" : ""].filter(Boolean);
    list.push({ key: "energy", off: !cards.length, status: cards.map((card) => t(`editor.kachel_functions.energy.${card}.title`)).join(", ") });
  }
  if (keyed.value) {
    const keys = keysPanel.value?.summary;
    list.push({ key: "keys", off: Boolean(keys) && !keys!.set, status: keys ? t("editor.kachel_functions.status.keys", { set: keys.set, offered: keys.offered }) : "" });
  }
  if (extras.value.length) {
    const on = extras.value.filter((idea) => extraOn(idea.key)).length;
    list.push({ key: "extras", off: false, status: t("editor.kachel_functions.status.extras", { on, all: extras.value.length }) });
  }
  return list;
});
const topicTitle = (key: Topic) => t(`editor.kachel_functions.topics.${key}`);
// 0.3.31 (Philip 2026-12-16): the topics under three headings – using the tablet, what it tells, its keys and extras.
const TOPIC_SECTIONS: { section: string; topics: Topic[] }[] = [
  { section: "use", topics: ["presence", "moments", "radio", "energy", "controls", "night"] },
  { section: "hints", topics: ["notices", "warnings"] },
  { section: "more", topics: ["keys", "extras"] },
];
const topicSections = computed(() => TOPIC_SECTIONS.map((part) => ({ section: part.section,
  items: part.topics.map((key) => topics.value.find((item) => item.key === key)).filter((item): item is (typeof topics.value)[number] => Boolean(item)) }))
  .filter((part) => part.items.length));
// The extras in groups (as IDEEN.md has them); an idea's own settings open as a page of their own.
const openIdea = ref("");
watch(() => scr.currentScreen?.id, () => { openIdea.value = ""; });
watch(topic, () => { openIdea.value = ""; });
const hasDetail = (idea: { key: string; subs: string[] }) => idea.subs.length > 0 || Boolean(VALUES[idea.key]) || ["photo_frame", "football", "guest_wifi"].includes(idea.key);
/** The keys an idea needs that the tablet offers and that are not chosen yet. */
function missingKeys(idea: string) {
  const panel = keysPanel.value;
  if (!panel) return [];
  return (IDEA_KEYS[idea] || []).filter((key) => panel.offeredKeys.includes(key) && !panel.chosenKeys.includes(key));
}
function goKey(key: string) {
  topic.value = "keys";
  keysPanel.value?.showKey(key);
}
const extraGroups = computed(() => EXTRA_GROUPS.map((group) => {
  const ideas = group.ideas.map((key) => extras.value.find((idea) => idea.key === key)).filter((idea): idea is (typeof EXTRAS)[number] => Boolean(idea));
  return { group: group.group, ideas, on: ideas.filter((idea) => extraOn(idea.key)).length,
    missing: ideas.some((idea) => extraOn(idea.key) && missingKeys(idea.key).length > 0) };
}).filter((group) => group.ideas.length));
// The assistant's switch restarts the tablet's app: said only when it is about to change.
const assistFlips = computed(() => Boolean(view.value) && assistOn.value !== Boolean(view.value!.functions?.assist));
</script>

<template>
  <div v-if="view" class="kachel-functions" id="kachel-functions">
    <p v-if="scr.currentScreen?.kachel_bare" class="hint warn" data-functions="bare">{{ t("editor.kachel_bare.waiting") }}</p>
    <p v-else-if="view.online === false" class="hint" data-functions="away">{{ t("editor.kachel_bare.away") }}</p>
    <p v-else-if="!view.supported" class="hint warn" data-functions="unsupported">{{ t("editor.kachel_functions.unsupported") }}</p>

    <div class="kf-split">
      <nav class="kf-topics" role="tablist" :aria-label="t('editor.kachel_functions.title')">
        <template v-for="part in topicSections" :key="part.section">
        <span class="kf-section" :data-topic-section="part.section">{{ t(`editor.kachel_functions.topic_sections.${part.section}`) }}</span>
        <button v-for="item in part.items" :key="item.key" type="button" role="tab" class="kf-topic" :data-topic="item.key"
          :aria-selected="topic === item.key" :class="{ on: topic === item.key }" @click="topic = item.key">
          <span class="mdi kf-icon">{{ glyph(ICONS[item.key]) }}</span>
          <span class="kf-text"><span class="kf-name">{{ topicTitle(item.key) }}</span>
            <span class="kf-status" :class="{ off: item.off }" data-status>{{ item.off ? t("editor.kachel_functions.status.off") : item.status }}</span></span>
        </button>
        </template>
      </nav>

      <div class="kf-detail">
        <section v-show="topic === 'presence'" class="kf-card" data-function="presence">
          <h3><span class="mdi">{{ glyph(ICONS.presence) }}</span>{{ topicTitle("presence") }}</h3>
          <div v-for="id in presence" :key="id" class="kf-row kf-item">
            <span class="kf-label">{{ nameOf(id) }}<small class="kf-id">{{ id }}</small></span>
            <button type="button" class="kf-x" :aria-label="t('editor.kachel_functions.remove')" @click="dropSensor(id)">×</button>
          </div>
          <div v-if="presence.length < 4" class="kf-row">
            <EntitySelect id="kachel-presence-add" :model-value="''" :options="sensors" :placeholder="t('editor.kachel_functions.presence.add')"
              @update:model-value="(id: string) => id && addSensor(id)" />
          </div>
          <div v-if="device.off_when_the_room_is_empty" class="kf-row" data-device="off_when_the_room_is_empty">
            <span class="kf-label">{{ t("editor.kachel_functions.device.room_empty") }}</span>
            <UiSelect id="kachel-device-room-empty" :model-value="String(deviceDraft.off_when_the_room_is_empty ?? '')" :options="deviceChoices('off_when_the_room_is_empty')"
              :disabled="!device.off_when_the_room_is_empty.available" @update:model-value="(v: string) => deviceDraft.off_when_the_room_is_empty = v" />
          </div>
          <div v-if="device.screen_off_when_nobody_is_near" class="kf-row" data-device="screen_off_when_nobody_is_near">
            <span class="kf-label">{{ t("editor.kachel_functions.device.nobody_near") }}</span>
            <UiSelect id="kachel-device-nobody-near" :model-value="deviceDraft.screen_off_when_nobody_is_near === null || deviceDraft.screen_off_when_nobody_is_near === undefined
              ? '' : String(Math.round(Number(deviceDraft.screen_off_when_nobody_is_near)))" :options="minuteChoices('screen_off_when_nobody_is_near')"
              :disabled="!device.screen_off_when_nobody_is_near.available" @update:model-value="(v: string) => deviceDraft.screen_off_when_nobody_is_near = Number(v)" />
          </div>
          <template v-if="roomSensors">
            <h4 class="kf-sub" data-presence="rooms">{{ t("editor.kachel_functions.presence.rooms_title") }}</h4>
            <div v-for="room in rooms" :key="room" class="kf-row kf-item">
              <span class="kf-label">{{ room }}</span>
              <button type="button" class="kf-x" :aria-label="t('editor.kachel_functions.remove')" @click="dropRoom(room)">×</button>
            </div>
            <p v-if="!rooms.length" class="kf-need">{{ t("editor.kachel_functions.presence.rooms") }}</p>
            <div v-if="rooms.length < MAX_ROOMS" class="kf-row">
              <UiSelect id="kachel-presence-room" :model-value="''" :options="roomChoices"
                :placeholder="t('editor.kachel_functions.presence.add_room')" @update:model-value="(room: string) => room && addRoom(room)" />
            </div>
          </template>
        </section>

        <section v-show="topic === 'controls'" class="kf-card" data-function="controls">
          <h3><span class="mdi">{{ glyph(ICONS.controls) }}</span>{{ topicTitle("controls") }}</h3>
          <div class="kf-row" data-function="page_turn">
            <span class="kf-label">{{ t("editor.kachel_functions.page_turn.title") }}</span>
            <div class="seg" role="group">
              <button v-for="way in PAGE_WAYS" :key="way" type="button" :data-way="way" :aria-pressed="(draft.page_turn?.ways || []).includes(way) ? 'true' : 'false'"
                @click="toggleWay('page_turn', way)">{{ wayLabels[way] }}</button>
            </div>
          </div>
          <div v-if="device.turn_pages_with" class="kf-row kf-indent" data-device="turn_pages_with">
            <span class="kf-label">{{ t("editor.kachel_functions.device.turn_now") }}</span>
            <UiSelect id="kachel-device-turn" :model-value="String(deviceDraft.turn_pages_with ?? '')" :options="deviceChoices('turn_pages_with')"
              :disabled="!device.turn_pages_with.available" @update:model-value="(v: string) => deviceDraft.turn_pages_with = v" />
          </div>
          <div data-function="assist">
            <div class="kf-row">
              <span class="kf-label">{{ t("editor.kachel_functions.assist.title") }}</span>
              <button type="button" class="switch kachel-switch" role="switch" :aria-checked="assistOn ? 'true' : 'false'" :aria-label="t('editor.kachel_functions.assist.title')"
                @click="setAssist(!assistOn)"></button>
            </div>
            <p v-if="assistFlips" class="kf-need" data-assist="restart">{{ t("editor.kachel_functions.assist.restart") }}</p>
            <template v-if="assistOn">
              <div class="kf-row kf-indent">
                <span class="kf-label">{{ t("editor.kachel_functions.assist.start") }}</span>
                <div class="seg" role="group">
                  <button v-for="way in ASSIST_WAYS" :key="way" type="button" :data-way="way" :aria-pressed="(draft.assist?.ways || []).includes(way) ? 'true' : 'false'"
                    @click="toggleWay('assist', way)">{{ wayLabels[way] }}</button>
                </div>
              </div>
              <div v-if="view.assistant" class="kf-row kf-indent kachel-assistant" data-assistant>
                <span class="kf-label">{{ t("editor.kachel_functions.assist.pipeline") }}</span>
                <UiSelect id="kachel-assistant" :model-value="assistant" :options="assistantChoices" @update:model-value="(v: string) => assistant = v" />
              </div>
              <p v-else class="kf-need">{{ t("editor.kachel_functions.assist.pipeline_later") }}</p>
            </template>
          </div>
        </section>

        <section v-show="topic === 'notices'" class="kf-card" data-function="notices">
          <h3><span class="mdi">{{ glyph(ICONS.notices) }}</span>{{ topicTitle("notices") }}</h3>
          <h4 class="kf-sub" data-notices="watched">{{ t("editor.kachel_functions.notices.watched") }}</h4>
          <div v-for="kind in WATCHED" :key="kind" class="kf-row kachel-notice" :data-notice="kind">
            <span class="kf-label">{{ noticeLabels[kind] }}<small v-if="notice(kind)" class="kf-id">{{ notice(kind) }}</small></span>
            <EntitySelect v-if="lists.notices[kind].length || notice(kind)" :id="`kachel-notice-${kind}`" :model-value="notice(kind)"
              :options="[['', t('editor.kachel_functions.none')], ...lists.notices[kind]]" @update:model-value="(id: string) => setNotice(kind, id)" />
            <small v-else class="kf-id kf-none" :title="t('editor.kachel_functions.nothing_fits')">{{ t("editor.kachel_functions.nothing_found") }}</small>
          </div>
          <div class="kf-row" data-notice="missed">
            <span class="kf-label">{{ t("editor.kachel_functions.notices.missed") }}</span>
            <button type="button" class="switch" role="switch" :aria-checked="draft.notices?.missed ? 'true' : 'false'"
              :aria-label="t('editor.kachel_functions.notices.missed')" @click="setNotice('missed', !draft.notices?.missed)"></button>
          </div>
          <template v-if="sent">
            <h4 class="kf-sub" data-notices="sent">{{ t("editor.kachel_functions.notices.sent_title") }}</h4>
            <div v-for="kind in sent.all" :key="kind" class="kf-row" :data-sent-row="kind">
              <span class="kf-label">{{ t(`editor.kachel_notices.kinds.${kind}`) }}</span>
              <button type="button" class="switch" role="switch" :data-sent="kind" :aria-checked="sends(kind) ? 'true' : 'false'"
                :aria-label="t(`editor.kachel_notices.kinds.${kind}`)" @click="toggleSent(kind)"></button>
            </div>
          </template>
        </section>

        <section v-show="topic === 'warnings'" class="kf-card" data-function="warnings">
          <h3><span class="mdi">{{ glyph(ICONS.warnings) }}</span>{{ topicTitle("warnings") }}</h3>
          <div data-notice="weather">
            <template v-if="lists.notices.weather.length || warnings.length">
              <div data-warnings>
                <div v-for="id in warnings" :key="id" class="kf-row kf-item">
                  <span class="kf-label">{{ nameOf(id) }}<small class="kf-id">{{ id }}</small></span>
                  <button type="button" class="kf-x" :aria-label="t('editor.kachel_functions.remove')" @click="dropWarning(id)">×</button>
                </div>
              </div>
              <div v-if="warnings.length < MAX_WARNINGS" class="kf-row">
                <EntitySelect id="kachel-notice-weather" :model-value="''" :options="warningChoices"
                  :placeholder="t('editor.kachel_functions.add')" @update:model-value="(id: string) => id && addWarning(id)" />
              </div>
            </template>
            <p v-else class="kf-need">{{ t("editor.kachel_functions.notices.weather_hint") }}</p>
          </div>
        </section>

        <section v-show="topic === 'night'" class="kf-card" data-function="check">
          <h3><span class="mdi">{{ glyph(ICONS.night) }}</span>{{ topicTitle("night") }}</h3>
          <div class="kf-row kf-item"><span class="kf-label kf-muted">{{ t("editor.kachel_functions.check.pages") }}</span></div>
          <div v-for="id in checked" :key="id" class="kf-row kf-item">
            <span class="kf-label">{{ nameOf(id) }}<small class="kf-id">{{ id }}</small></span>
            <button type="button" class="kf-x" :aria-label="t('editor.kachel_functions.remove')" @click="dropCheck(id)">×</button>
          </div>
          <div v-if="checked.length < MAX_CHECK" class="kf-row">
            <EntitySelect id="kachel-check-add" :model-value="''" :options="checkChoices"
              :placeholder="t('editor.kachel_functions.check.add')" @update:model-value="(id: string) => id && addCheck(id)" />
          </div>
        </section>

        <section v-if="scr.currentScreen?.kachel_moments" v-show="topic === 'moments'" class="kf-card" data-function="moments">
          <h3><span class="mdi">{{ glyph(ICONS.moments) }}</span>{{ topicTitle("moments") }}</h3>
          <MomentsPanel v-model="draft.moments" />
        </section>

        <section v-if="scr.currentScreen?.kachel_radio" v-show="topic === 'radio'" class="kf-card" data-function="radio">
          <h3><span class="mdi">{{ glyph(ICONS.radio) }}</span>{{ topicTitle("radio") }}</h3>
          <RadioPanel v-model="draft.radio" :open="topic === 'radio'" />
        </section>

        <section v-if="scr.currentScreen?.kachel_energy" v-show="topic === 'energy'" class="kf-card" data-function="energy">
          <h3><span class="mdi">{{ glyph(ICONS.energy) }}</span>{{ topicTitle("energy") }}</h3>
          <EnergyPanel v-model="draft.energy" />
        </section>

        <section v-if="extras.length" v-show="topic === 'extras'" class="kf-card" data-function="extras">
          <h3><span class="mdi">{{ glyph(ICONS.extras) }}</span>{{ topicTitle("extras") }}</h3>
          <div v-show="!openIdea" data-extras="list">
            <KachelGroup v-for="group in extraGroups" :key="group.group" :id="`extras-${group.group}`" :warn="group.missing"
              :title="t(`editor.kachel_functions.extra_groups.${group.group}`)" :status="t('editor.kachel_functions.status.extras', { on: group.on, all: group.ideas.length })">
              <div v-for="idea in group.ideas" :key="idea.key" class="kf-row" :data-extra="idea.key">
                <span class="kf-label">{{ t(`editor.kachel_functions.extras.${idea.key}.title`) }}<small class="kf-id">{{ t(`editor.kachel_functions.extras.${idea.key}.about`) }}</small>
                  <button v-for="key in extraOn(idea.key) ? missingKeys(idea.key).slice(0, 1) : []" :key="key" type="button" class="kf-link kf-need" :data-missing="key"
                    @click="goKey(key)">{{ t("editor.kachel_functions.extras_key_missing") }}</button></span>
                <button v-if="hasDetail(idea)" type="button" class="btn quiet mini" :data-open="idea.key" @click="openIdea = idea.key">{{ t("editor.kachel_functions.extras_open") }}</button>
                <span v-else></span>
                <button type="button" class="switch" role="switch" :aria-checked="extraOn(idea.key) ? 'true' : 'false'"
                  :aria-label="t(`editor.kachel_functions.extras.${idea.key}.title`)" @click="setExtra(idea.key, null, !extraOn(idea.key))"></button>
              </div>
            </KachelGroup>
          </div>
          <div v-for="idea in extras" v-show="openIdea === idea.key" :key="idea.key" class="kf-page" :data-idea-page="idea.key">
            <h4 class="kf-back-row"><button type="button" class="kf-back" :aria-label="t('editor.kachel_functions.back')" @click="openIdea = ''">
              <span class="mdi">{{ glyph("F004D") }}</span></button>{{ t(`editor.kachel_functions.extras.${idea.key}.title`) }}</h4>
            <p class="kf-id">{{ t(`editor.kachel_functions.extras.${idea.key}.about`) }}</p>
            <div v-for="sub in idea.subs" :key="sub" class="kf-row kf-indent" :class="{ 'kf-muted': !extraOn(idea.key) }" :data-extra="`${idea.key}.${sub}`">
              <span class="kf-label">{{ t(`editor.kachel_functions.extras.${idea.key}.${sub}`) }}</span>
              <button type="button" class="switch" role="switch" :aria-checked="extraOn(idea.key, sub) ? 'true' : 'false'" :disabled="!extraOn(idea.key)"
                :aria-label="t(`editor.kachel_functions.extras.${idea.key}.${sub}`)" @click="setExtra(idea.key, sub, !extraOn(idea.key, sub))"></button>
            </div>
            <div v-for="value in VALUES[idea.key] || []" :key="value.name" class="kf-row kf-indent" :class="{ 'kf-muted': !extraOn(idea.key) }" :data-extra="`${idea.key}.${value.name}`">
              <label class="kf-label" :for="`extra-${idea.key}-${value.name}`">{{ t(`editor.kachel_functions.extras.${idea.key}.${value.name}`) }}</label>
              <span class="kf-value">
                <input :id="`extra-${idea.key}-${value.name}`" class="kf-input" :type="value.kind === 'time' ? 'time' : 'number'" :min="value.min" :max="value.max"
                  :step="value.step || 1" :value="extraValue(idea.key, value)" :disabled="!extraOn(idea.key)"
                  @change="setValue(idea.key, value, ($event.target as HTMLInputElement).value)" />
                <span v-if="value.unit" class="kf-unit">{{ value.unit }}</span>
              </span>
            </div>
            <div v-if="idea.key === 'photo_frame'" class="kf-row kf-indent kf-block" data-extra="photo_frame.folder">
              <span class="kf-label">{{ t("editor.kachel_functions.extras.photo_frame.folder") }}</span>
              <PhotoFolderPicker v-model="photoFolder" />
            </div>
            <div v-if="idea.key === 'football'" class="kf-row kf-indent kf-block" data-extra="football.team">
              <span class="kf-label">{{ t("editor.kachel_functions.extras.football.team") }}</span>
              <FootballTeamPicker v-model="footballTeam" :open="openIdea === 'football'" :disabled="!extraOn('football')" />
            </div>
            <template v-if="idea.key === 'guest_wifi' && wifi">
              <div class="kf-row kf-indent" data-extra="guest_wifi.ssid">
                <label class="kf-label" for="guest-wifi-ssid">{{ t("editor.kachel_functions.extras.guest_wifi.ssid") }}</label>
                <input id="guest-wifi-ssid" v-model.trim="wifiDraft.ssid" class="kf-input kf-wide" maxlength="32" autocomplete="off" />
              </div>
              <div class="kf-row kf-indent" data-extra="guest_wifi.security">
                <span class="kf-label">{{ t("editor.kachel_functions.extras.guest_wifi.security") }}</span>
                <UiSelect id="guest-wifi-security" v-model="wifiDraft.security" :options="wifiChoices" />
              </div>
              <div v-if="wifiDraft.security !== 'nopass'" class="kf-row kf-indent" data-extra="guest_wifi.password">
                <label class="kf-label" for="guest-wifi-password">{{ t("editor.kachel_functions.extras.guest_wifi.password") }}</label>
                <input id="guest-wifi-password" v-model="wifiDraft.password" class="kf-input kf-wide" type="password" maxlength="63" autocomplete="new-password"
                  :placeholder="wifi.password_set ? t('editor.kachel_functions.extras.guest_wifi.password_kept') : ''" />
              </div>
              <div class="kf-row kf-indent" data-extra="guest_wifi.hidden">
                <span class="kf-label">{{ t("editor.kachel_functions.extras.guest_wifi.hidden") }}</span>
                <button type="button" class="switch" role="switch" :aria-checked="wifiDraft.hidden ? 'true' : 'false'"
                  :aria-label="t('editor.kachel_functions.extras.guest_wifi.hidden')" @click="wifiDraft.hidden = !wifiDraft.hidden"></button>
              </div>
            </template>
          </div>
        </section>

        <section v-if="keyed" v-show="topic === 'keys'" class="kf-card" data-function="keys">
          <h3><span class="mdi">{{ glyph(ICONS.keys) }}</span>{{ topicTitle("keys") }}</h3>
          <KachelSourcesPanel ref="keysPanel" embedded />
        </section>
      </div>
    </div>

    <div class="kachel-functions-bar">
      <span class="hint" data-functions="state">{{ changed ? t("editor.kachel_functions.unsaved") : view.delivered ? t("editor.kachel_functions.delivered") : t("editor.kachel_functions.waiting") }}</span>
      <button v-if="changed" type="button" class="btn" id="kachel-functions-discard" :disabled="busy" @click="discard">{{ t("editor.kachel_functions.discard") }}</button>
      <button type="button" class="btn primary" id="kachel-functions-save" :disabled="!changed || busy" @click="save">{{ t("editor.kachel_functions.save") }}</button>
    </div>
  </div>
</template>

<style scoped>
.kachel-functions { display: grid; gap: 14px; max-width: 1000px; padding-bottom: 8px; }
.kf-split { display: grid; grid-template-columns: minmax(220px, 300px) 1fr; gap: 16px; align-items: start; }
.kf-topics { display: grid; gap: 2px; padding: 6px; background: var(--surface); border: 1px solid var(--line); border-radius: 16px; }
.kf-topic { display: flex; gap: 12px; align-items: flex-start; text-align: left; padding: 11px 12px; border: 0; border-radius: 12px;
  background: none; color: var(--ink); cursor: pointer; font: inherit; }
.kf-topic:hover { background: var(--surface-2); }
.kf-topic.on { background: var(--accent-soft); }
.kf-icon { font-size: 20px; line-height: 1.1; color: var(--muted); }
.kf-topic.on .kf-icon { color: var(--accent); }
.kf-text { display: grid; }
.kf-name { font-weight: 600; }
.kf-status { font-size: 12.5px; color: var(--ink); }
.kf-status.off, .kf-need { color: var(--danger, #d0473a); }
.kf-status.off { font-weight: 600; }
.kf-detail { min-width: 0; }
.kf-card { background: var(--surface); border: 1px solid var(--line); border-radius: 16px; padding: 16px 20px; }
.kf-card h3 { display: flex; gap: 10px; align-items: center; margin: 0 0 6px; font-size: 17px; }
.kf-card h3 .mdi { color: var(--accent); font-size: 20px; }
.kf-sub { margin: 14px 0 0; font-size: 13px; color: var(--muted); font-weight: 600; }
.kf-row { display: grid; grid-template-columns: 1fr auto auto; align-items: center; gap: 14px; padding: 10px 0; border-bottom: 1px solid var(--line); }
.kf-row:last-child { border-bottom: 0; }
.kf-row > :deep(.ui-select), .kf-row > select { min-width: 200px; }
.kf-row:has(> :only-child) { grid-template-columns: 1fr; }
.kf-head { padding: 0 0 4px; border-bottom: 0; font-size: 12px; color: var(--muted); }
.kf-col { min-width: 200px; }
.kf-sent { width: 64px; display: flex; justify-content: center; }
.kf-head .kf-sent { width: 64px; text-align: center; }
.kf-label { font-weight: 500; display: grid; }
.kf-muted { color: var(--muted); font-weight: 400; }
.kf-id { color: var(--muted); opacity: 0.8; font-size: 11.5px; font-weight: 400; }
.kf-indent { padding-left: 16px; }
.kf-section { display: block; padding: 10px 12px 2px; font-size: 11.5px; font-weight: 600; letter-spacing: .04em; text-transform: uppercase; color: var(--muted); }
.kf-link { border: 0; background: none; padding: 2px 0 0; font: inherit; font-size: 12.5px; text-align: left; cursor: pointer; }
.kf-back-row { display: flex; align-items: center; gap: 10px; margin: 4px 0; font-size: 15px; }
.kf-back { width: 30px; height: 30px; border-radius: 50%; border: 0; background: var(--surface-2); color: var(--ink); display: grid; place-items: center; font-size: 17px; cursor: pointer; }
.kf-block { grid-template-columns: 1fr; }
.kf-value { display: flex; align-items: center; gap: 6px; }
.kf-input { min-width: 90px; padding: 6px 8px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); color: var(--ink); font: inherit; }
.kf-wide { min-width: 200px; }
.kf-unit { color: var(--muted); font-size: 12.5px; }
.kf-need { font-size: 12.5px; margin: 4px 0; }
.kf-none { font-size: 12.5px; min-width: 200px; }
.kf-x { border: 0; background: none; color: var(--muted); font-size: 18px; cursor: pointer; padding: 0 4px; }
.kachel-functions-bar { position: sticky; bottom: 0; z-index: 2; display: flex; align-items: center; justify-content: flex-end; gap: 14px;
  padding: 12px 16px; background: var(--surface); border: 1px solid var(--line); border-radius: 14px; }
@media (max-width: 720px) { .kf-split { grid-template-columns: 1fr; } }
</style>
