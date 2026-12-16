<script setup>
import { computed, ref, watch } from 'vue'
import { errorMessage } from '../api/http'
import { importApi } from '../api/tickets'
import { LOCATION_TYPE_LABELS, ROLE_LABELS, label } from '../utils/labels'
import FileDropzone from './FileDropzone.vue'

// Carga masiva desde Excel: descargar plantilla, subirla llena, revisar y crear.
// El backend valida todo; si una fila tiene errores no se crea nada.

const props = defineProps({
  kind: { type: String, required: true }, // 'users' | 'departments' | 'locations'
})

const KINDS = {
  users: {
    title: 'Carga masiva de usuarios',
    names: ['usuario', 'usuarios'],
    file: 'plantilla_usuarios.xlsx',
    help: 'Un usuario por fila, máximo 200. Ubicación, departamento y rol se eligen de una lista.',
  },
  departments: {
    title: 'Carga masiva de departamentos',
    names: ['departamento', 'departamentos'],
    file: 'plantilla_departamentos.xlsx',
    help: 'Un departamento por fila, máximo 500. La plantilla incluye los que ya existen para no repetirlos.',
  },
  locations: {
    title: 'Carga masiva de ubicaciones',
    names: ['ubicación', 'ubicaciones'],
    file: 'plantilla_ubicaciones.xlsx',
    help: 'Una ubicación por fila, máximo 500. El tipo se elige de una lista: sucursal, CEDIS, corporativo o franquicia.',
  },
}
const config = computed(() => KINDS[props.kind])
const isUsers = computed(() => props.kind === 'users')

const open = defineModel({ type: Boolean, default: false })
const emit = defineEmits(['created'])

const EXTENSIONS = ['.xlsx']
const MAX_SIZE = 2 * 1024 * 1024

const file = ref(null)
const result = ref(null) // respuesta de la revisión
const error = ref('')
const downloading = ref(false)
const checking = ref(false)
const creating = ref(false)
const busy = computed(() => checking.value || creating.value)

const canCreate = computed(() => !!result.value && result.value.error_count === 0)
// Con errores solo se muestran las filas por corregir
const rows = computed(() => {
  const items = result.value?.items ?? []
  return canCreate.value ? items : items.filter((i) => i.errors.length)
})
const plural = (n) => `${n} ${config.value.names[n === 1 ? 0 : 1]}`

function reset() {
  file.value = null
  result.value = null
  error.value = ''
}

watch(open, (isOpen) => isOpen && reset())

