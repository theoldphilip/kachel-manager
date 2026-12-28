<script setup lang="ts">
// Kachel Manager: one setting of a device (allSettings.ts), with the control its kind has.
import { computed, ref } from "vue";
import { t } from "../i18n";
import { glyph } from "../model/topbar";
import UiSelect from "../components/ui/UiSelect.vue";
import { slider, type SettingsRow } from "./allSettings";

const props = defineProps<{ row: SettingsRow; path?: string; disabled?: boolean }>();
const emit = defineEmits<{ set: [value: string] }>();
const range = computed(() => slider(props.row));
const dragged = ref<number | null>(null);
const choices = computed(() => (props.row.options || []).map((option, i) => [String(i), option] as [string, string]));
function drop(event: Event) {
  dragged.value = null;
  emit("set", (event.target as HTMLInputElement).value);
}
</script>

<template>
  <div class="kset" :data-setting="row.id || row.label">
    <div class="kset-text">
      <b>{{ row.label }}</b>
      <small v-if="path" class="kset-path">{{ path }}</small>
      <small v-if="row.sub">{{ row.sub }}</small>
    </div>
    <div class="kset-control">
      <template v-if="row.here">
        <span v-if="row.kind !== 'switch' && row.value" class="kset-value">{{ row.value }}</span>
        <span class="kset-here">{{ t("editor.screen_settings.kachel_settings.here") }}</span>
      </template>
      <button v-else-if="row.kind === 'switch'" type="button" class="switch" role="switch" :aria-checked="row.on ? 'true' : 'false'"
        :aria-label="row.label" :disabled="disabled" @click="emit('set', row.on ? 'off' : 'on')"></button>
      <UiSelect v-else-if="row.kind === 'choice'" :model-value="String(row.current ?? -1)" :options="choices" :placeholder="row.value"
        :aria-label="row.label" :disabled="disabled" @update:model-value="(value: string) => emit('set', value)" />
      <template v-else-if="range">
        <output class="kset-value">{{ dragged === null ? row.value : row.value.replace(/^\d+/, String(dragged)) }}</output>
        <input type="range" min="0" :max="range.max" :value="range.now" :aria-label="row.label" :disabled="disabled"
          @input="dragged = Number(($event.target as HTMLInputElement).value)" @change="drop" />
      </template>
      <div v-else class="step">
        <button type="button" :aria-label="t('editor.screen_settings.lower', { name: row.label })" :disabled="disabled" @click="emit('set', '-')"><span class="mdi">{{ glyph("F0374") }}</span></button>
        <output>{{ row.value }}</output>
        <button type="button" :aria-label="t('editor.screen_settings.higher', { name: row.label })" :disabled="disabled" @click="emit('set', '+')"><span class="mdi">{{ glyph("F0415") }}</span></button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.kset { display: flex; align-items: center; gap: 16px; padding: 12px 0; border-top: 1px solid var(--line); }
.kset:first-child { border-top: 0; }
.kset-text { display: grid; gap: 2px; flex: 1; min-width: 0; }
.kset-text b { font-weight: 600; }
.kset-text small { color: var(--muted); font-size: 12.5px; line-height: 1.35; }
.kset-control { display: flex; align-items: center; gap: 12px; flex: none; max-width: 60%; }
.kset-value { color: var(--muted); font-variant-numeric: tabular-nums; }
.kset-here { font-size: 12.5px; color: var(--muted); padding: 4px 10px; border-radius: 999px; background: var(--surface-2); }
.kset input[type="range"] { width: 200px; accent-color: var(--accent); }
@media (max-width: 560px) {
  .kset { flex-wrap: wrap; gap: 8px 16px; }
  .kset:has(input[type="range"]) .kset-control { width: 100%; max-width: none; }
  .kset input[type="range"] { flex: 1; width: auto; }
}
</style>
