<script setup lang="ts">
// Kachel Manager: the sources of a Spezialanzeige, its tab "Sources" (screen_manager/app/kachel_sources.py). The device
// says in its hello which sources its task needs (the room's temperature, the light, the power meter …); here an entity
// is picked for each, and the room's name. A source left empty is off: the device hides its button.
import { computed, ref, watch } from "vue";
import { getJson, send } from "../api";
import { editorLanguage, t } from "../i18n";
import EntitySelect from "./EntitySelect.vue";
import KachelGroup from "./KachelGroup.vue";
import { KEY_GROUPS, keyGroup } from "./groups";
import { useScreenStore } from "../stores/screen";
import { useUiStore } from "../stores/ui";

type Offered = { key: string; name: Record<string, string>; domains: string[]; device_class: string[]; required: boolean };
type View = {
  kind: string; offered: Offered[]; sources: Record<string, string>; room: string | null; area: string | null;
  choices: Record<string, [string, string][]>; supported: boolean; delivered: boolean; online?: boolean;
};

// `embedded`: shown as the topic "Keys" of the Functions tab (FunctionsPanel.vue, Philip's layout v2a 2026-12-15) – no intro
// and no bar of its own; the tab's one save bar saves it (`changed`, `save`, `summary` below).
const props = defineProps<{ embedded?: boolean }>();
const scr = useScreenStore();
const ui = useUiStore();
const view = ref<View | null>(null);
const sources = ref<Record<string, string>>({});
const room = ref("");
const busy = ref(false);

const route = () => `screens/${encodeURIComponent(scr.currentScreen!.id)}/kachel/sources`;
function take(next: View) {
  view.value = next;
  sources.value = { ...(next.sources || {}) };
  room.value = next.room || "";
}
async function load() {
  view.value = null;
  if (!scr.currentScreen || scr.currentScreen.virtual) return;
  try { take(await getJson<View>(route())); } catch (error: any) { ui.toast(error.message); }
}
watch(() => scr.currentScreen?.id, load, { immediate: true });

// The device names each source in German and English; the editor's language first, then English, then its key.
const nameOf = (source: Offered) => source.name[editorLanguage().slice(0, 2)] || source.name.en || source.name.de || source.key;
const missing = computed(() => (view.value?.offered || []).filter((s) => s.required && !sources.value[s.key]).map((s) => s.key));
const changed = computed(() => JSON.stringify(sources.value) !== JSON.stringify(view.value?.sources || {})
  || room.value.trim() !== (view.value?.room || ""));
function choose(key: string, entity: string) {
  const next = { ...sources.value };
  if (entity) next[key] = entity; else delete next[key];
  sources.value = next;
}

async function save(quiet = false) {
  busy.value = true;
  try {
    take(await send<View>(route(), "PUT", { sources: sources.value, room: room.value.trim() || null }));
    if (!quiet) ui.toast(t("editor.kachel_sources.saved"));
  } catch (error: any) { ui.toast(error.message); throw error; }
  finally { busy.value = false; }
}
function discard() { if (view.value) take(view.value); }
// How many of the offered keys are set, for the topic's line in the Functions tab.
const summary = computed(() => ({ set: (view.value?.offered || []).filter((s) => sources.value[s.key]).length, offered: (view.value?.offered || []).length }));
// 0.3.31 (Philip 2026-12-16): the keys in groups (Haus & Türen, Energie & Auto, Familie & Listen, Weitere), each opened by
// itself; a device whose keys all fall into one group shows them as one list, as before.
const keyGroups = computed(() => KEY_GROUPS.map((group) => {
  const list = (view.value?.offered || []).filter((source) => keyGroup(source) === group);
  return { group, list, set: list.filter((s) => sources.value[s.key]).length, missing: list.some((s) => missing.value.includes(s.key)) };
}).filter((g) => g.list.length));
const groupRefs = ref<Record<string, InstanceType<typeof KachelGroup> | null>>({});
/** Opens the group a key is in (an extra whose key is missing leads here). */
function showKey(key: string) {
  const source = (view.value?.offered || []).find((s) => s.key === key);
  if (source) groupRefs.value[keyGroup(source)]?.show();
}
const chosenKeys = computed(() => Object.keys(sources.value));
const offeredKeys = computed(() => (view.value?.offered || []).map((s) => s.key));
defineExpose({ changed, save, discard, summary, showKey, chosenKeys, offeredKeys });
</script>

