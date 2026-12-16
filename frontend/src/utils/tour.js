import { driver } from 'driver.js'
import 'driver.js/dist/driver.css'

// Visita guiada (sin IA): resalta las opciones reales de la pantalla y explica cada paso,
// con el contenido del Manual de usuario. Cada vista tiene su propia visita: se muestra
// la de la pantalla donde está el usuario. Los elementos se marcan con data-tour="..."
// o se ubican por el título de su tarjeta.
// Aparece al iniciar sesión mientras el usuario no la desactive en el botón de ayuda.
// El formulario de usuarios tiene además su propia visita ('user-form'): sale sola la primera
// vez que se abre "Nuevo usuario" y después con el botón "Guía" de esa ventana.

const PREF_KEY = 'mesa_tour_enabled'
const PENDING_KEY = 'mesa_login_pending'
const USER_FORM_KEY = 'mesa_tour_user_form'

function prefKey(userId) {
  return `${PREF_KEY}_${userId ?? 'anon'}`
}

export function isTourEnabled(userId) {
  try {
    return localStorage.getItem(prefKey(userId)) !== '0'
  } catch {
    return true
  }
}

export function setTourEnabled(userId, enabled) {
  try {
    localStorage.setItem(prefKey(userId), enabled ? '1' : '0')
  } catch {
    // sin almacenamiento: solo dura esta sesión
  }
}

// La visita del formulario de usuarios sale sola una vez (por usuario y navegador)
export function takeUserFormTour(userId) {
  if (!isTourEnabled(userId)) return false
  const key = `${USER_FORM_KEY}_${userId ?? 'anon'}`
  try {
    if (localStorage.getItem(key)) return false
    localStorage.setItem(key, '1')
    return true
  } catch {
    return false
  }
}

// El login deja una marca; el layout la toma una sola vez (visita y sonido de bienvenida)
// y la quita, así no se repiten al recargar la página.
export function markLoginPending() {
  try {
    sessionStorage.setItem(PENDING_KEY, '1')
  } catch {
    // ignorar
  }
}

export function takeLoginPending() {
  try {
    const pending = sessionStorage.getItem(PENDING_KEY) === '1'
    sessionStorage.removeItem(PENDING_KEY)
    return pending
  } catch {
    return false
  }
}

// --- Cómo encontrar los elementos ---
const $ = (name) => () => document.querySelector(`[data-tour="${name}"]`)

// Tarjeta cuyo título empieza con el texto dado (p. ej. "Tickets por estado")
const card = (title) => () => {
  const titles = document.querySelectorAll('.section-title, .font-weight-medium')
  for (const el of titles) {
    if (el.textContent.trim().startsWith(title)) return el.closest('.v-card')
  }
  return null
}

function isVisible(el) {
  if (!el) return false
  const r = el.getBoundingClientRect()
  return r.width > 0 && r.height > 0
}

const step = (element, title, description, side, align) => ({
  element,
  popover: { title, description, side, align },
})

// --- Pasos comunes ---
const HELP = step($('help'), '¿Dudas?', 'En cada pantalla puedes abrir aquí su visita guiada, o desactivar que salga al iniciar sesión.', 'left', 'end')

