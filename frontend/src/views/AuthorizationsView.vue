<script setup>
import { computed, ref, watch } from 'vue'
import { errorMessage } from '../api/http'
import { ticketsApi } from '../api/tickets'
import { useAuthStore } from '../stores/auth'
import { formatDateTime, timeAgo } from '../utils/format'
import {
  APPROVAL_COLORS, APPROVAL_ICONS, APPROVAL_LABELS, STATUS_COLORS, STATUS_LABELS, label,
} from '../utils/labels'

// Tickets donde me mencionaron con @ (supervisores, jefes, directores) y los que esperan mi autorización
const auth = useAuthStore()

const tab = ref(auth.canAuthorize ? 'pending' : 'all')
const tickets = ref([])
const loading = ref(false)
const error = ref('')

function mine(ticket) {
  return ticket.participants?.find((p) => p.user_id === auth.user?.id)
}

const empty = computed(() =>
  tab.value === 'pending'
    ? { title: 'Nada por autorizar', text: 'Cuando alguien te pida autorizar un ticket, aparecerá aquí.' }
    : { title: 'Sin menciones', text: 'Aquí verás los tickets en los que te mencionen con @.' },
)

async function load() {
  loading.value = true
  error.value = ''
  try {
    tickets.value = await ticketsApi.authorizations(tab.value === 'pending')
  } catch (e) {
    tickets.value = []
    error.value = errorMessage(e, 'No se pudieron cargar las autorizaciones')
  } finally {
    loading.value = false
  }
}

watch(tab, load, { immediate: true })
</script>

<template>
  <header class="mb-6">
    <h2 class="text-h5 mb-1">{{ auth.canAuthorize ? 'Autorizaciones' : 'Menciones' }}</h2>
    <p class="text-body-2 text-secondary-label">
      Tickets en los que te mencionaron. Puedes revisarlos y escribir en la conversación<template
        v-if="auth.canAuthorize">; si te lo piden, autorizarlos o no</template>.
    </p>
  </header>

  <v-tabs v-if="auth.canAuthorize" v-model="tab" color="primary" class="mb-4">
    <v-tab value="pending" data-tour="auth-tab-pending" prepend-icon="shield-check">Por autorizar</v-tab>
    <v-tab value="all" data-tour="auth-tab-all" prepend-icon="at-sign">Donde me mencionan</v-tab>
  </v-tabs>

  <v-alert v-if="error" type="error" class="mb-4">
    {{ error }}
    <template #append>
      <v-btn variant="text" @click="load">Reintentar</v-btn>
    </template>
  </v-alert>

  <v-progress-linear v-if="loading" indeterminate color="primary" class="mb-4" />

  <v-card v-if="!loading && !error && !tickets.length" class="pa-8" data-tour="auth-empty">
    <v-empty-state :title="empty.title" :text="empty.text" icon="inbox" />
  </v-card>

  <div v-else class="d-flex flex-column ga-3">
    <v-card
      v-for="(t, i) in tickets"
      :key="t.id"
      :data-tour="i === 0 ? 'auth-ticket' : undefined"
      :to="{ name: 'ticket-detail', params: { id: t.id } }"
      class="pa-4"
    >
      <div class="d-flex flex-wrap align-center ga-2 mb-1">
        <span class="text-secondary-label text-body-2">#{{ t.id }}</span>
        <span class="font-weight-medium">{{ t.incidencia }} · {{ t.subincidencia }}</span>
        <v-spacer />
        <v-chip
          v-if="mine(t)?.approval_status"
          :color="APPROVAL_COLORS[mine(t).approval_status]"
          :prepend-icon="APPROVAL_ICONS[mine(t).approval_status]"
          size="small"
        >
          {{ label(APPROVAL_LABELS, mine(t).approval_status) }}
        </v-chip>
        <v-chip :color="STATUS_COLORS[t.status]" size="small">{{ label(STATUS_LABELS, t.status) }}</v-chip>
      </div>
      <div class="text-body-2 text-secondary-label">
        {{ t.created_by_user_name ?? '—' }}
        <template v-if="t.location_name"> · {{ t.location_name }}</template>
        · <span :title="formatDateTime(t.created_at)">{{ timeAgo(t.created_at) }}</span>
      </div>
      <p class="text-body-2 mt-2 mb-0 description">{{ t.description }}</p>
      <div v-if="mine(t)?.approval_status === 'pending'" class="text-caption mt-2">
        Te lo pidió {{ mine(t).approval_requested_by_name ?? '—' }}
        el {{ formatDateTime(mine(t).approval_requested_at) }}
      </div>
    </v-card>
  </div>
</template>

<style scoped>
.description {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  white-space: pre-wrap;
}
</style>
