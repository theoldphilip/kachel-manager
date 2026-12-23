<script setup lang="ts">
// Kachel Manager: "Install Kachel OS" (Spur K, format v1 of kachel-installer-tool). The device hangs by USB at this PC;
// the page checks the browser (HTTPS, WebUSB), shows the device's profile from the add-on (signed, checked against the
// lists in the code), how to reach the download mode, and runs the read-only trial: connect, read the partition table,
// compare it with the profile. Stage 2 (W4, 2026-12-02): after a trial that fitted and every confirmation ticked, Install
// asks once more, fetches the files, checks their size and sha256 here too, and writes them through odin-write.ts, which
// reads the table again and writes only what the code allows, in the code's order.
import { computed, onMounted, onUnmounted, ref } from "vue";
import { getJson } from "../api";
import { askConfirm } from "../composables/useConfirm";
import { editorLanguage, t } from "../i18n";
import { browserCheck, comparePit, downloadFile, DownloadFailed, samsungRecovery, say, writePlan, type Channel, type CheckRow, type WriteStep } from "./installer";
import { readPit, type PitRead } from "./odin-readonly";
import { install, NeedsFreshMode, NotWritten, SESSION_END, WriteFailed, type StepState } from "./odin-write";
import { hadSession } from "./odin-link";

type View = { channels: Channel[]; manager: string | null };

const view = ref<View | null>(null);
const failed = ref("");
const chosen = ref("");
const browser = browserCheck(window);
const busy = ref(false);
const result = ref<{ ok: boolean; rows: CheckRow[] } | null>(null);
const trialError = ref("");
const log = ref<string[]>([]);
const lang = () => editorLanguage();
// Stage 2: the PIT of the trial, the confirmations ticked, and the writing itself.
const trialPit = ref<PitRead | null>(null);
// 0.3.12 (T510 2026-12-13): the writing never shares a download mode with the trial. The trial's device must leave download
// mode and enter it again before Install opens: the page watches it (navigator.usb.getDevices every second, and the
// disconnect event) and shows where it stands. Install then takes a device the page never had a session with (one it sees,
// or the browser's chooser in the click), and odin-write.ts shakes hands itself – a bootloader that already had a session
// does not answer, so nothing is written in the trial's download mode even if the browser missed the unplugging. The trial's
// result stays; the writing reads the PIT again in its own session and checks it with writePlan.
let trialUsb: USBDevice | null = null;
// "here": the trial's device is still connected; "away": it left, no new one seen yet; "back": a new device of the profile.
const modeState = ref<"" | "here" | "away" | "back">("");
let freshUsb: USBDevice | null = null;
const filtersOf = () => (profile.value?.usb || []).map((u) => ({ vendorId: parseInt(u.vid, 16), productId: parseInt(u.pid, 16) }));
const fitsProfile = (d: USBDevice) => filtersOf().some((f) => f.vendorId === d.vendorId && f.productId === d.productId);
async function watchMode() {
  if (!trialPit.value) { modeState.value = ""; return; }
  const seen: USBDevice[] | null = typeof navigator.usb?.getDevices === "function" ? await navigator.usb.getDevices().catch(() => null) : null;
  const list = seen || [];
  // The browser lists the devices this page may use that are connected now: the trial's device missing means it left.
  if (trialUsb && seen && !seen.includes(trialUsb)) trialUsb = null;
  freshUsb = list.find((d) => d !== trialUsb && fitsProfile(d) && !hadSession(d)) || null;
  modeState.value = trialUsb ? "here" : freshUsb ? "back" : "away";
}
function gone(event: Event) {
  if ((event as USBConnectionEvent).device === trialUsb) trialUsb = null;
  void watchMode();
}
let watcher: ReturnType<typeof setInterval> | undefined;
onMounted(() => { watcher = setInterval(() => { if (trialPit.value && !writing.value) void watchMode(); }, 1000); });
onUnmounted(() => { clearInterval(watcher); });
onMounted(() => { if ("usb" in navigator) navigator.usb.addEventListener?.("connect", gone); });
onUnmounted(() => { if ("usb" in navigator) navigator.usb.removeEventListener?.("connect", gone); });
onMounted(() => { if ("usb" in navigator) navigator.usb.addEventListener?.("disconnect", gone); });
onUnmounted(() => { if ("usb" in navigator) navigator.usb.removeEventListener?.("disconnect", gone); });
const ticked = ref<Record<string, boolean>>({});
const writing = ref(false);
const phase = ref<"" | "write" | "done" | "failed" | "refused" | "unconfirmed" | "fresh">("");
const steps = ref<{ step: WriteStep; state: StepState }[]>([]);
const writeError = ref("");
const writtenBefore = ref<string[]>([]);
// 0.3.8: a partition written in part (its data had gone out) is no case for "bootloader unlocked?".
const partial = ref<{ partition: string; boot: boolean } | null>(null);
// 0.3.7: the files are fetched and checked before the last click (a broken connection never falls into the writing), with
// up to three attempts each, going on with an HTTP range (installer.downloadFile).
const prepared = ref<Map<string, Blob> | null>(null);
const preparing = ref(false);
const loaded = ref<Record<string, number>>({});
const prepareError = ref("");