// --- Visitas por vista ---
const TOURS = {
  home: ({ isStaff, canAuthorize }) => [
    {
      popover: {
        title: '¡Bienvenido a la Mesa de Ayuda!',
        description: 'Te muestro lo principal. En cada pantalla puedes abrir su propia visita desde el botón de ayuda. Sal cuando quieras con la X o la tecla Esc.',
      },
    },
    step($('menu'), 'Menú', `Desde aquí te mueves por el sistema: Inicio, Tickets, ${canAuthorize ? 'Autorizaciones' : 'Menciones'}${isStaff ? ', Dashboard' : ''} y más.`, 'right'),
    step($('home-shortcuts'), 'Accesos rápidos', 'Entra directo a tus tickets o a las secciones que más usas.', 'bottom'),
    step($('bell'), 'Avisos', 'La campanita te avisa cuando te asignan técnico, te responden o se resuelve un ticket. Al abrir un aviso vas directo al ticket.', 'bottom', 'end'),
    step($('account'), 'Tu cuenta', 'Aquí cambias tu contraseña y cierras sesión.', 'bottom', 'end'),
    HELP,
  ],

  tickets: ({ isStaff }) => [
    step($('ticket-scope'), 'Mis tickets y De mi equipo', 'En <b>Mis tickets</b> están los que tú levantaste. En <b>De mi equipo</b>, los de las sucursales, personas o departamentos que supervisas: puedes leerlos y escribir en ellos, pero su estado lo cambia Soporte.', 'bottom'),
    step($('new-ticket'), 'Levanta un ticket', 'Da clic en <b>Nuevo ticket</b>, elige la categoría y subcategoría, describe qué pasa y, si quieres, adjunta fotos o archivos (puedes pegar una captura con Ctrl+V).', 'bottom', 'end'),
    step($('status-tabs'), 'Filtra por estado', 'Activos, Todos, o un estado en particular. El número indica cuántos tickets hay en cada uno.', 'bottom'),
    step($('ticket-search'), 'Busca', 'Por número (por ejemplo #3586), sucursal, descripción, categoría o persona.', 'bottom'),
    step($('priority-filter'), 'Prioridad', 'Muestra solo los tickets de una prioridad.', 'bottom'),
    isStaff && step(() => document.querySelector('[data-tour="priority-filter"]')?.parentElement?.querySelector('.v-switch'), 'Asignados a mí', 'Actívalo para ver solo los tickets que tienes asignados.', 'bottom'),
    isStaff && step($('staff-filters'), 'Solicitante, sucursal y fechas', 'Combínalos: por ejemplo, los tickets de una sucursal en un año, o los de una persona en un rango de fechas. Revisa la pestaña <b>Todos</b> para incluir los cerrados.', 'bottom'),
    step($('tickets-table'), 'Lista de tickets', 'Da clic en un ticket para ver la conversación, los archivos y su estado. Las columnas se pueden ordenar.', 'top'),
    HELP,
  ],

  'ticket-detail': ({ isStaff }) => [
    step($('ticket-decision'), 'Te piden autorizar', 'Lee la descripción y la conversación, y elige <b>Autorizar</b> o <b>No autorizar</b> (aquí el motivo es obligatorio). Mientras no respondas, Soporte no puede avanzar el ticket. Si le toca decidir a otra persona, menciónala con @ y marca <b>Pedir autorización</b>.', 'bottom'),
    step($('ticket-feedback'), 'Confirma y califica', 'Soporte marcó tu ticket como resuelto: confirma si quedó solucionado y califica la atención, o reábrelo si el problema sigue.', 'bottom'),
    step(() => document.querySelector('[data-tour="ticket-conversation"] .v-card'), 'Conversación', isStaff
      ? 'Responde al usuario o escribe una <b>nota interna</b> (solo la ve Soporte). Ctrl+Enter envía.'
      : 'Aquí platicas con Soporte. Escribe abajo y da clic en Enviar (o Ctrl+Enter).', 'right'),
    step($('ticket-composer'), 'Menciona con @', `Escribe <b>@</b> y las primeras letras de un nombre para sumar a esa persona al ticket. Si tiene el escudo <b>Autoriza</b> o <b>Supervisor</b>, puedes marcar <b>Pedir autorización</b>: el ticket no avanza hasta que responda.${isStaff ? ' En una nota interna solo puedes mencionar a Soporte, para avisarle.' : ''}`, 'top'),
    step($('ticket-details'), 'Datos del ticket', 'Quién lo levantó, quién lo atiende, la ubicación y las fechas.', 'left'),
    step($('ticket-participants'), 'Personas mencionadas', 'Quiénes participan en el ticket y cómo va cada autorización: pendiente, autorizada, no autorizada o turnada a alguien más.', 'left'),
    step($('ticket-cancel'), 'Cancelar', 'Si ya no necesitas la ayuda (se resolvió solo, fue por error o está duplicado), cancélalo con un motivo. No se borra: queda como Cancelado.', 'left'),
    isStaff && step(card('Gestión'), 'Gestión', 'Asigna el ticket, cambia prioridad y estado, márcalo como resuelto o ciérralo.', 'left'),
    step($('ticket-user-rating'), 'Calificación al usuario', isStaff
      ? 'Al terminar el ticket, califica si el usuario respondió y dio información correcta. El usuario también la ve.'
      : 'Cómo te calificó Soporte: si respondiste a tiempo y diste información correcta.', 'left'),
    step($('ticket-attachments'), 'Adjuntos', 'Fotos, PDF, Word, Excel o ZIP de hasta 10 MB. Puedes arrastrarlos o pegar una captura con Ctrl+V.', 'left'),
    isStaff && step(card('Historial'), 'Historial', 'Todo lo que le ha pasado al ticket: asignaciones, cambios de estado y calificaciones.', 'left'),
    HELP,
  ],

  // Quien puede autorizar ve "Autorizaciones"; los demás solo ven "Menciones"
  authorizations: ({ isStaff, canAuthorize }) => [
    {
      popover: canAuthorize
        ? {
            title: 'Autorizaciones',
            description: 'Aquí llegan los tickets de otras personas que esperan <b>tu decisión</b> o donde te mencionaron con <b>@</b>. Mientras no respondas una autorización, Soporte no puede avanzar ese ticket.',
          }
        : {
            title: 'Menciones',
            description: 'Aquí se juntan los tickets de otras personas donde te mencionaron con <b>@</b>, para pedirte información o mantenerte al tanto. Tus propios tickets están en <b>Tickets</b>.',
          },
    },
    step($('auth-tab-pending'), 'Por autorizar', 'Solo los tickets que esperan tu respuesta. Si está vacía, no le debes una decisión a nadie.', 'bottom', 'start'),
    step($('auth-tab-all'), 'Donde me mencionan', 'Todos los tickets en los que participas: los que ya autorizaste, los que no, los que turnaste y los que solo te mencionan.', 'bottom', 'start'),
    step($('auth-ticket'), 'Cada ticket', canAuthorize
      ? 'Muestra qué se pide, quién lo levantó, de qué ubicación y, a la derecha, cómo va tu autorización y el estado del ticket. Da clic para abrirlo.'
      : 'Muestra qué se pide, quién lo levantó, de qué ubicación y en qué estado va. Da clic para abrirlo.', 'bottom'),
    step($('auth-empty'), 'Aún no hay tickets', canAuthorize
      ? 'Cuando alguien te mencione o te pida autorizar, el ticket aparecerá aquí. También te avisan la campanita y un correo.'
      : 'Cuando alguien te mencione, el ticket aparecerá aquí. También te avisan la campanita y un correo.', 'top'),
    canAuthorize && {
      popover: {
        title: 'Cómo autorizar',
        description: 'Abre el ticket, revisa la descripción y la conversación, y elige:<br>• <b>Autorizar</b>: Soporte puede continuar. El comentario es opcional.<br>• <b>No autorizar</b>: escribe el motivo. El ticket no se cancela: se puede aclarar y volver a pedir.',
      },
    },
    canAuthorize && {
      popover: {
        title: '¿Le toca a otra persona?',
        description: 'Túrnalo: en la conversación del ticket escribe <b>@</b> y su nombre, marca <b>Pedir autorización</b> y envía. Tu pendiente pasa a esa persona.',
      },
    },
    {
      popover: {
        title: 'Qué puedes hacer en estos tickets',
        description: isStaff
          ? 'Lo mismo que en cualquier ticket: leer, responder, asignar y gestionar. Si te mencionan en una nota interna, te avisa la campanita, pero el ticket no se agrega a esta lista.'
          : 'Puedes leer la conversación, ver los adjuntos, responder y mencionar a alguien más con @. Si el ticket no es tuyo, no puedes cancelarlo ni subir archivos.',
      },
    },
    step($('bell'), 'Te avisamos', canAuthorize
      ? 'Cada mención o solicitud de autorización te llega a la campanita y por correo, con el acceso directo al ticket.'
      : 'Cada mención te llega a la campanita y por correo, con el acceso directo al ticket.', 'bottom', 'end'),
    HELP,
  ],

  dashboard: () => [
    step($('dash-kpis'), 'Indicadores', 'Lo más importante de un vistazo: tickets activos, sin atender, tiempo de resolución y prioridad urgente.', 'bottom'),
    step(card('Tickets por estado'), 'Tickets por estado', 'Cuántos tickets pasaron a cada estado por día. Toca un estado arriba de la gráfica para ocultarlo o mostrarlo y comparar. Pasa el cursor para ver el detalle del día.', 'top'),
    step(card('Tickets creados y resueltos'), 'Creados y resueltos', 'Compara lo que llega contra lo que se resuelve. Cambia el periodo con los botones de la derecha.', 'top'),
    step(card('Tickets por categoría'), 'Por categoría', 'Qué tipo de problema llega más.', 'top'),
    step(card('Satisfacción del servicio'), 'Satisfacción', 'Las calificaciones que dan los usuarios al cerrar sus tickets.', 'top'),
    step(card('Calificación a usuarios'), 'Calificación a usuarios', 'Cómo califica Soporte a los usuarios y por qué motivos.', 'top'),
    step(card('Rendimiento por técnico'), 'Por técnico', 'Tickets de cada técnico por estado.', 'top'),
    HELP,
  ],

  catalogs: () => [
    step(card('Categorías'), 'Categorías', 'Los tipos de problema que el usuario elige al levantar un ticket. Elige una para ver sus subcategorías.', 'right'),
    step(card('Grupos de aviso'), 'Grupos de aviso', 'Quién recibe correo cuando llega un ticket de cierta categoría.', 'top'),
    step(card('Ubicaciones'), 'Ubicaciones', 'Sucursales, CEDIS, corporativos y franquicias. Con <b>Carga masiva</b> agregas varias desde un Excel.', 'top'),
    step(card('Departamentos'), 'Departamentos', 'Cada usuario pertenece a uno. Los desactivados ya no se ofrecen al dar de alta. También tiene <b>Carga masiva</b>.', 'top'),
    HELP,
  ],

  users: () => [
    step($('new-user'), 'Nuevo usuario', 'Da de alta una cuenta: nombre, correo, ubicación, departamento (obligatorio) y rol. Ahí mismo decides si <b>puede autorizar tickets</b> y qué <b>supervisa</b>; la ventana tiene su propia guía.', 'bottom', 'end'),
    step($('bulk-users'), 'Carga masiva', 'Da de alta a varios usuarios a la vez: descarga la plantilla de Excel, llénala y súbela. El sistema la revisa antes de crear las cuentas.', 'bottom', 'end'),
    step($('users-filters'), 'Filtros', 'Busca por nombre o correo y filtra por rol, ubicación o departamento.', 'bottom'),
    step($('users-table'), 'Usuarios', 'Con el lápiz editas a un usuario: sus datos, rol, departamento, contraseña, autorizaciones, supervisión o si está activo. El escudo junto al rol indica que puede autorizar tickets.', 'top'),
    HELP,
  ],

  // Ventana "Nuevo usuario" / "Editar usuario"
  'user-form': ({ editing }) => [
    {
      popover: {
        title: editing ? 'Editar un usuario' : 'Dar de alta a un usuario',
        description: 'Además de sus datos, aquí se configuran dos cosas distintas:<br>• <b>Autorizar</b>: puede aprobar o rechazar un ticket cuando se lo piden.<br>• <b>Supervisar</b>: ve los tickets de su equipo sin que lo mencionen.<br>Una persona puede tener una, las dos o ninguna.',
      },
    },
    step($('uf-data'), 'Nombre y correo', 'Con el correo inicia sesión y ahí recibe los avisos. El nombre es el que aparece al mencionarlo con @, así que escríbelo completo.', 'bottom'),
    step($('uf-place'), 'Ubicación y departamento', 'Sus tickets se registran solos con esta ubicación. También definen quién lo supervisa: si alguien supervisa esa sucursal o departamento, verá sus tickets.', 'top'),
    step($('uf-role'), 'Rol', '<b>Usuario</b> levanta tickets. <b>Soporte</b> los atiende. <b>Administrador</b> además maneja usuarios y catálogos. El rol no da permiso de autorizar: eso se activa aparte. Un jefe o director normalmente es <b>Usuario</b>.', 'top'),
    step($('uf-authorize'), 'Puede autorizar tickets', 'Actívalo para supervisores, jefes o directores. Solo a ellos se les puede <b>Pedir autorización</b> con @. Si está apagado, se les puede mencionar, pero no decidir. Ningún rol lo trae activado, ni Administrador.', 'top'),
    {
      popover: {
        title: 'Qué pasa al pedir una autorización',
        description: '1. Alguien escribe @ y su nombre en el ticket, y marca <b>Pedir autorización</b>.<br>2. Le llega un aviso y el ticket aparece en su menú <b>Autorizaciones</b>.<br>3. Mientras esté pendiente o no autorizado, Soporte puede asignar el ticket, pero no avanzarlo.<br>4. Autoriza, no autoriza con un motivo, o lo turna a otra persona.',
      },
    },
    step($('uf-supervision'), 'Supervisión', 'Elige qué tickets verá en la pestaña <b>De mi equipo</b>, incluidos los anteriores. Puede leerlos y escribir, pero no cambiar su estado. Déjalo vacío si no supervisa a nadie.', 'top'),
    step($('uf-scope'), 'Ubicaciones, personas o departamentos', 'Puedes combinarlos: verá los tickets que cumplan con <b>cualquiera</b>. Ejemplo: un gerente regional lleva sus sucursales en Ubicaciones; un jefe de ventas, a sus vendedores en Personas.', 'top'),
    step($('uf-level'), 'Avisos por correo', '<b>Solo ver</b>: sin avisos. <b>Resumen</b>: tickets nuevos y cerrados o cancelados. <b>Todo</b>: cada movimiento. Se habilita cuando eliges algo que supervisar.', 'top'),
    {
      popover: {
        title: 'Lo más común',
        description: '• <b>Personal de sucursal</b>: autorizar apagado y supervisión vacía.<br>• <b>Supervisor o jefe</b>: autorizar activado y sus sucursales o personas en Supervisión.<br>• <b>Director</b>: autorizar activado; supervisión solo si quiere ver todos esos tickets.<br>Si supervisa y autoriza, aparece como primera sugerencia al escribir @ en los tickets de su equipo.',
      },
    },
    step($('uf-save'), editing ? 'Guarda los cambios' : 'Crea el usuario', editing
      ? 'Si cambiaste autorizaciones o supervisión, pídele que cierre sesión y vuelva a entrar para ver las opciones nuevas.'
      : 'Compártele su correo y contraseña. Podrá cambiarla desde su nombre, arriba a la derecha. Esta guía queda en el botón <b>Guía</b>.', 'top', 'end'),
  ],
}

