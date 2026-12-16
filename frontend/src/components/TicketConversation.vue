<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { errorMessage } from '../api/http'
import { ticketsApi, usersApi } from '../api/tickets'
import { useAuthStore } from '../stores/auth'
import { formatDateTime, initials, timeAgo } from '../utils/format'
import { MAX_TEXT, ROLE_LABELS, isFinal, label } from '../utils/labels'

const props = defineProps({
  ticket: { type: Object, required: true },
})

// commented: se guardó un mensaje; si llevaba menciones, el ticket cambió (participantes)
const emit = defineEmits(['commented'])

const auth = useAuthStore()

const comments = ref([])
const loading = ref(false)
const error = ref('')
const body = ref('')
const internal = ref(false)
const sending = ref(false)

// --- Menciones con @ ---
const composer = ref(null)
const mentions = ref([]) // personas elegidas en el buscador: { id, name, email, location_name, can_authorize }
const requestAuth = ref(false)
const mentionQuery = ref(null) // texto escrito después del @ (null = buscador cerrado)
const mentionStart = ref(0) // posición del @ en el texto
const results = ref([])
const searching = ref(false)
const highlighted = ref(0)
let searchTimer = null
let searchSeq = 0

const closed = computed(() => isFinal(props.ticket.status))

// Si yo tengo una autorización pendiente y se la pido a alguien más, la mía queda turnada
const myPendingApproval = computed(() =>
  (props.ticket.participants ?? []).some(
    (p) => p.user_id === auth.user?.id && p.approval_status === 'pending',
  ),
)

// La descripción del ticket se muestra como el primer mensaje de la conversación
const messages = computed(() => [
  {
    id: 'description',
    user_id: props.ticket.created_by_user_id,
    user_name: props.ticket.created_by_user_name,
    user_role: null,
    body: props.ticket.description,
    is_internal: false,
    created_at: props.ticket.created_at,
    isDescription: true,
  },
  ...comments.value,
])

const participantIds = computed(() => new Set((props.ticket.participants ?? []).map((p) => p.user_id)))

// Nombres que se resaltan como mención dentro de los mensajes (@Nombre)
const mentionNames = computed(() =>
  [...new Set((props.ticket.participants ?? []).map((p) => p.name).filter(Boolean))].sort(
    (a, b) => b.length - a.length,
  ),
)

function escapeRegex(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

// Parte el texto en trozos normales y menciones, para resaltar sin usar v-html
function segments(text) {
  if (!mentionNames.value.length || !text?.includes('@')) return [{ text, mention: false }]
  const re = new RegExp(`@(${mentionNames.value.map(escapeRegex).join('|')})`, 'g')
  const parts = []
  let last = 0
  for (const match of text.matchAll(re)) {
    if (match.index > last) parts.push({ text: text.slice(last, match.index), mention: false })
    parts.push({ text: match[0], mention: true })
    last = match.index + match[0].length
  }
  if (last < text.length) parts.push({ text: text.slice(last), mention: false })
  return parts
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    comments.value = await ticketsApi.comments(props.ticket.id)
  } catch (e) {
    error.value = errorMessage(e, 'No se pudo cargar la conversación')
  } finally {
    loading.value = false
  }
}

function textareaEl() {
  return composer.value?.$el?.querySelector('textarea')
}

// Busca si el cursor está justo después de "@algo" para abrir el buscador
function detectMention() {
  const el = textareaEl()
  if (!el) return
  const before = body.value.slice(0, el.selectionStart)
  const match = before.match(/(^|\s)@([\p{L}\p{N}._-]{0,40})$/u)
  if (!match) return closeMention()
  mentionStart.value = before.length - match[2].length - 1
  mentionQuery.value = match[2]
  highlighted.value = 0
  scheduleSearch()
}