onMounted(async () => {
  try {
    view.value = await getJson<View>("kachel/installer");
    const usable = view.value.channels.filter((c) => c.profile && !c.problems.length);
    chosen.value = (usable.find((c) => c.channel === "stable") || usable[0] || view.value.channels.find((c) => c.present))?.channel || "";
  } catch (error: any) { failed.value = error.message; }
});

const channel = computed(() => view.value?.channels.find((c) => c.channel === chosen.value) || null);
const profile = computed(() => (channel.value && !channel.value.problems.length ? channel.value.profile : null));
const fileUrl = (name: string) => `api/kachel/installer/${encodeURIComponent(chosen.value)}/file/${encodeURIComponent(name)}`;

async function trial() {
  if (!profile.value) return;
  busy.value = true; result.value = null; trialError.value = ""; log.value = [];
  try {
    const filters = profile.value.usb.map((u) => ({ vendorId: parseInt(u.vid, 16), productId: parseInt(u.pid, 16) }));
    const usb = await navigator.usb.requestDevice({ filters });
    const pit = await readPit(usb, (line) => { log.value = [...log.value.slice(-199), line]; });
    result.value = comparePit(profile.value, pit);
    trialPit.value = result.value.ok ? pit : null;
    trialUsb = result.value.ok ? usb : null;
    await watchMode();
    prepared.value = null;
  } catch (error: any) {
    trialError.value = error?.name === "NotFoundError" ? t("editor.kachel_install.no_device") : String(error?.message || error);
  } finally { busy.value = false; }
}

// Install: only after a trial that fitted on this page, the files fetched and checked, and every confirmation ticked.
const plan = computed(() => (profile.value && trialPit.value ? writePlan(profile.value, trialPit.value) : null));
const allTicked = computed(() => Boolean(profile.value?.confirm.every((c) => ticked.value[c.id])));
const canPrepare = computed(() => Boolean(plan.value?.ok && !preparing.value && !writing.value && !prepared.value));
const canInstall = computed(() => Boolean(plan.value?.ok && prepared.value && allTicked.value && browser.usb && !busy.value && !writing.value
  && phase.value !== "done" && (modeState.value === "away" || modeState.value === "back")));
const mb = (bytes: number) => (bytes / 1048576).toFixed(1);
// Samsung's recovery after CACHE: once every partition went through (done, or only the session end unanswered).
const recovery = computed(() => (phase.value === "done" || phase.value === "unconfirmed")
  && samsungRecovery(profile.value, (plan.value?.ok ? plan.value.steps : []).map((step) => step.partition)));

async function prepare() {
  const chosenPlan = plan.value;
  if (!chosenPlan?.ok || !canPrepare.value) return;
  preparing.value = true; prepareError.value = ""; loaded.value = {};
  try {
    const files = new Map<string, Blob>();
    for (const step of chosenPlan.steps) {
      files.set(step.file, await downloadFile(fileUrl(step.file), step, (bytes) => { loaded.value = { ...loaded.value, [step.file]: bytes }; }));
    }
    prepared.value = files;
  } catch (error: any) {
    prepareError.value = error instanceof DownloadFailed
      ? t("editor.kachel_install.prepare.failed", { file: error.file, reason: error.reason }) : String(error?.message || error);
  } finally { preparing.value = false; }
}