// Resuelve cada elemento ahora y omite los pasos que no están en pantalla
// (p. ej. Gestión en un ticket cerrado, o el menú cerrado en celular)
function buildSteps(routeName, ctx) {
  const tour = TOURS[routeName] ?? TOURS.home
  return tour(ctx)
    .filter(Boolean)
    .map((s) => (s.element ? { ...s, element: s.element() } : s))
    .filter((s) => !('element' in s) || isVisible(s.element))
}

export function hasTour(routeName) {
  return routeName in TOURS
}

let active = null

// Cierra la visita abierta (p. ej. al abrir una ventana encima de la pantalla)
export function stopTour() {
  active?.destroy()
}

// smoothScroll: en ventanas con su propio scroll conviene apagarlo, para que el recuadro quede en su lugar
export function startTour({
  routeName, isStaff = false, canAuthorize = false, editing = false, smoothScroll = true, onDone,
} = {}) {
  active?.destroy()
  const steps = buildSteps(routeName, { isStaff, canAuthorize, editing })
  if (!steps.length) {
    onDone?.()
    return
  }
  active = driver({
    steps,
    showProgress: steps.length > 1,
    progressText: '{{current}} de {{total}}',
    nextBtnText: 'Siguiente',
    prevBtnText: 'Atrás',
    doneBtnText: 'Listo',
    closeBtnLabel: 'Cerrar',
    allowClose: true,
    smoothScroll,
    stagePadding: 6,
    stageRadius: 10,
    overlayColor: '#0B2879',
    overlayOpacity: 0.45,
    popoverClass: 'empack-tour',
    onDestroyed: () => {
      active = null
      onDone?.()
    },
  })
  active.drive()
}
