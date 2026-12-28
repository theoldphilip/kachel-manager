<script setup lang="ts">
// Kachel Manager: backups under Settings (screen_manager/app/kachel_backup.py, wish of 2026-12-28): make one, keep one a
// night, download, read in, and put one back on the same device or another. A layout for a grid the target cannot take is
// laid out anew here (adaptGrid), as the editor does when a layout is copied.
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { getJson, send } from "../api";
import UiSelect from "../components/ui/UiSelect.vue";
import { useConfirm } from "../composables/useConfirm";
import { editorLanguage, t } from "../i18n";
import { adaptGrid } from "../model/pages";
import { useInventoryStore } from "../stores/inventory";
import { useUiStore } from "../stores/ui";
import type { PageGrid, PageLayout } from "../types";

type Kind = "auto" | "hand" | "before" | "file";
type Part = "pages" | "functions" | "sources" | "notices" | "saver" | "settings";
type Backup = { id: string; made: number; kind: Kind; devices: { name: string; parts: Part[] }[] };
type Outcome = { ok: boolean; error?: string; left?: string[]; by_hand?: string[] };
type Job = { running: boolean; part?: string | null; name?: string; error?: string; result?: Partial<Record<Part, Outcome>> | null };
type State = { nightly: boolean; backups: Backup[]; targets: [string, string][]; job: Job | null };
type Plan = { same: boolean; parts: Part[]; why: Partial<Record<Part, string>>;
  pages?: { way: "same" | "chosen" | "adapt"; grid: PageGrid; most: { pages: number; barItems: number }; layout?: PageLayout; sourceGrid?: PageGrid } };

const FIRST = 5;
const ui = useUiStore();
const inv = useInventoryStore();
const { confirm } = useConfirm();
const word = (key: string, values: Record<string, unknown> = {}) => t(`editor.settings.kachel_backup.${key}`, values);
const state = ref<State | null>(null);
const busy = ref(false);
const whole = ref(false);
const open = ref("");           // the backup being put back
const from = ref(0);
const to = ref("");
const plan = ref<Plan | null>(null);
const chosen = ref<Part[]>([]);
const job = ref<Job | null>(null);
const picker = ref<HTMLInputElement | null>(null);
let timer = 0;

const shown = computed(() => (state.value?.backups || []).slice(0, whole.value ? undefined : FIRST));
const when = (at: number) => new Intl.DateTimeFormat(editorLanguage(), { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }).format(at * 1000);
const backup = computed(() => state.value?.backups.find((b) => b.id === open.value));
const sources = computed(() => (backup.value?.devices || []).map((d, i) => [i, d.name] as [number, string]));
const targets = computed(() => [["", word("choose")], ...(state.value?.targets || [])] as [string, string][]);

onMounted(async () => {
  try { state.value = await getJson<State>("kachel/backups"); } catch { return; /* the card says it is still loading */ }
  if (state.value?.job?.running) { job.value = state.value.job; follow(); }
});
onBeforeUnmount(() => clearTimeout(timer));

async function doing(what: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  try { await what(); } catch (error: any) { ui.toast(error.message); } finally { busy.value = false; }
}
const nightly = () => doing(async () => { state.value = await send<State>("kachel/backups", "PUT", { nightly: !state.value!.nightly }); });
const make = () => doing(async () => { state.value = await send<State>("kachel/backups", "POST"); ui.toast(word("made")); });
async function readIn(event: Event) {
  const input = event.target as HTMLInputElement, file = input.files?.[0];
  input.value = "";
  if (!file) return;
  await doing(async () => {
    let data: unknown;
    try { data = JSON.parse(await file.text()); } catch { throw new Error(word("bad_file")); }
    state.value = await send<State>("kachel/backups/file", "POST", data);
    ui.toast(word("read"));
  });
}
async function drop(id: string) {
  if (!(await confirm(word("delete_confirm"), { confirm: word("delete"), danger: true }))) return;
  await doing(async () => { state.value = await send<State>(`kachel/backups/${id}`, "DELETE"); if (open.value === id) open.value = ""; });
}

