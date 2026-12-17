// Utilidades compartidas por las pantallas de citas y muestras.

export const hoyISO = () => new Date().toLocaleDateString('en-CA')

export const sumarDias = (iso, dias) => {
  const d = new Date(`${iso}T00:00:00`)
  d.setDate(d.getDate() + dias)
  return d.toLocaleDateString('en-CA')
}

export const fechaCorta = (iso) =>
  iso ? new Date(`${iso}T00:00:00`).toLocaleDateString('es-MX', { weekday: 'short', day: 'numeric', month: 'short' }) : ''

export const fechaLarga = (iso) =>
  iso ? new Date(`${iso}T00:00:00`).toLocaleDateString('es-MX', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }) : ''

export const horaCorta = (h) => (h ? h.slice(0, 5) : '')

export const fechaHora = (iso) =>
  iso ? new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`).toLocaleString('es-MX', {
    day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
  }) : ''

export const ESTADO_CITA = {
  agendada: { texto: 'Agendada', clase: 'bg-blue-50 text-blue-700 ring-blue-200' },
  llego: { texto: 'Llegó · falta toma', clase: 'bg-amber-50 text-amber-700 ring-amber-200' },
  tomada: { texto: 'Muestras tomadas', clase: 'bg-emerald-50 text-emerald-700 ring-emerald-200' },
  cancelada: { texto: 'Cancelada', clase: 'bg-slate-100 text-slate-500 ring-slate-200' },
  no_asistio: { texto: 'No asistió', clase: 'bg-red-50 text-red-700 ring-red-200' },
}

export const ESTADO_MUESTRA = {
  pendiente: { texto: 'Sin toma', clase: 'bg-slate-100 text-slate-600 ring-slate-200' },
  tomada: { texto: 'Tomada', clase: 'bg-blue-50 text-blue-700 ring-blue-200' },
  recibida: { texto: 'Recibida', clase: 'bg-indigo-50 text-indigo-700 ring-indigo-200' },
  con_resultado: { texto: 'Con resultado', clase: 'bg-emerald-50 text-emerald-700 ring-emerald-200' },
  rechazada: { texto: 'Rechazada', clase: 'bg-orange-50 text-orange-700 ring-orange-200' },
  perdida: { texto: 'Perdida', clase: 'bg-red-50 text-red-700 ring-red-200' },
}

export function Etiqueta({ estado, mapa, children }) {
  const e = mapa[estado] || { texto: estado, clase: 'bg-slate-100 text-slate-600 ring-slate-200' }
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-semibold ring-1 whitespace-nowrap ${e.clase}`}>
      {children || e.texto}
    </span>
  )
}

/** Abre el diálogo de impresión del PDF (etiquetas); si el navegador no lo permite, lo abre en otra pestaña. */
export function imprimirPdf(blob) {
  const url = URL.createObjectURL(new Blob([blob], { type: 'application/pdf' }))
  const iframe = document.createElement('iframe')
  iframe.style.position = 'fixed'
  iframe.style.right = '0'
  iframe.style.bottom = '0'
  iframe.style.width = '0'
  iframe.style.height = '0'
  iframe.style.border = '0'
  iframe.src = url
  iframe.onload = () => {
    try {
      iframe.contentWindow.focus()
      iframe.contentWindow.print()
    } catch {
      window.open(url, '_blank')
    }
    setTimeout(() => {
      iframe.remove()
      URL.revokeObjectURL(url)
    }, 60000)
  }
  document.body.appendChild(iframe)
}

export const mensajeError = (err, porDefecto) => {
  const d = err?.response?.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d) && d[0]?.msg) return d.map((x) => x.msg).join('; ')
  return porDefecto
}