<template>
  <div v-if="view" class="kachel-sources" :class="{ embedded: props.embedded }" id="kachel-sources">
    <template v-if="!props.embedded">
    <p class="hint">{{ t("editor.kachel_sources.intro") }}</p>
    <p v-if="scr.currentScreen?.kachel_bare" class="hint warn" data-sources="bare">{{ t("editor.kachel_bare.waiting") }}</p>
    <p v-else-if="view.online === false" class="hint" data-sources="away">{{ t("editor.kachel_bare.away") }}</p>
    <p v-else-if="!view.supported" class="hint warn" data-sources="unsupported">{{ t("editor.kachel_sources.unsupported") }}</p>
    </template>

    <section class="set-card" data-source="room">
      <h4>{{ t("editor.kachel_sources.room.title") }}</h4>
      <p class="hint">{{ view.area ? t("editor.kachel_sources.room.area", { area: view.area }) : t("editor.kachel_sources.room.no_area") }}</p>
      <input id="kachel-room" v-model="room" class="input" type="text" maxlength="60" :placeholder="view.area || ''" />
    </section>

    <section class="set-card" data-source="list">
      <h4>{{ t("editor.kachel_sources.title") }}</h4>
      <p v-if="!view.offered.length" class="hint" data-sources="none">{{ t("editor.kachel_sources.none") }}</p>
      <template v-if="keyGroups.length > 1">
        <KachelGroup v-for="group in keyGroups" :key="group.group" :ref="(el: any) => { groupRefs[group.group] = el; }" :id="group.group"
          :title="t(`editor.kachel_sources.groups.${group.group}`)" :warn="group.missing"
          :status="t('editor.kachel_sources.groups.status', { set: group.set, offered: group.list.length })">
      <div v-for="source in group.list" :key="source.key" class="srow" :data-source="source.key">
        <span class="s-label">{{ nameOf(source) }}<small v-if="source.required" class="req" :class="{ missing: missing.includes(source.key) }">
          {{ t("editor.kachel_sources.required") }}</small></span>
        <div class="s-control">
          <EntitySelect v-if="(view.choices[source.key] || []).length" :id="`kachel-source-${source.key}`" :model-value="sources[source.key] || ''"
            :options="[['', t('editor.kachel_sources.off')], ...view.choices[source.key]]" @update:model-value="(id: string) => choose(source.key, id)" />
          <small v-else class="hint">{{ t("editor.kachel_sources.nothing_fits") }}</small>
        </div>
      </div>
        </KachelGroup>
      </template>
      <template v-else>
      <div v-for="source in view.offered" :key="source.key" class="srow" :data-source="source.key">
        <span class="s-label">{{ nameOf(source) }}<small v-if="source.required" class="req" :class="{ missing: missing.includes(source.key) }">
          {{ t("editor.kachel_sources.required") }}</small></span>
        <div class="s-control">
          <EntitySelect v-if="(view.choices[source.key] || []).length" :id="`kachel-source-${source.key}`" :model-value="sources[source.key] || ''"
            :options="[['', t('editor.kachel_sources.off')], ...view.choices[source.key]]" @update:model-value="(id: string) => choose(source.key, id)" />
          <small v-else class="hint">{{ t("editor.kachel_sources.nothing_fits") }}</small>
        </div>
      </div>
      </template>
      <p class="hint">{{ t("editor.kachel_sources.off_hint") }}</p>
    </section>

    <div v-if="!props.embedded" class="kachel-sources-bar">
      <span class="hint" data-sources="state">{{ changed ? t("editor.kachel_sources.unsaved") : view.delivered ? t("editor.kachel_sources.delivered") : t("editor.kachel_sources.waiting") }}</span>
      <button type="button" class="btn primary" id="kachel-sources-save" :disabled="!changed || busy" @click="save()">{{ t("editor.kachel_sources.save") }}</button>
    </div>
  </div>
</template>

<style scoped>
.kachel-sources { display: grid; gap: 14px; max-width: 900px; }
.req { margin-left: 8px; color: var(--muted); }
.req.missing { color: var(--danger, #d9534f); }
.kachel-sources.embedded { gap: 6px; }
.kachel-sources.embedded .set-card { border: 0; background: none; box-shadow: none; padding: 0; }
.kachel-sources-bar { display: flex; align-items: center; justify-content: flex-end; gap: 14px; }
</style>
