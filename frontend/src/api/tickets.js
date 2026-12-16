import http from './http'

// Llamadas a la API de tickets y catálogos que usan las vistas

export const ticketsApi = {
  list: (params) => http.get('/tickets/', { params }).then((r) => r.data),
  get: (id) => http.get(`/tickets/${id}`).then((r) => r.data),
  create: (payload) => http.post('/tickets/', payload).then((r) => r.data),
  update: (id, payload) => http.put(`/tickets/${id}`, payload).then((r) => r.data),
  assign: (id, userId) =>
    http.patch(`/tickets/${id}/assign`, { assigned_to_user_id: userId }).then((r) => r.data),
  changeStatus: (id, status) => http.patch(`/tickets/${id}/status`, { status }).then((r) => r.data),
  close: (id) => http.patch(`/tickets/${id}/close`).then((r) => r.data),
  cancel: (id, reason) => http.patch(`/tickets/${id}/cancel`, { reason }).then((r) => r.data),

  // Confirmación de la solución y encuesta (solo quien levantó el ticket)
  pendingFeedback: () => http.get('/tickets/pending-feedback').then((r) => r.data),
  survey: (id, rating, comment) =>
    http.post(`/tickets/${id}/survey`, { rating, comment }).then((r) => r.data),
  reopen: (id, reason) => http.post(`/tickets/${id}/reopen`, { reason }).then((r) => r.data),

  // Calificación de Soporte al usuario que levantó el ticket (el usuario no la ve)
  userRating: (id) => http.get(`/tickets/${id}/user-rating`).then((r) => r.data),
  rateUser: (id, payload) => http.post(`/tickets/${id}/user-rating`, payload).then((r) => r.data),

  // El backend responde 404 cuando aún no hay historial; se trata como lista vacía
  history: (id) =>
    http
      .get(`/tickets/${id}/history`)
      .then((r) => r.data)
      .catch((e) => {
        if (e.response?.status === 404) return []
        throw e
      }),

  comments: (id) => http.get(`/tickets/${id}/comments`).then((r) => r.data),
  // mentions: ids de las personas mencionadas con @; requestAuthorization: pedirles autorizar
  addComment: (id, body, isInternal, mentions = [], requestAuthorization = false) =>
    http
      .post(`/tickets/${id}/comments`, {
        body,
        is_internal: isInternal,
        mention_user_ids: mentions,
        request_authorization: requestAuthorization,
      })
      .then((r) => r.data),

  // Autorizaciones pedidas con @
  authorizations: (pendingOnly = false) =>
    http.get('/tickets/authorizations', { params: { pending_only: pendingOnly } }).then((r) => r.data),
  decideAuthorization: (id, approve, comment) =>
    http.post(`/tickets/${id}/authorization`, { approve, comment }).then((r) => r.data),
  withdrawAuthorization: (id, userId) =>
    http.post(`/tickets/${id}/authorization/${userId}/withdraw`).then((r) => r.data),

  attachments: (id) => http.get(`/tickets/${id}/attachments`).then((r) => r.data),
  uploadAttachment: (id, file) => {
    const data = new FormData()
    data.append('file', file)
    // timeout más largo: los archivos pueden pesar hasta 10 MB
    return http.post(`/tickets/${id}/attachment`, data, { timeout: 120000 }).then((r) => r.data)
  },
  // La descarga requiere el token, así que se pide como blob en vez de un <a href>
  downloadAttachment: (id, attachmentId) =>
    http
      .get(`/tickets/${id}/attachments/${attachmentId}`, { responseType: 'blob', timeout: 120000 })
      .then((r) => r.data),
}

export const catalogApi = {
  incidencias: () => http.get('/incidencias/active').then((r) => r.data),
  subincidencias: (incidenciaId) =>
    http.get(`/incidencias/${incidenciaId}/subincidencias`).then((r) => r.data),
}

export const locationsApi = {
  list: () => http.get('/locations/').then((r) => r.data),
  create: (payload) => http.post('/locations/', payload).then((r) => r.data),
  update: (id, payload) => http.put(`/locations/${id}`, payload).then((r) => r.data),
}

export const usersApi = {
  staff: () => http.get('/users/staff').then((r) => r.data),
  requesters: () => http.get('/users/requesters').then((r) => r.data),
  // Buscador del @ (nombre o correo, mínimo 2 letras). Con ticketId sugiere primero
  // a los supervisores del ticket que pueden autorizar (aunque aún no se escriba nada)
  search: (q, ticketId) =>
    http.get('/users/search', { params: { q, ticket_id: ticketId || undefined } }).then((r) => r.data),
  mySupervision: () => http.get('/users/me/supervision').then((r) => r.data),
  supervisions: (userId) => http.get(`/users/${userId}/supervisions`).then((r) => r.data),
  setSupervisions: (userId, items) => http.put(`/users/${userId}/supervisions`, { items }).then((r) => r.data),
}

export const accountApi = {
  changePassword: (currentPassword, newPassword) =>
    http
      .put('/auth/password', { current_password: currentPassword, new_password: newPassword })
      .then((r) => r.data),
  forgotPassword: (email) => http.post('/auth/forgot-password', { email }).then((r) => r.data),
  resetPassword: (token, newPassword) =>
    http.post('/auth/reset-password', { token, new_password: newPassword }).then((r) => r.data),
}

export const notificationsApi = {
  list: () => http.get('/notifications/').then((r) => r.data),
  markRead: (id) => http.patch(`/notifications/${id}/read`).then((r) => r.data),
  markAllRead: () => http.patch('/notifications/read-all').then((r) => r.data),
}

export const departmentsApi = {
  list: () => http.get('/departments/').then((r) => r.data),
  create: (payload) => http.post('/departments/', payload).then((r) => r.data),
  update: (id, payload) => http.put(`/departments/${id}`, payload).then((r) => r.data),
}

// Carga masiva desde Excel. kind: 'users' | 'departments' | 'locations'
export const importApi = {
  template: (kind) => http.get(`/${kind}/import/template`, { responseType: 'blob' }).then((r) => r.data),
  // dryRun solo revisa el archivo; sin él, crea los registros si no hay errores
  upload: (kind, file, dryRun) => {
    const data = new FormData()
    data.append('file', file)
    return http
      .post(`/${kind}/import`, data, { params: { dry_run: dryRun }, timeout: 120000 })
      .then((r) => r.data)
  },
}
