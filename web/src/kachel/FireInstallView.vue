<script setup lang="ts">
// Kachel Manager: "Install Kachel OS on the Fire HD 8 Plus" (K4 of PLAN-installer-fire-echo.md, format v1 F). NOT TESTED ON
// A TABLET YET, so behind a switch that is off at first and that the add-on enforces too. In this order:
//  1. TWRP: model and battery read, boot and recovery saved in the add-on, then the tablet starts its fastboot (adb-twrp.ts).
//  2. fastboot: the tablet read and compared, nothing written (fastboot.ts checkFire).
//  3. The add-on builds boot from the saved one's kernel and the release's ramdisk; the browser fetches and checks both files.
//  4. After every confirmation and one more question: cache, then boot (fastboot.ts installFire, which checks everything again).
// The Samsung way (InstallerView.vue, Odin) is another page and shares only what reads profiles and files.
import { computed, onMounted, onUnmounted, ref } from "vue";
import { getJson, send } from "../api";
import { askConfirm } from "../composables/useConfirm";
import { editorLanguage, t } from "../i18n";
import { MIN_BATTERY, readTwrp, toFastboot, TwrpRefused } from "./adb-twrp";
import { BUILT, checkFire, FIRE, firePlan, FireNotWritten, FireWriteFailed, installFire, type BuiltBoot, type FireRow } from "./fastboot";
import { BASE, saveAll, type SavedImage } from "./fire-backup";
import { browserCheck, downloadFile, DownloadFailed, say, type Channel } from "./installer";

type View = { enabled: boolean; tested: boolean; channels: Channel[]; backups: SavedImage[] };
type Busy = "" | "load" | "switch" | "twrp" | "check" | "prepare" | "write";
const k = (key: string, values: Record<string, unknown> = {}) => t(`editor.kachel_install_fire.${key}`, values);
const lang = () => editorLanguage();
const mb = (bytes: number) => (bytes / 1048576).toFixed(1);
const text = (error: any) => String(error?.message || error);

const browser = browserCheck(window);
const view = ref<View | null>(null);
const failed = ref("");
const busy = ref<Busy>("");
const chosen = ref("");
const log = ref<string[]>([]);
const note = (line: string) => { log.value = [...log.value.slice(-299), line]; };

const channel = computed(() => view.value?.channels.find((c) => c.channel === chosen.value) || null);
const profile = computed(() => (channel.value && !channel.value.problems.length ? channel.value.profile : null));
const boots = computed(() => (view.value?.backups || []).filter((one) => one.partition === "boot"));
const backup = ref("");
const saved = computed(() => boots.value.find((one) => one.sha256 === backup.value) || null);
const fileUrl = (name: string) => `api/${BASE}/${encodeURIComponent(chosen.value)}/file/${encodeURIComponent(name)}`;

function show(next: View) {
  view.value = next;
  const usable = next.channels.filter((c) => c.profile && !c.problems.length);
  if (!next.channels.some((c) => c.channel === chosen.value)) {
    chosen.value = (usable.find((c) => c.channel === "stable") || usable[0] || next.channels.find((c) => c.present))?.channel || "";
  }
}
async function load(refresh = false) {
  busy.value = "load"; failed.value = "";
  try { show(await getJson<View>(refresh ? `${BASE}?refresh=1` : BASE)); if (refresh) forget(); } catch (error) { failed.value = text(error); }
  finally { busy.value = ""; }
}
async function turn(on: boolean) {
  busy.value = "switch"; failed.value = "";
  try { show(await send<View>(`${BASE}/switch`, "POST", { on })); } catch (error) { failed.value = text(error); }
  finally { busy.value = ""; }
}
onMounted(() => load());

// Leaving the page while it writes: the browser asks first.
const stay = (event: BeforeUnloadEvent) => { if (busy.value === "write") event.preventDefault(); };
onMounted(() => window.addEventListener("beforeunload", stay));
onUnmounted(() => window.removeEventListener("beforeunload", stay));

