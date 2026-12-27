// Kachel Manager 0.3.31: the long lists in groups (Philip, 2026-12-16: "still far too long lists of settings, work more
// with groups and sub-menus"; proposal postfach …-einstellungen-gruppieren-vorschlag.md). Only how they are shown:
// nothing stored or sent changes.

/** The groups of the keys (Functions → Keys), in their order; "other" takes what no group names. */
export const KEY_GROUPS = ["house", "energy", "family", "other"] as const;
export type KeyGroup = (typeof KEY_GROUPS)[number];
// The living room's keys by name (wohnzimmer-app's hello); a key not named here goes by its first domain.
const BY_KEY: Record<string, KeyGroup> = {
  garage: "house", door_lock: "house", window_open: "house", door_cam: "house",
  car_mode: "energy", car_tracker: "energy", car_climate: "energy", outside_temp: "energy", charge_plan: "energy",
  pv_grid: "energy", pv_tariff: "energy", car_energy: "energy",
  shopping: "family", birthdays: "family", duty_log: "family",
};
const BY_DOMAIN: Record<string, KeyGroup> = {
  cover: "house", lock: "house", camera: "house", binary_sensor: "house", valve: "house",
  climate: "energy", device_tracker: "energy",
  todo: "family", calendar: "family", person: "family",
};
export function keyGroup(source: { key: string; domains: string[] }): KeyGroup {
  // B7: the parcels' calendars (parcel_cal, parcel_cal_2, …) go with the front door.
  if (/^parcel_cal(_\d+)?$/.test(source.key)) return "house";
  return BY_KEY[source.key] || BY_DOMAIN[source.domains[0]] || "other";
}

/** The groups of the extras (Functions → Extras), as IDEEN.md has them. */
export const EXTRA_GROUPS: { group: string; ideas: string[] }[] = [
  { group: "everyday", ideas: ["morning", "leave", "shopping", "bins_eve", "birthdays", "guest_wifi"] },
  { group: "house", ideas: ["window_open", "door_cam", "welcome_back", "rain_soon", "parcel_brief", "good_night", "bath_busy"] },
  { group: "energy", ideas: ["pv_light", "charge_plan", "month_review"] },
  { group: "tablet", ideas: ["photo_frame", "football", "news", "card_bins", "card_warning", "card_house", "card_trip"] },
];
/** The keys an idea needs on the tablet (its sources): one not chosen is said in the idea's line. */
export const IDEA_KEYS: Record<string, string[]> = {
  shopping: ["shopping"], birthdays: ["birthdays"], window_open: ["window_open"], door_cam: ["door_cam"],
  bath_busy: ["bath_busy"],
  pv_light: ["pv_grid", "pv_tariff"], charge_plan: ["charge_plan"], parcel_brief: ["parcel_cal"],
};

/** The tablet's screen settings (kachel_device.SECTIONS "screen") in sub-groups instead of 17 rows. */
export const SCREEN_GROUPS: { group: string; keys: string[] }[] = [
  { group: "light", keys: ["screen", "screen_power", "dim_after_idle"] },
  { group: "night", keys: ["night_mode", "night_hours", "night_starts", "night_ends", "weekend_night_starts", "weekend_night_ends"] },
  { group: "look", keys: ["text_size", "clock_format", "theme_mode", "language"] },
  { group: "lock", keys: ["settings_lock", "pin", "pin_set"] },
];
/** The updates' rows always shown; the rest under "Details". */
export const UPDATE_MAIN = ["firmware", "update_automatically", "check_for_updates"];
/** The battery's readings, said in one line above its switches. */
export const BATTERY_READINGS = ["battery_level", "charger_connected", "battery_charging", "battery_care"];

/** Rows of a section in its sub-groups: each group's rows in the section's order, what no group names in "other". */
export function grouped<R extends { key: string }>(rows: R[], groups: { group: string; keys: string[] }[]) {
  const out = groups.map((g) => ({ group: g.group, rows: rows.filter((row) => g.keys.includes(row.key)) }));
  const named = new Set(groups.flatMap((g) => g.keys));
  out.push({ group: "other", rows: rows.filter((row) => !named.has(row.key)) });
  return out.filter((g) => g.rows.length);
}