function scheduleSearch() {
  clearTimeout(searchTimer)
  const q = mentionQuery.value ?? ''
  // Con menos de 2 letras solo se muestran los supervisores sugeridos del ticket
  if (q.length === 1) {
    results.value = results.value.filter((u) => u.suggested)
  }
  searchTimer = setTimeout(async () => {
    const seq = ++searchSeq
    searching.value = true
    try {
      const found = await usersApi.search(q, props.ticket.id)
      if (seq !== searchSeq) return // ya hay una búsqueda más nueva
      // Ni yo ni quien levantó el ticket (ya recibe todo) se pueden mencionar
      results.value = found.filter(
        (u) =>
          u.id !== auth.user?.id &&
          (internal.value ? isStaffRole(u) : u.id !== props.ticket.created_by_user_id),
      )
    } catch {
      results.value = []
    } finally {
      if (seq === searchSeq) searching.value = false
    }
  }, 250)
}

function closeMention() {
  mentionQuery.value = null
  results.value = []
  clearTimeout(searchTimer)
}

async function pick(user) {
  const el = textareaEl()
  const end = el ? el.selectionStart : body.value.length
  const insert = `@${user.name} `
  body.value = body.value.slice(0, mentionStart.value) + insert + body.value.slice(end)
  if (!mentions.value.some((m) => m.id === user.id)) mentions.value.push(user)
  closeMention()
  await nextTick()
  const pos = mentionStart.value + insert.length
  el?.focus()
  el?.setSelectionRange(pos, pos)
}

function removeMention(user) {
  mentions.value = mentions.value.filter((m) => m.id !== user.id)
  body.value = body.value.replaceAll(`@${user.name} `, '').replaceAll(`@${user.name}`, '')
  if (!mentions.value.length) requestAuth.value = false
}

// Teclado del buscador: flechas para moverse, Enter/Tab para elegir, Esc para cerrar
function onKeydown(event) {
  if (mentionQuery.value === null || !results.value.length) return
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    highlighted.value = (highlighted.value + 1) % results.value.length
  } else if (event.key === 'ArrowUp') {
    event.preventDefault()
    highlighted.value = (highlighted.value - 1 + results.value.length) % results.value.length
  } else if ((event.key === 'Enter' && !event.ctrlKey && !event.metaKey) || event.key === 'Tab') {
    event.preventDefault()
    pick(results.value[highlighted.value])
  } else if (event.key === 'Escape') {
    event.preventDefault()
    closeMention()
  }
}

// Solo cuentan las menciones que siguen escritas en el mensaje
// En notas internas solo se menciona a Soporte/Admin (solo les avisa; no pide autorización)
const isStaffRole = (u) => ['support', 'admin'].includes(u.role)
const activeMentions = computed(() =>
  mentions.value.filter((m) => body.value.includes(`@${m.name}`) && (!internal.value || isStaffRole(m))),
)
// La autorización solo se pide a quien tiene "Puede autorizar tickets"; a los demás solo se les menciona
const approvers = computed(() => (internal.value ? [] : activeMentions.value.filter((m) => m.can_authorize)))
const mentionOnly = computed(() => activeMentions.value.filter((m) => !m.can_authorize))
const asking = computed(() => requestAuth.value && approvers.value.length > 0)

watch(approvers, (list) => {
  if (!list.length) requestAuth.value = false
})

async function send() {
  const text = body.value.trim()
  if (!text || sending.value) return
  sending.value = true
  error.value = ''
  const ids = activeMentions.value.map((m) => m.id)
  try {
    const comment = await ticketsApi.addComment(
      props.ticket.id,
      text,
      auth.isStaff && internal.value,
      ids,
      asking.value,
    )
    comments.value.push(comment)
    body.value = ''
    internal.value = false
    mentions.value = []
    requestAuth.value = false
    closeMention()
    emit('commented', { mentioned: ids.length > 0 })
  } catch (e) {
    error.value = errorMessage(e, 'No se pudo enviar el comentario')
  } finally {
    sending.value = false
  }
}

function roleOf(m) {
  if (m.isDescription) return 'Solicitante'
  if (participantIds.value.has(m.user_id) && m.user_role === 'user') return 'Mencionado'
  return m.user_role ? label(ROLE_LABELS, m.user_role) : ''
}

function mentionSubtitle(u) {
  return [u.location_name, u.email].filter(Boolean).join(' · ')
}

// Al cambiar entre mensaje y nota interna se cierra el buscador (cambia a quién se puede mencionar)
watch(internal, (value) => {
  closeMention()
  if (value) requestAuth.value = false
})

watch(() => props.ticket.id, load, { immediate: true })