function start(id: string) {
  open.value = open.value === id ? "" : id;
  from.value = 0; to.value = ""; plan.value = null;
  if (!job.value?.running) job.value = null;
}
let asked = 0;
async function look() {
  plan.value = null;
  const mine = ++asked;
  if (!to.value) return;
  try {
    const found = await getJson<Plan>(`kachel/backups/${open.value}/plan?device=${from.value}&target=${encodeURIComponent(to.value)}`);
    if (mine !== asked) return;
    plan.value = found;
    chosen.value = found.parts.filter((part) => !found.why[part]);
  } catch (error: any) { if (mine === asked) ui.toast(error.message); }
}
const pick = (which: "from" | "to", value: any) => { if (which === "from") from.value = value; else to.value = value; void look(); };
const toggle = (part: Part) => { chosen.value = chosen.value.includes(part) ? chosen.value.filter((p) => p !== part) : [...chosen.value, part]; };
async function go() {
  const now = plan.value, name = state.value?.targets.find(([id]) => id === to.value)?.[1] || "";
  if (!now || !chosen.value.length || !(await confirm(word("confirm", { name }), { confirm: word("go"), danger: true }))) return;
  await doing(async () => {
    const body: Record<string, unknown> = { device: from.value, target: to.value, parts: chosen.value };
    const pages = now.pages;
    if (chosen.value.includes("pages") && pages?.way === "adapt") {
      body.layout = adaptGrid(pages.layout!, pages.sourceGrid!, { ...pages.grid, ...pages.most });
      body.grid = pages.grid;
    }
    job.value = await send<Job>(`kachel/backups/${open.value}/restore`, "POST", body);
    follow();
  });
}
function follow() {
  clearTimeout(timer);
  timer = window.setTimeout(async () => {
    try { job.value = await getJson<Job>("kachel/backups/job"); } catch { /* asked again */ }
    if (job.value?.running) return follow();
    void inv.refresh(false);
    try { state.value = await getJson<State>("kachel/backups"); } catch { /* the list stays */ }
  }, 700);
}
const results = computed(() => Object.entries(job.value?.result || {}) as [Part, Outcome][]);
</script>

