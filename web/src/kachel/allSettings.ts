// Kachel Manager: every setting of a device as its own menu has it (screen_manager/app/kachel_settings.py): what the
// page draws and searches. No Vue here, so the search is tested by itself.

export type SettingsRow = {
  id: string; group: string; section: string; label: string; sub: string; kind: "switch" | "choice" | "step";
  on: boolean; value: string; options?: string[]; current?: number; here: boolean;
};
export type SettingsReport = { available: boolean; groups: { id: string; label: string }[]; rows: SettingsRow[] };
/** A row of the Device page's own (kachel_device.py), which the search finds as well and leads to. */
export type ExtraRow = { key: string; label: string; group: string };

export const GROUP_ICONS: Record<string, { icon: string; color: string }> = {
  auto: { icon: "F0068", color: "#1a8fbf" }, screen: { icon: "F00DF", color: "#c79400" }, night: { icon: "F0594", color: "#5c5fc7" },
  saver: { icon: "F02F9", color: "#2a9d62" }, pages: { icon: "F0570", color: "#2196f3" }, notices: { icon: "F009A", color: "#ef6c00" },
  voice: { icon: "F036C", color: "#8e44ad" }, sound: { icon: "F057E", color: "#009688" }, network: { icon: "F05A9", color: "#3f51b5" },
  device: { icon: "F04F6", color: "#607d8b" },
};

/** The Device page's rows a category shows under the device's own: what only Home Assistant's entities have. */
export const GROUP_EXTRAS: Record<string, { only: string; keys?: string[] }[]> = {
  screen: [{ only: "screen", keys: ["screen", "language"] }],
  night: [{ only: "screen", keys: ["night_mode", "night_starts", "night_ends", "weekend_night_starts", "weekend_night_ends"] }],
  network: [{ only: "screen", keys: ["pin"] }],
  device: [{ only: "updates", keys: ["firmware", "check_for_updates", "update_automatically", "update_status", "other_slot_version", "update_outcome"] },
    { only: "battery" }, { only: "android" }],
};
export function extraGroup(section: string, key: string) {
  return Object.keys(GROUP_EXTRAS).find((group) => GROUP_EXTRAS[group].some((e) => e.only === section && (!e.keys || e.keys.includes(key))));
}

/** Words as the search compares them: small, ä as a and ß as ss, so "grosse" and "Größe" meet. */
export const folded = (text: string) => text.toLowerCase().replace(/ß/g, "ss").normalize("NFD").replace(/[\u0300-\u036f]/g, "");

/** The rows every word of `query` is in, the ones named so first, then by explanation, heading and choices. */
export function searched(report: SettingsReport, query: string): SettingsRow[] {
  const words = folded(query).split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const names = Object.fromEntries(report.groups.map((g) => [g.id, g.label]));
  const rank = (row: SettingsRow) => {
    const fields = [row.label, row.sub, `${row.section} ${names[row.group] || ""}`, (row.options || []).join(" ")].map(folded);
    let worst = 0;
    for (const word of words) {
      const at = fields.findIndex((field) => field.includes(word));
      if (at < 0) return -1;
      worst = Math.max(worst, at === 0 && fields[0].startsWith(word) ? 0 : at + 1);
    }
    return worst;
  };
  return report.rows.map((row, i) => ({ row, i, r: rank(row) })).filter((x) => x.r >= 0).sort((a, b) => a.r - b.r || a.i - b.i).map((x) => x.row);
}

/** A stepper with a known end is a slider: "80 %" of 100, "12 von 30" of 30. */
export function slider(row: SettingsRow): { now: number; max: number } | null {
  if (row.kind !== "step") return null;
  const percent = /^(\d+)\s*%$/.exec(row.value);
  if (percent) return Number(percent[1]) <= 100 ? { now: Number(percent[1]), max: 100 } : null;
  const of = /^(\d+) (?:of|von) (\d+)$/.exec(row.value);
  return of ? { now: Number(of[1]), max: Number(of[2]) } : null;
}