defineExpose({ load })

</script>

<template>
  <v-card class="pa-5 conversation">
    <div class="d-flex align-center mb-4">
      <v-icon icon="message-square" size="18" class="mr-2 text-secondary-label" />
      <span class="font-weight-medium">Conversación</span>
      <v-progress-circular v-if="loading" indeterminate size="14" width="2" class="ml-3" color="primary" />
    </div>

    <v-alert v-if="error" type="error" density="compact" class="mb-4" closable @click:close="error = ''">
      {{ error }}
    </v-alert>

    <div class="thread">
      <div
        v-for="m in messages"
        :key="m.id"
        class="message"
        :class="{ 'message--internal': m.is_internal }"
      >
        <v-avatar :color="m.user_role === 'user' || m.isDescription ? 'secondary' : 'primary'" size="34" class="flex-shrink-0">
          <span class="avatar-initials">{{ initials(m.user_name) || '?' }}</span>
        </v-avatar>

        <div class="message-body">
          <div class="d-flex flex-wrap align-center ga-2 mb-1">
            <span class="font-weight-medium">{{ m.user_name ?? 'Usuario eliminado' }}</span>
            <span v-if="roleOf(m)" class="text-caption text-secondary-label">{{ roleOf(m) }}</span>
            <v-chip v-if="m.is_internal" color="warning" prepend-icon="lock" size="x-small">Nota interna</v-chip>
            <span class="text-caption text-secondary-label" :title="formatDateTime(m.created_at)">
              · {{ timeAgo(m.created_at) }}
            </span>
          </div>
          <div class="message-text">
            <template v-for="(part, i) in segments(m.body)" :key="i">
              <span v-if="part.mention" class="mention">{{ part.text }}</span>
              <template v-else>{{ part.text }}</template>
            </template>
          </div>
        </div>
      </div>
    </div>

    <v-divider class="my-4" />

    <div v-if="closed" class="text-body-2 text-secondary-label d-flex align-center">
      <v-icon icon="lock" size="16" class="mr-2" />
      El ticket está {{ ticket.status === 'cancelled' ? 'cancelado' : 'cerrado' }}; ya no se pueden agregar comentarios.
    </div>

    <form v-else @submit.prevent="send">
      <div class="composer-wrap" data-tour="ticket-composer">
        <v-textarea
          ref="composer"
          v-model="body"
          :placeholder="internal ? 'Nota visible solo para Soporte… Usa @ para avisar a alguien de Soporte' : 'Escribe una respuesta… Usa @ para mencionar a alguien'"
          rows="3"
          auto-grow
          max-rows="12"
          :maxlength="MAX_TEXT"
          hide-details
          :class="{ 'composer--internal': internal }"
          @input="detectMention"
          @click="detectMention"
          @keyup.left="detectMention"
          @keyup.right="detectMention"
          @keydown="onKeydown"
          @blur="closeMention"
          @keydown.ctrl.enter.prevent="send"
          @keydown.meta.enter.prevent="send"
        />

        <!-- Buscador de personas al escribir @ -->
        <v-card
          v-if="mentionQuery !== null && (mentionQuery.length >= 2 || results.length)"
          class="mention-menu"
          elevation="6"
        >
          <div v-if="searching && !results.length" class="pa-3 text-body-2 text-secondary-label">Buscando…</div>
          <div v-else-if="!results.length" class="pa-3 text-body-2 text-secondary-label">
            Sin resultados para "{{ mentionQuery }}"
          </div>
          <v-list v-else density="compact" class="py-1">
            <v-list-item
              v-for="(u, i) in results"
              :key="u.id"
              :active="i === highlighted"
              color="primary"
              @mousedown.prevent="pick(u)"
              @mouseenter="highlighted = i"
            >
              <template #prepend>
                <v-avatar color="secondary" size="28" class="mr-1">
                  <span class="avatar-initials">{{ initials(u.name) }}</span>
                </v-avatar>
              </template>
              <v-list-item-title class="text-body-2 font-weight-medium">{{ u.name }}</v-list-item-title>
              <template v-if="u.can_authorize" #append>
                <v-chip size="x-small" color="primary" prepend-icon="shield-check">
                  {{ u.suggested ? 'Supervisor' : 'Autoriza' }}
                </v-chip>
              </template>
              <v-list-item-subtitle class="text-caption">{{ mentionSubtitle(u) }}</v-list-item-subtitle>
            </v-list-item>
          </v-list>
        </v-card>
      </div>

      <!-- Personas mencionadas en este mensaje -->
      <div v-if="activeMentions.length" class="mention-panel mt-3">
        <div class="d-flex flex-wrap align-center ga-2">
          <v-icon icon="at-sign" size="16" class="text-secondary-label" />
          <span class="text-body-2 text-secondary-label">{{ internal ? 'Avisas a:' : 'Mencionas a:' }}</span>
          <v-chip
            v-for="m in activeMentions"
            :key="m.id"
            size="small"
            closable
            :prepend-icon="m.can_authorize ? 'shield-check' : undefined"
            @click:close="removeMention(m)"
          >
            {{ m.name }}
          </v-chip>
        </div>
        <v-checkbox
          v-if="approvers.length"
          v-model="requestAuth"
          color="primary"
          density="compact"
          hide-details
          class="mt-1"
        >
          <template #label>
            <span class="text-body-2">
              Pedir autorización a {{ approvers.map((m) => m.name).join(', ') }}
              <span class="text-secondary-label">(Soporte no avanzará el ticket hasta que autorice)</span>
            </span>
          </template>
        </v-checkbox>
        <p v-if="requestAuth && mentionOnly.length" class="text-caption text-secondary-label mb-0 mt-1">
          {{ mentionOnly.map((m) => m.name).join(', ') }} solo {{ mentionOnly.length === 1 ? 'será mencionado' : 'serán mencionados' }}:
          no {{ mentionOnly.length === 1 ? 'tiene' : 'tienen' }} permiso para autorizar.
        </p>
        <p v-if="asking && myPendingApproval" class="text-caption text-secondary-label mb-0 mt-1">
          Tu autorización pendiente pasará a {{ approvers.length === 1 ? 'esta persona' : 'estas personas' }}.
        </p>
      </div>

      <div class="d-flex flex-wrap align-center ga-3 mt-3">
        <v-switch
          v-if="auth.isStaff"
          v-model="internal"
          color="warning"
          hide-details
          inset
          density="compact"
          class="flex-grow-0"
        >
          <template #label>
            <span class="text-body-2">Nota interna <span class="text-secondary-label">(el usuario no la ve)</span></span>
          </template>
        </v-switch>
        <v-spacer />
        <span class="text-caption text-secondary-label d-none d-sm-inline">Ctrl+Enter para enviar</span>
        <v-btn
          type="submit"
          :color="internal ? 'warning' : 'primary'"
          :prepend-icon="asking ? 'shield-check' : 'send'"
          :loading="sending"
          :disabled="!body.trim()"
        >
          {{ internal ? 'Guardar nota' : asking ? 'Enviar y pedir autorización' : 'Enviar' }}
        </v-btn>
      </div>
    </form>
  </v-card>
</template>

<style scoped>
/* El buscador de @ puede ser más largo que la tarjeta: que no se corte */
.conversation {
  overflow: visible;
  z-index: 1;
}
.thread {
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.message {
  display: flex;
  gap: 12px;
}
.message-body {
  flex: 1;
  min-width: 0;
}
.message-text {
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.55;
}
.mention {
  color: rgb(var(--v-theme-primary));
  font-weight: 600;
}
.message--internal .message-body {
  background: rgba(178, 106, 0, 0.07);
  border: 1px solid rgba(178, 106, 0, 0.18);
  border-radius: 12px;
  padding: 10px 12px;
}
.avatar-initials {
  font-size: 12px;
  font-weight: 600;
}
.composer--internal :deep(.v-field) {
  background: rgba(178, 106, 0, 0.07) !important;
}
.composer-wrap {
  position: relative;
}
.mention-menu {
  position: absolute;
  left: 0;
  top: calc(100% + 4px);
  width: min(380px, 100%);
  max-height: 300px;
  overflow-y: auto;
  z-index: 10;
}
.mention-panel {
  border: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
  border-radius: 12px;
  padding: 10px 12px;
}
</style>
