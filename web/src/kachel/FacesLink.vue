<script setup lang="ts">
// Kachel Manager: the way to "Wer war das?" (FacesView.vue): in the sidebar once the service is set up, with how many
// faces wait, and as a notice over the overview while any do, which is what a phone opens with. App.vue has the list loaded (watchFaces).
import { vTooltip } from "floating-vue";
import { computed } from "vue";
import { t } from "../i18n";
import { glyph } from "../model/topbar";
import { router } from "../router";
import { openFaces } from "./faces";

defineProps<{ notice?: boolean; tip?: boolean }>();
const count = computed(() => openFaces.value?.faces.length || 0);
const words = (key: string, values = {}) => t(`editor.settings.kachel_faces.open.${key}`, values);
const here = computed(() => router.currentRoute.value.name === "faces");
const open = () => router.push("/faces");
</script>

<template>
  <template v-if="notice">
    <button v-if="count" type="button" id="faces-notice" class="faces-notice" @click="open">
      <span class="mdi">{{ glyph("F0C7B") }}</span>
      <b>{{ count === 1 ? words("notice") : words("notices", { n: count }) }}</b>
      <span class="btn mini">{{ words("assign") }}</span>
    </button>
  </template>
  <button v-else-if="openFaces?.on" id="open-faces" type="button" class="nav-item" data-tip="faces" :aria-current="here ? 'true' : 'false'"
    v-tooltip="tip ? words('nav') : undefined" @click="open">
    <span class="mdi">{{ glyph("F0C7B") }}</span><span class="txt">{{ words("nav") }}</span><span v-if="count" class="faces-count">{{ count }}</span>
  </button>
</template>

<style scoped>
.faces-count { margin-left: auto; min-width: 20px; padding: 1px 6px; border-radius: 999px; background: var(--accent); color: var(--accent-ink); font-size: 11.5px; font-weight: 600; text-align: center; }
.faces-notice { display: flex; align-items: center; gap: 12px; width: 100%; padding: 12px 14px; margin-bottom: 14px; border: 1px solid var(--line); border-radius: 14px; background: var(--surface); color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
.faces-notice .mdi { font-size: 22px; color: var(--accent); }
.faces-notice b { flex: 1; font-weight: 600; }
.faces-notice .btn { border: 1px solid var(--line-strong); }
</style>