// 1. TWRP: check, save, start fastboot.
const read = ref<{ model: string; battery: number } | null>(null);
const twrpError = ref("");
const twrpState = ref("");
async function fromTwrp() {
  const usb = profile.value?.prepare?.usb;
  if (!usb) return;
  busy.value = "twrp"; twrpError.value = ""; read.value = null; twrpState.value = ""; log.value = []; forget();
  backup.value = ""; checked.value = null;
  let link = null;
  try {
    const { connectTwrp, AdbConnectError } = await import("./adb-webusb");
    try {
      link = await connectTwrp(usb.map((u) => ({ vendorId: parseInt(u.vid, 16), productId: parseInt(u.pid, 16) })));
    } catch (error: any) {
      twrpError.value = error instanceof AdbConnectError && error.reason !== "other" ? k(`connect.${error.reason}`) : text(error);
      return;
    }
    const found = await readTwrp(link, note, (partition, bytes) => { twrpState.value = k("twrp.reading", { part: partition, mb: mb(bytes) }); });
    read.value = { model: found.model, battery: found.battery };
    const sha256 = await saveAll(found, (partition, bytes) => { twrpState.value = k("twrp.saving", { part: partition, mb: mb(bytes) }); });
    show(await getJson<View>(BASE));
    backup.value = sha256;
    if (!saved.value?.kernel_known) { twrpState.value = k("twrp.saved"); return; }
    await toFastboot(link, note);
    twrpState.value = k("twrp.done");
  } catch (error: any) {
    twrpState.value = "";
    twrpError.value = error instanceof TwrpRefused ? k(`refused.${error.reason}`, { detail: error.detail, min: MIN_BATTERY }) : text(error);
  } finally {
    if (link) await link.close().catch(() => undefined);
    busy.value = "";
  }
}

// 2. fastboot: read and compare, nothing written.
const checked = ref<{ ok: boolean; rows: FireRow[] } | null>(null);
const checkError = ref("");
const chooser = () => navigator.usb.requestDevice({ filters: [{ ...FIRE.usb }] });
async function check() {
  if (!saved.value) return;
  busy.value = "check"; checkError.value = ""; checked.value = null; log.value = [];
  try { checked.value = await checkFire(await chooser(), saved.value.device, note); }
  catch (error: any) { checkError.value = error?.name === "NotFoundError" ? k("check.no_device") : `${text(error)} ${k("again")}`; }
  finally { busy.value = ""; }
}

// 3. Build boot in the add-on, fetch and check both files.
const built = ref<BuiltBoot | null>(null);
const files = ref<Map<string, Blob> | null>(null);
const loaded = ref("");
const prepareError = ref("");
function forget() { built.value = null; files.value = null; loaded.value = ""; prepareError.value = ""; }
function choose(name: string) { chosen.value = name; forget(); }
function pick(sha256: string) { backup.value = sha256; checked.value = null; forget(); }
const plan = computed(() => (profile.value && built.value ? firePlan(profile.value, built.value) : null));
async function prepare() {
  if (!profile.value || !saved.value) return;
  busy.value = "prepare"; forget();
  try {
    loaded.value = k("prepare.building");
    const made = await send<BuiltBoot>(`${BASE}/build`, "POST", { channel: chosen.value, backup: saved.value.sha256 });
    const next = firePlan(profile.value, made);
    if (!next.ok) throw new Error(next.why);
    const got = new Map<string, Blob>();
    for (const step of next.steps) {
      const url = step.file === BUILT ? `api/${BASE}/built/${made.sha256}` : fileUrl(step.file);
      got.set(step.file, await downloadFile(url, step, (bytes) => { loaded.value = `${step.file} ${mb(bytes)}/${mb(step.size)} MB`; }));
    }
    built.value = made; files.value = got; loaded.value = "";
  } catch (error: any) {
    forget();
    prepareError.value = k("prepare.failed", { reason: error instanceof DownloadFailed ? `${error.file}: ${error.reason}` : text(error) });
  } finally { busy.value = ""; }
}

