<script setup lang="ts">
// Kachel Manager: "Set up Kachel light" (plan "Kachel light einrichten im KM", L2: read only). The tablet hangs by USB at
// this PC; the page checks the browser (HTTPS, WebUSB), shows the release the add-on fetched and checked
// (screen_manager/app/kachel_light.py), says how to prepare the tablet, and reads it over adb: model, Android, accounts,
// device owner, Kachel light and its kiosk, location, switched-off packages (what `kiosk.sh status` shows). Nothing is
// written in this stage; setting up comes once reading worked on the real SM-X130.
import { computed, onMounted, ref } from "vue";
import { getJson } from "../api";
import { editorLanguage, t } from "../i18n";
import { browserCheck } from "./installer";
import { readStatus, verdict, type LightApp, type LightStatus } from "./adb";

type Careful = { package: string; effect: Record<string, string> };
type View = {
  app: LightApp; signer: string; ready: boolean; error: string | null; never: string[];
  version?: string; code?: number; apk?: string; sha256?: string; size?: number; schemes?: string[];
  lists?: { safe: string[]; careful: Careful[]; dropped: string[] } | null;
};

const view = ref<View | null>(null);
const failed = ref("");
const loading = ref(false);
const browser = browserCheck(window);
const busy = ref(false);
const status = ref<LightStatus | null>(null);
const readError = ref("");
const log = ref<string[]>([]);

async function load(refresh = false) {
  loading.value = true; failed.value = "";
  try { view.value = await getJson<View>(`kachel/light${refresh ? "?refresh=1" : ""}`); } catch (error: any) { failed.value = error.message; }
  finally { loading.value = false; }
}
onMounted(() => load());

const mb = (bytes?: number) => (bytes ? `${(bytes / 1048576).toFixed(1)} MB` : "");
const effect = (c: Careful) => c.effect[editorLanguage().slice(0, 2)] || c.effect.de || c.effect.en || "";
const judged = computed(() => (status.value && view.value ? verdict(status.value, view.value.app) : null));
const newer = computed(() => Boolean(status.value?.version?.code && view.value?.code && view.value.code > status.value.version.code));

async function check() {
  if (!view.value) return;
  busy.value = true; status.value = null; readError.value = ""; log.value = [];
  const say = (line: string) => { log.value = [...log.value.slice(-299), line]; };
  let link = null;
  try {
    const { connect, AdbConnectError } = await import("./adb-webusb");
    try {
      link = await connect();
    } catch (error: any) {
      readError.value = error instanceof AdbConnectError && error.reason !== "other"
        ? t(`editor.kachel_light_setup.connect.${error.reason}`) : String(error?.message || error);
      return;
    }
    say(`# ${link.serial}`);
    status.value = await readStatus(link, view.value.app, say);
  } catch (error: any) {
    readError.value = String(error?.message || error);
  } finally {
    if (link) await link.close().catch(() => {});
    busy.value = false;
  }
}

