<script setup lang="ts">
// Kachel Manager 0.3.32 (Philip 2026-12-16: "die Entitätennamen irgendwie sichtbar bekommen, sonst kann ich die Felder
// schlecht füllen"): a choice of a Home Assistant entity that shows its entity id small and grey under its name, in the
// field and in the list, finds it by name or by id ("evcc_grid"), and copies the id with a tap on the small button.
// Same props and event as UiSelect, so it stands in for it; the option "" is "none".
import { computed, ref } from "vue";
import { ListboxContent, ListboxFilter, ListboxItem, ListboxRoot, PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from "reka-ui";
import { matchesWords, queryWords } from "../model/search";
import { glyph } from "../model/topbar";
import { t } from "../i18n";
import Icon from "../components/ui/Icon.vue";

const props = defineProps<{ modelValue: string; options: readonly (readonly [string, string])[]; id?: string; placeholder?: string; disabled?: boolean }>();
const emit = defineEmits<{ "update:modelValue": [value: string] }>();
const open = ref(false);
const query = ref("");
const copied = ref(false);
const current = computed(() => props.options.find(([value]) => value === props.modelValue));
const shown = computed(() => {
  const words = queryWords(query.value);
  return words.length ? props.options.filter(([value, text]) => matchesWords(words, text, value)) : props.options;
});
function toggle(value: boolean) {
  open.value = value && !props.disabled;
  if (!value) query.value = "";
}
function pick(value: unknown) {
  if (typeof value !== "string") return;
  const found = props.options.find(([key]) => (key || "\u0000none") === value);
  if (found) emit("update:modelValue", found[0]);
  toggle(false);
}
async function copy() {
  if (!props.modelValue) return;
  try { await navigator.clipboard?.writeText(props.modelValue); copied.value = true; setTimeout(() => { copied.value = false; }, 1500); } catch { /* no clipboard here */ }
}
</script>

<template>
  <span class="kachel-entity-select">
    <PopoverRoot :open="open" @update:open="toggle">
      <PopoverTrigger as-child>
        <button type="button" :id="props.id" class="ui-select kes-trigger" :disabled="props.disabled" :data-entity="props.modelValue || undefined">
          <span class="kes-text">
            <span class="kes-name" :class="{ 'kes-placeholder': !current || !props.modelValue && !current[1] }">{{ current ? current[1] : props.placeholder || "" }}</span>
            <small v-if="props.modelValue" class="kes-id">{{ props.modelValue }}</small>
          </span>
          <Icon name="chevron-down" />
        </button>
      </PopoverTrigger>
      <PopoverPortal>
        <PopoverContent class="ui-popover ui-picker" :style="{ width: '340px' }" align="start" :side-offset="6" :collision-padding="8">
          <ListboxRoot highlight-on-hover @update:model-value="pick">
            <label class="ui-picker-search">
              <Icon name="magnify" />
              <ListboxFilter v-model="query" auto-focus :placeholder="t('editor.kachel_functions.entity_search')" :aria-label="t('editor.kachel_functions.entity_search')" />
            </label>
            <ListboxContent class="ui-picker-list">
              <ListboxItem v-for="[value, text] in shown" :key="value || 'none'" :value="value || '\u0000none'" class="ui-menu-item kes-item" :data-option="value">
                <span class="kes-text"><span class="kes-name">{{ text }}</span><small v-if="value" class="kes-id">{{ value }}</small></span>
                <Icon v-if="value === props.modelValue" name="check" />
              </ListboxItem>
              <div v-if="!shown.length" class="ui-picker-empty">{{ t("editor.kachel_functions.nothing_found") }}</div>
            </ListboxContent>
          </ListboxRoot>
        </PopoverContent>
      </PopoverPortal>
    </PopoverRoot>
    <button v-if="props.modelValue" type="button" class="kes-copy" :title="t('editor.kachel_functions.copy_id')" :aria-label="t('editor.kachel_functions.copy_id')"
      data-copy-id @click="copy"><span class="mdi">{{ glyph(copied ? "F012C" : "F018F") }}</span></button>
  </span>
</template>

<style scoped>
.kachel-entity-select { display: inline-flex; align-items: center; gap: 4px; min-width: 0; max-width: 100%; }
.kes-trigger { display: inline-flex; align-items: center; justify-content: space-between; gap: 8px; min-width: 200px; max-width: 340px; text-align: left; }
.kes-text { display: flex; flex-direction: column; min-width: 0; line-height: 1.25; }
.kes-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.kes-placeholder { color: var(--muted); }
.kes-id { font-size: 11.5px; color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-family: ui-monospace, monospace; }
.kes-item { justify-content: space-between; }
.kes-copy { border: 0; background: none; color: var(--muted); cursor: pointer; padding: 4px; border-radius: 8px; font-size: 15px; }
.kes-copy:hover { background: var(--surface-2); color: var(--ink); }
</style>