// 4. Write.
const ticked = ref<Record<string, boolean>>({});
const progress = ref<{ state: string; sent: number }[]>([]);
const phase = ref<"" | "done" | "refused" | "failed">("");
const restarted = ref(true);
const writeError = ref("");
const stopped = ref<{ partition: string; done: string[]; touched: boolean } | null>(null);
const allTicked = computed(() => Boolean(profile.value?.confirm.every((c) => ticked.value[c.id])));
const canWrite = computed(() => Boolean(!busy.value && browser.usb && checked.value?.ok && files.value && plan.value?.ok && allTicked.value && phase.value !== "done"));
// What was written and what boot is now, in words: never touched, or told to be written and not confirmed.
const outcome = computed(() => {
  if (!stopped.value) return "";
  if (stopped.value.partition === "cache") return k("write.cache_open");
  return stopped.value.touched ? k("write.boot_open") : k("write.boot_untouched");
});
async function write() {
  if (!canWrite.value || !profile.value || !built.value || !files.value) return;
  if (!(await askConfirm(k("write.ask", { device: say(profile.value.name, lang()), version: profile.value.version }), { confirm: k("write.start"), danger: true }))) return;
  busy.value = "write"; phase.value = ""; writeError.value = ""; stopped.value = null; log.value = [];
  progress.value = [{ state: "waiting", sent: 0 }, { state: "waiting", sent: 0 }];
  try {
    const usb = await chooser();
    const result = await installFire(usb, profile.value, built.value, files.value, { log: note,
      step: (index, state, sent) => { progress.value = progress.value.map((one, i) => (i === index ? { state, sent } : one)); } });
    restarted.value = result.restarted;
    phase.value = "done";
  } catch (error: any) {
    if (error?.name === "NotFoundError") { writeError.value = k("check.no_device"); return; }
    writeError.value = text(error);
    if (error instanceof FireWriteFailed) { phase.value = "failed"; stopped.value = { partition: error.partition, done: error.done, touched: error.touched }; }
    else { phase.value = "refused"; if (error instanceof FireNotWritten && error.rows.length) checked.value = { ok: false, rows: error.rows }; }
  } finally { busy.value = ""; }
}
</script>