async function downloadTemplate() {
  downloading.value = true
  error.value = ''
  try {
    const url = URL.createObjectURL(await importApi.template(props.kind))
    const a = document.createElement('a')
    a.href = url
    a.download = config.value.file
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch {
    error.value = 'No se pudo descargar la plantilla. Intenta de nuevo.'
  } finally {
    downloading.value = false
  }
}

async function check([picked]) {
  reset()
  file.value = picked
  checking.value = true
  try {
    result.value = await importApi.upload(props.kind, picked, true)
  } catch (e) {
    error.value = errorMessage(e, 'No se pudo revisar el archivo')
    file.value = null
  } finally {
    checking.value = false
  }
}

async function create() {
  creating.value = true
  error.value = ''
  try {
    const data = await importApi.upload(props.kind, file.value, false)
    if (data.error_count) {
      // Algo cambió desde la revisión (ej. alguien registró lo mismo)
      result.value = data
      return
    }
    emit('created', data.created)
    open.value = false
  } catch (e) {
    // Si el archivo cambió en el disco o hubo un corte, se vuelve a subir y revisar
    reset()
    error.value = errorMessage(e, 'No se pudo confirmar el alta. Sube el archivo otra vez para revisar.')
  } finally {
    creating.value = false
  }
}
</script>

<template>
  <v-dialog v-model="open" max-width="820" :persistent="busy" scrollable>
    <v-card class="pa-2">
      <v-card-title class="d-flex align-center pt-4 px-5">
        <span class="text-h6">{{ config.title }}</span>
        <v-spacer />
        <v-btn icon="x" variant="text" size="small" title="Cerrar" :disabled="busy" @click="open = false" />
      </v-card-title>

      <v-card-text class="px-5">
        <v-alert v-if="error" type="error" density="compact" class="mb-4">{{ error }}</v-alert>

        <template v-if="!result">
          <div class="text-subtitle-2 mb-1">1. Descarga la plantilla y llénala</div>
          <p class="text-body-2 text-secondary-label mb-3">
            {{ config.help }}
          </p>
          <v-btn
            variant="tonal"
            color="primary"
            prepend-icon="download"
            class="mb-6"
            :loading="downloading"
            @click="downloadTemplate"
          >
            Descargar plantilla
          </v-btn>

          <div class="text-subtitle-2 mb-1">2. Sube el archivo</div>
          <p class="text-body-2 text-secondary-label mb-3">
            Primero se revisa. No se crea nada hasta que lo confirmes.
          </p>
          <FileDropzone
            compact
            :paste="false"
            :multiple="false"
            :extensions="EXTENSIONS"
            :max-size="MAX_SIZE"
            :disabled="checking"
            @files="check"
          />
          <div v-if="checking" class="d-flex align-center ga-2 mt-3 text-body-2 text-secondary-label">
            <v-progress-circular indeterminate size="16" width="2" /> Revisando {{ file?.name }}…
          </div>
        </template>

        <template v-else>
          <v-alert v-if="canCreate" type="success" variant="tonal" density="compact" class="mb-4">
            El archivo está correcto: {{ plural(result.total) }} por crear.
          </v-alert>
          <v-alert v-else type="warning" variant="tonal" density="compact" class="mb-4">
            Filas con errores: {{ result.error_count }} de {{ result.total }}. Corrígelas en Excel y vuelve a subir
            el archivo. No se ha creado nada.
          </v-alert>

          <v-table density="compact">
            <thead>
              <tr>
                <th>Fila</th>
                <th>{{ isUsers ? 'Usuario' : 'Nombre' }}</th>
                <th v-if="canCreate && kind === 'locations'">Tipo</th>
                <template v-if="canCreate && isUsers">
                  <th>Ubicación</th>
                  <th>Departamento</th>
                  <th>Rol</th>
                </template>
                <th v-if="!canCreate">Qué corregir</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in rows" :key="item.row">
                <td>{{ item.row }}</td>
                <td class="py-2">
                  <div class="font-weight-medium">{{ item.name || 'Sin nombre' }}</div>
                  <div v-if="isUsers" class="text-caption text-secondary-label">{{ item.email || 'Sin correo' }}</div>
                </td>
                <td v-if="canCreate && kind === 'locations'">{{ label(LOCATION_TYPE_LABELS, item.type) }}</td>
                <template v-if="canCreate && isUsers">
                  <td>{{ item.location_name || '—' }}</td>
                  <td>{{ item.department_name }}</td>
                  <td>
                    {{ label(ROLE_LABELS, item.role) }}
                    <v-icon
                      v-if="item.can_authorize"
                      v-tooltip="'Puede autorizar tickets'"
                      icon="shield-check"
                      size="16"
                      color="primary"
                    />
                  </td>
                </template>
                <td v-if="!canCreate" class="py-2 text-error">
                  <div v-for="msg in item.errors" :key="msg">{{ msg }}</div>
                </td>
              </tr>
            </tbody>
          </v-table>
        </template>
      </v-card-text>

      <v-card-actions class="px-5 pb-4">
        <v-btn v-if="result" variant="text" prepend-icon="upload" :disabled="busy" @click="reset">
          Subir otro archivo
        </v-btn>
        <v-spacer />
        <v-btn variant="text" :disabled="busy" @click="open = false">Cancelar</v-btn>
        <v-btn v-if="canCreate" color="primary" :loading="creating" @click="create">
          Crear {{ plural(result.total) }}
        </v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