function saveLog() {
  const blob = new Blob([log.value.join("\n") + "\n"], { type: "text/plain" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "kachel-light-pruefen.txt";
  a.click();
  URL.revokeObjectURL(a.href);
}
</script>

<template>
  <section class="kachel-install settings" id="kachel-light-setup">
    <h1>{{ t("editor.kachel_light_setup.title") }}</h1>
    <p class="hint">{{ t("editor.kachel_light_setup.intro") }}</p>

    <div class="set-card" data-light="browser">
      <h4>{{ t("editor.kachel_install.browser.title") }}</h4>
      <p v-if="!browser.secure" class="hint warn" data-browser="insecure">{{ t("editor.kachel_install.browser.insecure") }}</p>
      <p v-else-if="!browser.usb" class="hint warn" data-browser="no-usb">{{ t("editor.kachel_install.browser.no_usb") }}</p>
      <p v-else class="hint" data-browser="ok">{{ t("editor.kachel_install.browser.ok") }}</p>
    </div>

    <div class="set-card" data-light="release">
      <h4>{{ t("editor.kachel_light_setup.release.title") }}</h4>
      <p v-if="failed" class="hint warn">{{ failed }}</p>
      <p v-else-if="!view" class="hint">{{ t("editor.kachel_light_setup.release.loading") }}</p>
      <template v-else>
        <p v-if="view.ready" data-release="ok"><b>Kachel light {{ view.version }}</b> · {{ mb(view.size) }} ·
          {{ t("editor.kachel_light_setup.release.checked", { schemes: (view.schemes || []).join(", ") }) }}</p>
        <p v-else class="hint warn" data-release="error">{{ t("editor.kachel_light_setup.release.error", { error: view.error || "" }) }}</p>
        <p class="hint mono" :title="view.signer">{{ t("editor.kachel_light_setup.release.signer") }} {{ view.signer.slice(0, 8) }}…{{ view.signer.slice(-8) }}</p>
        <template v-if="view.ready">
          <p v-if="!view.lists" class="hint" data-lists="none">{{ t("editor.kachel_light_setup.lists.none") }}</p>
          <details v-else data-lists="ok">
            <summary>{{ t("editor.kachel_light_setup.lists.summary", { safe: view.lists.safe.length, careful: view.lists.careful.length }) }}</summary>
            <p class="hint">{{ t("editor.kachel_light_setup.lists.safe") }}</p>
            <ul class="mono small"><li v-for="p in view.lists.safe" :key="p">{{ p }}</li></ul>
            <p class="hint">{{ t("editor.kachel_light_setup.lists.careful") }}</p>
            <ul class="small"><li v-for="c in view.lists.careful" :key="c.package"><span class="mono">{{ c.package }}</span> – {{ effect(c) }}</li></ul>
            <p v-if="view.lists.dropped.length" class="hint" data-lists="dropped">
              {{ t("editor.kachel_light_setup.lists.dropped") }} <span class="mono">{{ view.lists.dropped.join(", ") }}</span></p>
          </details>
        </template>
        <button type="button" class="btn" id="kachel-light-refresh" :disabled="loading" @click="load(true)">{{ t("editor.kachel_light_setup.release.refresh") }}</button>
      </template>
    </div>

    <div class="set-card" data-light="prepare">
      <h4>{{ t("editor.kachel_light_setup.prepare.title") }}</h4>
      <ol class="install-steps">
        <li>{{ t("editor.kachel_light_setup.prepare.reset") }}</li>
        <li>{{ t("editor.kachel_light_setup.prepare.no_accounts") }}</li>
        <li>{{ t("editor.kachel_light_setup.prepare.debugging") }}</li>
        <li>{{ t("editor.kachel_light_setup.prepare.power") }}</li>
        <li>{{ t("editor.kachel_light_setup.prepare.allow") }}</li>
      </ol>
      <p class="hint">{{ t("editor.kachel_light_setup.prepare.pc") }}</p>
    </div>

    <div class="set-card" data-light="check">
      <h4>{{ t("editor.kachel_light_setup.check.title") }}</h4>
      <p class="hint">{{ t("editor.kachel_light_setup.check.hint") }}</p>
      <button type="button" class="btn primary" id="kachel-light-check" :disabled="busy || !browser.usb || !view" @click="check">
        {{ busy ? t("editor.kachel_light_setup.check.busy") : t("editor.kachel_light_setup.check.start") }}</button>
      <p v-if="readError" class="hint warn" data-check="error">{{ readError }}</p>
      <template v-if="status && judged">
        <table class="install-table" data-check="status">
          <tbody>
            <tr data-row="device"><th>{{ t("editor.kachel_light_setup.row.device") }}</th><td>{{ status.model }} ({{ status.device }})</td></tr>
            <tr data-row="android"><th>Android</th><td>{{ status.android }} (SDK {{ status.sdk }}) · {{ status.build }}</td></tr>
            <tr data-row="accounts"><th>{{ t("editor.kachel_light_setup.row.accounts") }}</th>
              <td>{{ status.accounts.count }}<span v-if="status.accounts.types.length" class="hint"> · {{ status.accounts.types.join(", ") }}</span></td></tr>
            <tr data-row="owner"><th>{{ t("editor.kachel_light_setup.row.owner") }}</th><td class="mono">{{ status.owner || "–" }}</td></tr>
            <tr data-row="app"><th>Kachel light</th>
              <td>{{ status.installed ? status.version?.name || "?" : t("editor.kachel_light_setup.row.not_installed") }}
                <span v-if="newer" class="hint"> · {{ t("editor.kachel_light_setup.row.newer", { version: view?.version || "" }) }}</span></td></tr>
            <tr v-if="status.installed" data-row="kiosk"><th>Kiosk</th><td>{{ status.kiosk || "–" }}</td></tr>
            <tr data-row="location"><th>{{ t("editor.kachel_light_setup.row.location") }}</th>
              <td>{{ status.location === null ? "?" : status.location ? t("editor.kachel_light_setup.row.on") : t("editor.kachel_light_setup.row.off") }}</td></tr>
            <tr data-row="disabled"><th>{{ t("editor.kachel_light_setup.row.disabled") }}</th><td>{{ status.disabled.length }}</td></tr>
          </tbody>
        </table>
        <p :class="['hint', judged.can === 'none' ? 'warn' : '']" :data-verdict="judged.can">{{ t(`editor.kachel_light_setup.verdict.${judged.can}`) }}</p>
        <ul v-if="judged.why.length" class="hint warn" data-verdict="why">
          <li v-for="w in judged.why" :key="w">{{ t(`editor.kachel_light_setup.why.${w}`, { min: view?.app.min_sdk || 30 }) }}</li>
        </ul>
      </template>
      <details v-if="log.length"><summary>{{ t("editor.kachel_install.trial.log") }}</summary><pre>{{ log.join("\n") }}</pre>
        <button type="button" class="btn" id="kachel-light-log" @click="saveLog">{{ t("editor.kachel_light_setup.check.save_log") }}</button></details>
    </div>

    <div class="set-card" data-light="setup">
      <h4>{{ t("editor.kachel_light_setup.setup.title") }}</h4>
      <p class="hint">{{ t("editor.kachel_light_setup.setup.later") }}</p>
    </div>
  </section>
</template>

<style scoped>
.kachel-install { display: grid; gap: 14px; max-width: 900px; padding: 20px; }
.install-steps { display: grid; gap: 8px; padding-left: 18px; }
.install-table { border-collapse: collapse; margin-top: 8px; }
.install-table th, .install-table td { padding: 4px 10px; text-align: left; border-bottom: 1px solid var(--line); vertical-align: top; }
.mono { font-family: ui-monospace, monospace; }
.small { font-size: 12px; }
pre { max-height: 240px; overflow: auto; font-size: 11px; }
</style>