<template>
  <section class="kachel-install settings" id="kachel-install-fire">
    <h1>{{ k("title") }}</h1>
    <p class="hint">{{ k("intro") }}</p>
    <p class="fire-untested" data-fire="untested"><b>{{ k("untested.title") }}</b> {{ k("untested.text") }}</p>
    <p v-if="failed" class="hint warn" data-fire="failed">{{ failed }}</p>

    <div v-if="view" class="set-card" data-fire="switch">
      <label class="install-confirm">
        <input type="checkbox" id="kachel-fire-switch" :checked="view.enabled" :disabled="Boolean(busy)" @change="turn(($event.target as HTMLInputElement).checked)" />
        <span>{{ k("switch") }}</span>
      </label>
    </div>

    <template v-if="view?.enabled">
      <div class="set-card" data-fire="browser">
        <h4>{{ t("editor.kachel_install.browser.title") }}</h4>
        <p v-if="!browser.secure" class="hint warn" data-browser="insecure">{{ t("editor.kachel_install.browser.insecure") }}</p>
        <p v-else-if="!browser.usb" class="hint warn" data-browser="no-usb">{{ t("editor.kachel_install.browser.no_usb") }}</p>
        <p v-else class="hint" data-browser="ok">{{ t("editor.kachel_install.browser.ok") }}</p>
      </div>

      <div class="set-card" data-fire="release">
        <h4>{{ k("release.title") }}</h4>
        <p v-if="!view.channels.some((c) => c.present || c.problems.length)" class="hint" data-profile="none">{{ k("release.none") }}</p>
        <div v-else class="seg" role="group">
          <button v-for="c in view.channels.filter((c) => c.present || c.problems.length)" :key="c.channel" type="button" :data-channel="c.channel" :disabled="Boolean(busy)"
            :aria-pressed="chosen === c.channel ? 'true' : 'false'" @click="choose(c.channel)">{{ t(`editor.kachel_install.channel.${c.channel}`) }}</button>
        </div>
        <ul v-if="channel?.problems.length" class="hint warn" data-profile="problems"><li v-for="p in channel.problems" :key="p">{{ p }}</li></ul>
        <p v-if="profile" data-profile="ok"><b>{{ say(profile.name, lang()) }}</b> · Kachel OS {{ profile.version }}</p>
        <button type="button" class="btn" id="kachel-fire-refresh" :disabled="Boolean(busy)" @click="load(true)">{{ k("release.refresh") }}</button>
      </div>

      <template v-if="profile">
        <div class="set-card" data-fire="twrp">
          <h4>1. {{ k("twrp.title") }}</h4>
          <ol class="install-steps">
            <li>{{ k("twrp.unlocked") }}</li>
            <li v-for="(step, i) in profile.mode_entry" :key="i">
              <span>{{ say(step.text, lang()) }}</span>
              <img v-if="step.image" :src="fileUrl(step.image)" alt="" loading="lazy" />
            </li>
          </ol>
          <p class="hint">{{ k("twrp.hint", { min: MIN_BATTERY }) }}</p>
          <button type="button" class="btn primary" id="kachel-fire-twrp" :disabled="Boolean(busy) || !browser.usb" @click="fromTwrp">
            {{ busy === "twrp" ? k("busy") : k("twrp.start") }}</button>
          <p v-if="read" class="hint" data-twrp="read">{{ k("twrp.read", { model: read.model, battery: read.battery }) }}</p>
          <p v-if="twrpState" class="hint" data-twrp="state">{{ twrpState }}</p>
          <p v-if="twrpError" class="hint warn" data-twrp="error">{{ twrpError }} {{ k("nothing") }}</p>
          <template v-if="boots.length">
            <p class="hint"><b>{{ k("backup.title") }}</b> {{ k("backup.hint") }}</p>
            <label v-for="one in boots" :key="one.sha256 + one.device" class="install-confirm" :data-backup="one.origin">
              <input type="radio" name="kachel-fire-backup" :checked="backup === one.sha256" :disabled="Boolean(busy)" @change="pick(one.sha256)" />
              <span>{{ new Date(one.saved * 1000).toLocaleString(lang()) }} · {{ k("backup.tablet") }} {{ one.device.slice(0, 8) }} ·
                <b>{{ one.way_back ? k("backup.fireos") : one.origin === "kachel" ? k("backup.kachel") : k("backup.unknown") }}</b></span>
            </label>
          </template>
          <p v-if="saved && !saved.kernel_known" class="hint warn" data-backup-kernel="unknown">{{ k("backup.kernel") }}</p>
        </div>

        <div class="set-card" data-fire="check">
          <h4>2. {{ k("check.title") }}</h4>
          <p class="hint">{{ k("check.hint") }}</p>
          <button type="button" class="btn primary" id="kachel-fire-check" :disabled="Boolean(busy) || !browser.usb || !saved?.kernel_known" @click="check">
            {{ busy === "check" ? k("busy") : k("check.start") }}</button>
          <p v-if="!saved" class="hint" data-check="first">{{ k("check.first") }}</p>
          <p v-if="checkError" class="hint warn" data-check="error">{{ checkError }}</p>
          <template v-if="checked">
            <p :class="['hint', checked.ok ? '' : 'warn']" :data-check="checked.ok ? 'match' : 'mismatch'">{{ checked.ok ? k("check.match") : k("check.mismatch") }}</p>
            <table class="install-table">
              <thead><tr><th></th><th></th><th>{{ t("editor.kachel_install.trial.want") }}</th><th>{{ t("editor.kachel_install.trial.got") }}</th></tr></thead>
              <tbody><tr v-for="row in checked.rows" :key="row.name" :data-row="row.name">
                <td>{{ row.ok ? "✓" : "✗" }}</td><td>{{ row.name === "device" ? k("backup.tablet") : row.name }}</td><td>{{ row.want }}</td><td>{{ row.got }}</td></tr></tbody>
            </table>
          </template>
        </div>

        <div class="set-card" data-fire="prepare">
          <h4>3. {{ k("prepare.title") }}</h4>
          <p class="hint">{{ k("prepare.hint") }}</p>
          <button type="button" class="btn" id="kachel-fire-prepare" :disabled="Boolean(busy) || !checked?.ok || Boolean(files)" @click="prepare">
            {{ busy === "prepare" ? k("busy") : files ? k("prepare.ready") : k("prepare.start") }}</button>
          <p v-if="loaded" class="hint" data-prepare="progress">{{ loaded }}</p>
          <p v-if="prepareError" class="hint warn" data-prepare="failed">{{ prepareError }}</p>
        </div>

        <div class="set-card" data-fire="write">
          <h4>4. {{ k("write.title") }}</h4>
          <p class="hint">{{ k("write.hint") }}</p>
          <p v-if="saved && !saved.way_back" class="hint warn" data-write="no-way-back">{{ k("write.no_way_back") }}</p>
          <label v-for="c in profile.confirm" :key="c.id" class="install-confirm" :data-confirm="c.id">
            <input type="checkbox" :checked="Boolean(ticked[c.id])" :disabled="Boolean(busy) || phase === 'done'"
              @change="ticked = { ...ticked, [c.id]: ($event.target as HTMLInputElement).checked }" />
            <span>{{ say(c.text, lang()) }}</span>
          </label>
          <ol v-if="plan?.ok" class="install-plan">
            <li v-for="(step, i) in plan.steps" :key="step.partition" :data-step="step.partition">
              {{ progress[i]?.state === "done" ? "✓" : "·" }} {{ step.partition }} ← {{ step.file }} ({{ mb(step.size) }} MB)
              <template v-if="progress[i]?.state === 'sending'"> {{ k("write.sending", { mb: mb(progress[i].sent) }) }}</template>
              <template v-else-if="progress[i]?.state === 'writing'"> {{ k("write.writing") }}</template>
            </li>
          </ol>
          <button type="button" class="btn primary" id="kachel-fire-write" :disabled="!canWrite" @click="write">
            {{ busy === "write" ? k("busy") : k("write.start") }}</button>
          <p v-if="busy === 'write'" class="hint warn">{{ k("write.leave_it") }}</p>
          <p v-if="phase === 'done'" class="hint" data-write="done"><b>{{ k("write.done") }}</b> {{ say(profile.after.text, lang()) }}
            <template v-if="!restarted"> {{ k("write.not_restarted") }}</template></p>
          <p v-else-if="phase === 'refused'" class="hint warn" data-write="refused">{{ k("nothing") }} {{ writeError }} {{ k("again") }}</p>
          <div v-else-if="phase === 'failed'" class="hint warn" data-write="failed">
            <p>{{ k("write.failed", { part: stopped?.partition, reason: writeError }) }}</p>
            <p v-if="stopped?.done.length" data-write="written">{{ k("write.written", { parts: stopped.done.join(", ") }) }}</p>
            <p :data-write="stopped?.touched ? 'open' : 'untouched'">{{ outcome }}</p>
            <p>{{ k("again") }}</p>
          </div>
          <p v-else-if="writeError" class="hint warn">{{ writeError }}</p>
          <div v-if="(phase === 'refused' || checked?.ok === false) && profile.leave_mode?.length" class="hint" data-write="leave">
            <b>{{ k("leave") }}</b><span v-for="(step, i) in profile.leave_mode" :key="i"> {{ say(step.text, lang()) }}</span>
          </div>
        </div>
        <details v-if="log.length" class="set-card"><summary>{{ t("editor.kachel_install.trial.log") }}</summary><pre>{{ log.join("\n") }}</pre></details>
      </template>
    </template>
  </section>
</template>

<style scoped>
.kachel-install { display: grid; gap: 14px; max-width: 900px; padding: 20px; }
.fire-untested { border: 2px solid #E0A030; border-radius: 10px; padding: 10px 14px; background: rgba(224, 160, 48, 0.08); margin: 0; }
.install-steps { display: grid; gap: 10px; padding-left: 18px; }
.install-steps img { display: block; max-width: 260px; margin-top: 6px; border-radius: 8px; }
.install-table { border-collapse: collapse; margin-top: 8px; }
.install-table th, .install-table td { padding: 4px 10px; text-align: left; border-bottom: 1px solid var(--line); }
.install-confirm { display: flex; gap: 8px; align-items: flex-start; margin: 6px 0; }
.install-plan { margin: 10px 0; padding-left: 18px; font-family: monospace; font-size: 12px; }
pre { max-height: 240px; overflow: auto; font-size: 11px; }
</style>
