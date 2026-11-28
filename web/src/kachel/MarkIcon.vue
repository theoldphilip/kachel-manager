<script setup lang="ts">
// Kachel Manager: one Kachel mark (marks.ts) as an icon of 1 em in the text colour, the second part at half strength.
import { computed } from "vue";
import { MARKS } from "./marks";

const props = defineProps<{ name: string }>();
const mark = computed(() => MARKS[props.name]);
</script>

<template>
  <svg v-if="mark" class="kachel-mark-icon" viewBox="0 0 24 24" width="1em" height="1em" aria-hidden="true">
    <path :d="mark.path" fill="currentColor" />
    <path v-if="mark.secondaryPath" :d="mark.secondaryPath" fill="currentColor" opacity="0.5" />
  </svg>
</template>

<style scoped>
.kachel-mark-icon { display: inline-block; vertical-align: middle; }
</style>
