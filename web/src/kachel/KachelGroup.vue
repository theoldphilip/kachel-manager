<script setup lang="ts">
// Kachel Manager 0.3.31: one group of a long list, opened and closed with a tap on its head (Philip 2026-12-16). Closed it
// says how it stands ("3 of 4 chosen"); one that misses something says so in red and starts open. Its rows stay in the
// page while closed (v-show), so nothing they hold is lost.
import { ref, watch } from "vue";
import { glyph } from "../model/topbar";

const props = defineProps<{ id: string; title: string; status?: string; warn?: boolean; open?: boolean }>();
const shown = ref(Boolean(props.open || props.warn));
watch(() => props.warn, (warn) => { if (warn) shown.value = true; });
watch(() => props.open, (open) => { if (open) shown.value = true; });
defineExpose({ show: () => { shown.value = true; } });
</script>

<template>
  <div class="kgroup" :class="{ shown }" :data-group="props.id">
    <button type="button" class="kgroup-head" :aria-expanded="shown ? 'true' : 'false'" @click="shown = !shown">
      <span class="mdi kgroup-chevron" aria-hidden="true">{{ glyph(shown ? "F0140" : "F0142") }}</span>
      <span class="kgroup-title">{{ props.title }}</span>
      <span v-if="props.status" class="kgroup-status" :class="{ warn: props.warn }" data-group-status>{{ props.status }}</span>
    </button>
    <div v-show="shown" class="kgroup-body"><slot /></div>
  </div>
</template>

<style scoped>
.kgroup { border-bottom: 1px solid var(--line); }
.kgroup:last-child { border-bottom: 0; }
.kgroup-head { display: flex; align-items: center; gap: 10px; width: 100%; padding: 12px 0; border: 0; background: none; color: var(--ink);
  font: inherit; text-align: left; cursor: pointer; }
.kgroup-chevron { color: var(--muted); font-size: 18px; }
.kgroup-title { font-weight: 600; flex: 1; }
.kgroup-status { font-size: 12.5px; color: var(--muted); }
.kgroup-status.warn { color: var(--danger, #d0473a); font-weight: 600; }
.kgroup-body { padding: 0 0 8px 28px; }
</style>