<template>
  <section class="card" id="kachel-backup">
    <h2>{{ word("title") }}</h2>
    <p>{{ word("text") }}</p>
    <p v-if="!state" role="status">{{ t("editor.common.loading") }}</p>
    <template v-else>
      <div class="kb-row">
        <span class="kb-label">{{ word("nightly") }}<small>{{ word("nightly_about") }}</small></span>
        <button type="button" class="switch" role="switch" id="kachel-backup-nightly" :aria-checked="state.nightly" :aria-label="word('nightly')" :disabled="busy" @click="nightly"></button>
      </div>
      <div class="actions">
        <button type="button" class="btn primary" id="kachel-backup-now" :disabled="busy" @click="make">{{ word("now") }}</button>
        <button type="button" class="btn quiet" :disabled="busy" @click="picker?.click()">{{ word("file") }}</button>
        <input ref="picker" id="kachel-backup-file" type="file" accept=".json,application/json" hidden @change="readIn" />
      </div>
      <div v-if="job" class="kb-job" id="kachel-backup-job" role="status">
        <p v-if="job.running">{{ word("running", { part: word(`part.${job.part || "before"}`) }) }}</p>
        <p v-else-if="job.error">{{ job.error }}</p>
        <template v-else>
          <h3>{{ word("done", { name: job.name }) }}</h3>
          <ul>
            <li v-for="[part, out] in results" :key="part" :class="{ bad: !out.ok }">
              <b>{{ word(`part.${part}`) }}:</b> {{ out.ok ? word("ok") : out.error }}
              <small v-if="out.left?.length">{{ word("left", { what: out.left.join(", ") }) }}</small>
              <small v-if="out.by_hand?.length">{{ word("by_hand", { what: out.by_hand.join(", ") }) }}</small>
            </li>
          </ul>
        </template>
      </div>
      <p v-if="!state.backups.length" class="kb-muted">{{ word("none") }}</p>
      <div v-for="one in shown" :key="one.id" class="kb-one">
        <div class="kb-row">
          <span class="kb-label">{{ when(one.made) }}<small>{{ word(`kind.${one.kind}`) }} · {{ one.devices.length === 1 ? one.devices[0].name : t("editor.settings.kachel_backup.devices", { n: one.devices.length }, one.devices.length) }}</small></span>
          <button type="button" class="btn quiet" data-backup="open" :aria-expanded="open === one.id" :disabled="job?.running" @click="start(one.id)">{{ open === one.id ? word("cancel") : word("open") }}</button>
        </div>
        <div v-if="open === one.id" class="kb-open">
          <div class="kb-row" v-if="one.devices.length > 1">
            <span class="kb-label">{{ word("from") }}</span>
            <UiSelect id="kachel-backup-from" :model-value="from" :options="sources" :disabled="busy" @update:model-value="pick('from', $event)" />
          </div>
          <div class="kb-row">
            <span class="kb-label">{{ word("to") }}</span>
            <UiSelect id="kachel-backup-to" :model-value="to" :options="targets" :disabled="busy" @update:model-value="pick('to', $event)" />
          </div>
          <template v-if="plan">
            <div v-for="part in plan.parts" :key="part" class="kb-row">
              <span class="kb-label">{{ word(`part.${part}`) }}<small v-if="plan.why[part]">{{ plan.why[part] }}</small><small v-else-if="part === 'pages' && plan.pages?.way === 'adapt'">{{ word("adapt") }}</small></span>
              <button type="button" class="switch" role="switch" :data-part="part" :aria-checked="chosen.includes(part)" :aria-label="word(`part.${part}`)" :disabled="busy || Boolean(plan.why[part])" @click="toggle(part)"></button>
            </div>
            <p v-if="!plan.same" class="kb-muted">{{ word("other") }}</p>
            <p class="kb-muted">{{ word("safe") }}</p>
          </template>
          <div class="actions">
            <button v-if="plan" type="button" class="btn primary" id="kachel-backup-go" :disabled="busy || job?.running || !chosen.length" @click="go">{{ word("go") }}</button>
            <a class="btn quiet" :href="`api/kachel/backups/${one.id}`" download>{{ word("download") }}</a>
            <button type="button" class="btn quiet" data-backup="delete" :disabled="busy" @click="drop(one.id)">{{ word("delete") }}</button>
          </div>
        </div>
      </div>
      <button v-if="!whole && state.backups.length > FIRST" type="button" class="btn quiet" @click="whole = true">{{ word("more") }}</button>
    </template>
  </section>
</template>

<style scoped>
.kb-row { display: flex; align-items: center; justify-content: space-between; gap: 14px; min-height: 48px; border-top: 1px solid var(--line); }
.kb-label { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.kb-label small, .kb-job small { display: block; color: var(--muted); }
/* The select stands in its own component, below a root that draws nothing: only :deep reaches it. */
.kb-row :deep(.ui-select) { width: auto; flex: 0 1 60%; }
.kb-open { padding: 0 0 10px 18px; }
.kb-muted { color: var(--muted); }
.kb-job { border: 1px solid var(--line); border-radius: 12px; padding: 10px 14px; margin: 10px 0; }
.kb-job h3 { margin: 0 0 6px; font-size: 14px; }
.kb-job ul { margin: 0; padding: 0; list-style: none; }
.kb-job li { padding: 4px 0; overflow-wrap: anywhere; }
.kb-job .bad { color: var(--danger, #db4437); }
</style>
