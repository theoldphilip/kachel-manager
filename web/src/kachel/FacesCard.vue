<script setup lang="ts">
// Kachel Manager: "Wer klingelt?" under Settings – where the service that knows the faces is, and its key
// (screen_manager/app/kachel_faces.py). The key goes in and never comes back: the page only hears whether one is kept.
import { computed, onMounted, ref } from "vue";
import { getJson, send } from "../api";
import { t } from "../i18n";
import { useUiStore } from "../stores/ui";

type Status = { address: string; key_set: boolean; check?: "" | "ok" | "key" | "away" };

const ui = useUiStore();
const status = ref<Status | null>(null);
const address = ref("");
const key = ref("");
const busy = ref(false);
const changed = computed(() => Boolean(status.value) && (address.value !== status.value!.address || key.value !== ""));

function take(s: Status) {
  status.value = s;
  address.value = s.address;
  key.value = "";
}

onMounted(async () => {
  try { take(await getJson<Status>("kachel/faces")); } catch { /* the card says it is still loading */ }
});

async function ask(path: string, method: string, body?: object) {
  busy.value = true;
  try {
    take(await send<Status>(path, method, body));
  } catch (error: any) {
    ui.toast(error.message);
  } finally {
    busy.value = false;
  }
}
const save = () => ask("kachel/faces", "PUT", { address: address.value, ...(address.value && key.value ? { key: key.value } : {}) });
const check = () => ask("kachel/faces/check", "POST");

const said = computed(() => {
  const s = status.value;
  if (!s) return t("editor.common.loading");
  if (!s.key_set) return t("editor.settings.kachel_faces.state.off");
  return t(`editor.settings.kachel_faces.state.${s.check || "set"}`);
});
const tone = computed(() => (status.value?.check === "ok" ? "good" : status.value?.check ? "update" : ""));
</script>

<template>
  <section class="card" id="kachel-faces">
    <h2>{{ t("editor.settings.kachel_faces.title") }}</h2>
    <p>{{ t("editor.settings.kachel_faces.text") }}</p>
    <div class="field">
      <label class="f-label" for="kachel-faces-address">{{ t("editor.settings.kachel_faces.address") }}</label>
      <input id="kachel-faces-address" v-model.trim="address" maxlength="200" autocomplete="off" spellcheck="false" placeholder="http://…:8770" :disabled="!status || busy" />
    </div>
    <div class="field">
      <label class="f-label" for="kachel-faces-key">{{ t("editor.settings.kachel_faces.key_label") }}</label>
      <input id="kachel-faces-key" v-model.trim="key" type="password" maxlength="256" autocomplete="new-password" :disabled="!status || busy"
        :placeholder="status?.key_set ? t('editor.settings.kachel_faces.key_kept') : ''" />
    </div>
    <div class="actions">
      <button type="button" id="kachel-faces-save" class="btn primary" :disabled="!changed || busy" @click="save">{{ t("editor.settings.kachel_faces.save") }}</button>
      <button v-if="status?.key_set" type="button" id="kachel-faces-check" class="btn quiet" :disabled="changed || busy" @click="check">{{ t("editor.settings.kachel_faces.check") }}</button>
      <span id="kachel-faces-status" class="chip" :class="tone" role="status">{{ said }}</span>
    </div>
    <small>{{ t("editor.settings.kachel_faces.note") }}</small>
  </section>
</template>