async function installNow() {
  const chosenPlan = plan.value;
  const files = prepared.value;
  if (!profile.value || !chosenPlan?.ok || !files || !canInstall.value) return;
  const yes = await askConfirm(t("editor.kachel_install.write.ask", { device: say(profile.value.name, lang()), version: profile.value.version }),
    { confirm: t("editor.kachel_install.write.start"), danger: true });
  if (!yes) return;
  writing.value = true; writeError.value = ""; writtenBefore.value = []; partial.value = null; log.value = [];
  steps.value = chosenPlan.steps.map((step) => ({ step, state: "waiting" as StepState }));
  try {
    // Never the trial's device: a new one the page sees, or the browser's chooser while the click counts.
    await watchMode();
    if (modeState.value === "here") throw new NeedsFreshMode("same download mode as the trial");
    const usb = freshUsb || await navigator.usb.requestDevice({ filters: filtersOf() });
    phase.value = "write";
    await install(usb, profile.value, files, {
      log: (line) => { log.value = [...log.value.slice(-199), line]; },
      step: (index, state) => { steps.value = steps.value.map((s, i) => (i === index ? { ...s, state } : s)); },
    });
    phase.value = "done";
    // The written device had its session: from now on only a new one in download mode is "back" (the box "again").
    await watchMode();
  } catch (error: any) {
    if (error?.name === "NotFoundError") { phase.value = ""; writeError.value = t("editor.kachel_install.no_device"); }
    else if (error instanceof NeedsFreshMode) { phase.value = "fresh"; writeError.value = String(error.message); void watchMode(); }
    else if (error instanceof NotWritten) { phase.value = "refused"; writeError.value = String(error.message); }
    else if (error instanceof WriteFailed && error.partition === SESSION_END) {
      // Every partition went through and each was confirmed; only the end of the session got no answer (T510 2026-12-13, 0.3.9).
      phase.value = "unconfirmed"; writtenBefore.value = error.done;
      writeError.value = `${error.message}${error.answer ? ` – ${t("editor.kachel_install.write.answer")} ${error.answer}` : ""}`;
    } else if (error instanceof WriteFailed) {
      // Written in part: its data had gone to the device; only a refusal at the very start is a case for "bootloader unlocked?".
      phase.value = "failed"; writtenBefore.value = error.done;
      partial.value = error.partial ? { partition: error.partition, boot: error.partition.toLowerCase() === "boot" } : null;
      writeError.value = `${error.partition}: ${error.message}${error.answer ? ` – ${t("editor.kachel_install.write.answer")} ${error.answer}` : ""}`;
    } else {
      // Anything before the first partition was written (the connection to the device, the session): nothing was written.
      phase.value = "refused"; writeError.value = `${String(error?.message || error)} ${t("editor.kachel_install.write.reconnect")}`;
    }
  } finally { writing.value = false; }
}
</script>

