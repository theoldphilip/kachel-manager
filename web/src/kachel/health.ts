// Kachel Manager: what the health card (HealthCard.vue) reads from screen_manager/app/kachel_health.py, and how it says a time.
import { t } from "../i18n";

export type Health = {
  // Kachel light (an Android app): no battery or Wi-Fi rejoin readings at all, its channel does nothing.
  app?: boolean;
  online: boolean; last_boot: number | null; uptime: number | null; history: boolean; days: number; outages: number | null;
  offline: number | null; last_outage: number | null; restarts: number | null; battery: number | null; wifi: number | null; rejoins?: number | null;
  version: string | null; channel: string | null; test: boolean; quiet_hours: number | null; ready_hours: number; ready: boolean;
};

/** "3 d 4 h", "5 h 12 min", "8 min". */
export function span(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "–";
  const minutes = Math.floor(seconds / 60), hours = Math.floor(minutes / 60), days = Math.floor(hours / 24);
  if (days) return `${days} ${t("editor.kachel_health.d")} ${hours % 24} ${t("editor.kachel_health.h")}`;
  if (hours) return `${hours} ${t("editor.kachel_health.h")} ${minutes % 60} ${t("editor.kachel_health.min")}`;
  return `${minutes} ${t("editor.kachel_health.min")}`;
}
