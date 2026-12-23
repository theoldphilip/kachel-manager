<script setup lang="ts">
// Kachel Manager 1.0.7: the football club whose match the screensaver shows (kachel_football.py). The clubs come from the
// add-on when the page of the extra opens; the one chosen stays shown when they cannot be read.
import { computed, ref, watch } from "vue";
import { getJson } from "../api";
import { t } from "../i18n";
import UiSelect from "../components/ui/UiSelect.vue";

export type Team = { id: number; name: string };
const props = defineProps<{ modelValue: Team | null; open: boolean; disabled?: boolean }>();
const emit = defineEmits<{ "update:modelValue": [Team | null] }>();

const teams = ref<Team[]>([]);
const failed = ref(false);
let loading = false;
async function load() {
  if (loading || teams.value.length) return;
  loading = true;
  try {
    const answer = await getJson<{ teams: Team[]; failed?: boolean }>("kachel/football/teams");
    teams.value = answer.teams || [];
    failed.value = !teams.value.length;
  } catch { failed.value = true; }
  loading = false;
}
watch(() => props.open, (open) => { if (open) void load(); }, { immediate: true });

const known = computed(() => {
  const mine = props.modelValue;
  return mine && !teams.value.some((team) => team.id === mine.id) ? [mine, ...teams.value] : teams.value;
});
const choices = computed(() => [["", t("editor.kachel_functions.extras.football.none")] as [string, string],
  ...known.value.map((team) => [String(team.id), team.name] as [string, string])]);
const chosen = computed({
  get: () => (props.modelValue ? String(props.modelValue.id) : ""),
  set: (id: string) => {
    const team = known.value.find((item) => String(item.id) === id);
    emit("update:modelValue", team ? { id: team.id, name: team.name } : null);
  },
});
</script>

<template>
  <UiSelect id="football-team" v-model="chosen" :options="choices" :disabled="disabled" />
  <p v-if="failed" class="hint warn" id="football-failed">{{ t("editor.kachel_functions.extras.football.failed") }}</p>
  <p class="kf-id">{{ t("editor.kachel_functions.extras.football.source") }}</p>
</template>