<template>
  <section class="kachel-install settings" id="kachel-install">
    <h1>{{ t("editor.kachel_install.title") }}</h1>
    <p class="hint">{{ t("editor.kachel_install.intro") }}</p>

    <div class="set-card" data-install="browser">
      <h4>{{ t("editor.kachel_install.browser.title") }}</h4>
      <p v-if="!browser.secure" class="hint warn" data-browser="insecure">{{ t("editor.kachel_install.browser.insecure") }}</p>
      <p v-else-if="!browser.usb" class="hint warn" data-browser="no-usb">{{ t("editor.kachel_install.browser.no_usb") }}</p>
      <p v-else class="hint" data-browser="ok">{{ t("editor.kachel_install.browser.ok") }}</p>
    </div>

    <!-- The Fire has a page of its own (TWRP and fastboot, FireInstallView.vue), behind a switch. -->
    <p class="hint"><a href="#/install-fire" id="kachel-install-fire-open">{{ t("editor.kachel_install_fire.card") }}</a></p>

    <p v-if="failed" class="hint warn">{{ failed }}</p>
    <template v-else-if="view">
      <div class="set-card" data-install="profile">
        <h4>{{ t("editor.kachel_install.profile.title") }}</h4>
        <p v-if="!view.channels.some((c) => c.present)" class="hint" data-profile="none">{{ t("editor.kachel_install.profile.none") }}</p>
        <div v-else class="seg" role="group">
          <button v-for="c in view.channels.filter((c) => c.present)" :key="c.channel" type="button" :data-channel="c.channel"
            :aria-pressed="chosen === c.channel ? 'true' : 'false'" @click="chosen = c.channel; result = null">{{ t(`editor.kachel_install.channel.${c.channel}`) }}</button>
        </div>
        <ul v-if="channel?.problems.length" class="hint warn" data-profile="problems">
          <li v-for="p in channel.problems" :key="p">{{ p }}</li>
        </ul>
        <p v-if="profile" data-profile="ok"><b>{{ say(profile.name, lang()) }}</b> · Kachel OS {{ profile.version }}</p>
      </div>

      <template v-if="profile">
        <div class="set-card" data-install="mode">
          <h4>{{ t("editor.kachel_install.mode.title") }}</h4>
          <ol class="install-steps">
            <li v-for="(step, i) in profile.mode_entry" :key="i">
              <span>{{ say(step.text, lang()) }}</span>
              <img v-if="step.image" :src="fileUrl(step.image)" alt="" loading="lazy" />
            </li>
          </ol>
        </div>

        <div class="set-card" data-install="trial">
          <h4>{{ t("editor.kachel_install.trial.title") }}</h4>
          <p class="hint">{{ t("editor.kachel_install.trial.hint") }}</p>
          <button type="button" class="btn primary" id="kachel-install-trial" :disabled="busy || !browser.usb" @click="trial">
            {{ busy ? t("editor.kachel_install.trial.busy") : t("editor.kachel_install.trial.start") }}</button>
          <p v-if="trialError" class="hint warn" data-trial="error">{{ trialError }}</p>
          <template v-if="result">
            <p :class="['hint', result.ok ? '' : 'warn']" :data-trial="result.ok ? 'match' : 'mismatch'">
              {{ result.ok ? t("editor.kachel_install.trial.match") : t("editor.kachel_install.trial.mismatch") }}</p>
            <table class="install-table">
              <thead><tr><th></th><th>{{ t("editor.kachel_install.trial.name") }}</th><th>{{ t("editor.kachel_install.trial.want") }}</th><th>{{ t("editor.kachel_install.trial.got") }}</th></tr></thead>
              <tbody><tr v-for="row in result.rows" :key="row.what + row.name" :data-row="row.name">
                <td>{{ row.ok ? "✓" : "✗" }}</td><td>{{ row.name }}</td><td>{{ row.want }}</td><td>{{ row.got }}</td></tr></tbody>
            </table>
          </template>
          <div v-if="(trialError || result) && profile.leave_mode?.length" class="hint" data-trial="leave">
            <b>{{ t("editor.kachel_install.leave") }}</b>
            <span v-for="(step, i) in profile.leave_mode" :key="i"> {{ say(step.text, lang()) }}</span>
          </div>
          <details v-if="log.length"><summary>{{ t("editor.kachel_install.trial.log") }}</summary><pre>{{ log.join("\n") }}</pre></details>
        </div>

        <div class="set-card" data-install="write">
          <h4>{{ t("editor.kachel_install.write.title") }}</h4>
          <p v-if="!trialPit" class="hint" data-write="trial-first">{{ t("editor.kachel_install.write.trial_first") }}</p>
          <p v-else-if="plan && !plan.ok" class="hint warn" data-write="refused-plan">{{ t("editor.kachel_install.write.not_allowed") }} ({{ plan.why }})</p>
          <template v-else>
            <p class="hint">{{ t("editor.kachel_install.write.hint") }}</p>
            <div class="hint" :class="{ warn: modeState === 'here' }" :data-mode="modeState" data-write="mode">
              <b>{{ t(`editor.kachel_install.write.mode.${modeState || "here"}`) }}</b>
              <ol v-if="modeState === 'here' || modeState === 'away'" class="install-steps">
                <li v-for="(step, i) in [...(profile.leave_mode || []), ...(profile.mode_entry || [])]" :key="i">{{ say(step.text, lang()) }}</li>
              </ol>
            </div>
            <label v-for="c in profile.confirm" :key="c.id" class="install-confirm" :data-confirm="c.id">
              <input type="checkbox" :checked="Boolean(ticked[c.id])" :disabled="writing || phase === 'done'"
                @change="ticked = { ...ticked, [c.id]: ($event.target as HTMLInputElement).checked }" />
              <span>{{ say(c.text, lang()) }}</span>
            </label>
            <div class="install-prepare" data-write="prepare">
              <button type="button" class="btn" id="kachel-install-prepare" :disabled="!canPrepare" @click="prepare">
                {{ preparing ? t("editor.kachel_install.prepare.busy") : prepared ? t("editor.kachel_install.prepare.ready") : t("editor.kachel_install.prepare.start") }}</button>
              <span v-if="preparing || prepared" class="hint" data-prepare="progress">
                <template v-for="s in (plan?.ok ? plan.steps : [])" :key="s.file">{{ s.file }} {{ mb(prepared ? s.size : loaded[s.file] || 0) }}/{{ mb(s.size) }} MB · </template>
              </span>
              <p v-if="prepareError" class="hint warn" data-prepare="failed">{{ prepareError }}</p>
            </div>
            <ol v-if="plan?.ok" class="install-plan">
              <li v-for="(s, i) in (steps.length ? steps : plan.steps.map((step) => ({ step, state: 'waiting' })))" :key="i" :data-step="s.step.partition">
                <span>{{ s.state === "done" ? "✓" : s.state === "writing" ? "…" : "·" }}</span> {{ s.step.partition }} ← {{ s.step.file }} ({{ s.step.size }})
              </li>
            </ol>
            <button type="button" class="btn primary" id="kachel-install-write" :disabled="!canInstall" @click="installNow">
              {{ writing ? t("editor.kachel_install.write.writing") : t("editor.kachel_install.write.start") }}</button>
            <p v-if="phase === 'done'" class="hint" data-write="done"><b>{{ t("editor.kachel_install.write.done") }}</b> {{ say(profile.after.text, lang()) }}</p>
            <!-- Wish of wohnzimmer-firmware (2026-12-13): Samsung starts its recovery once after CACHE; a box of its own, not only
                 the profile's text. While the page still watches: the tablet back in download mode instead of starting. -->
            <div v-if="recovery" class="install-recovery" data-write="recovery">
              <b>{{ t("editor.kachel_install.write.recovery.title") }}</b>
              <p>{{ t("editor.kachel_install.write.recovery.text") }}</p>
            </div>
            <div v-if="phase === 'done' && modeState === 'back'" class="hint warn" data-write="again">
              <b>{{ t("editor.kachel_install.write.again") }}</b>
              <span v-for="(step, i) in profile.leave_mode || []" :key="i"> {{ say(step.text, lang()) }}</span>
            </div>
            <p v-if="phase === 'fresh'" class="hint warn" data-write="fresh">{{ t("editor.kachel_install.write.fresh") }} ({{ writeError }})</p>
            <p v-if="phase === 'refused'" class="hint warn" data-write="refused">{{ t("editor.kachel_install.write.refused") }} {{ writeError }}</p>
            <p v-if="phase === 'failed' && partial" class="hint warn" data-write="partial">
              {{ t(partial.boot ? "editor.kachel_install.write.partial_boot" : "editor.kachel_install.write.partial", { part: partial.partition }) }} {{ writeError }}
              <template v-if="writtenBefore.length"><br />{{ t("editor.kachel_install.write.written", { parts: writtenBefore.join(", ") }) }}</template></p>
            <p v-else-if="phase === 'unconfirmed'" class="hint warn" data-write="unconfirmed">
              {{ t("editor.kachel_install.write.unconfirmed", { parts: writtenBefore.join(", ") }) }} {{ writeError }}</p>
            <p v-else-if="phase === 'failed'" class="hint warn" data-write="failed">{{ t("editor.kachel_install.write.failed") }} {{ writeError }}
              <template v-if="writtenBefore.length"><br />{{ t("editor.kachel_install.write.written", { parts: writtenBefore.join(", ") }) }}</template></p>
            <p v-if="!phase && writeError" class="hint warn">{{ writeError }}</p>
            <div v-if="(phase === 'refused' || phase === 'failed' || phase === 'unconfirmed') && profile.leave_mode?.length" class="hint" data-write="leave">
              <b>{{ t("editor.kachel_install.leave") }}</b>
              <span v-for="(step, i) in profile.leave_mode" :key="i"> {{ say(step.text, lang()) }}</span>
            </div>
          </template>
        </div>
      </template>
    </template>
  </section>
</template>

<style scoped>
.kachel-install { display: grid; gap: 14px; max-width: 900px; padding: 20px; }
.install-steps { display: grid; gap: 10px; padding-left: 18px; }
.install-steps img { display: block; max-width: 260px; margin-top: 6px; border-radius: 8px; }
.install-table { border-collapse: collapse; margin-top: 8px; }
.install-table th, .install-table td { padding: 4px 10px; text-align: left; border-bottom: 1px solid var(--line); }
pre { max-height: 240px; overflow: auto; font-size: 11px; }
.install-confirm { display: flex; gap: 8px; align-items: flex-start; margin: 6px 0; }
.install-plan { margin: 10px 0; padding-left: 18px; font-family: monospace; font-size: 12px; }
.install-recovery { border: 2px solid #E0A030; border-radius: 10px; padding: 10px 14px; background: rgba(224, 160, 48, 0.08); }
.install-recovery p { margin: 6px 0 0; }
.install-prepare { display: grid; gap: 6px; justify-items: start; margin: 8px 0; }
</style>
