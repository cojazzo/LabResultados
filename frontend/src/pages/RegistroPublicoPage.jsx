import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router'
import {
  AlertTriangle, ArrowRight, CalendarCheck, CalendarDays, Check, ChevronLeft, Clock, Droplet, FlaskConical, Info,
  Loader2, MapPin, Phone, Printer,
} from 'lucide-react'
import { enviarRegistro, getDisponibilidadRegistro, getOpcionesRegistro } from '../api/client.js'

// Autorregistro público (sin sesión), pensado para celular. Reemplaza al Google Form "2025 Formulario Tamizaje
// CHMH": mismas preguntas y opciones, pero la fecha de nacimiento, el sexo y la edad salen de la CURP, los números
// se validan y la persona elige su cita. Al final recibe un folio con código de barras para recepción.
// Interfaz tipo app: bienvenida, encabezado con progreso, botones táctiles y barra de acciones fija abajo.

const CURP_RE = /^[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]\d$/
const CURP_VALORES = '0123456789ABCDEFGHIJKLMNÑOPQRSTUVWXYZ'
const PASOS = ['Tus datos', 'Domicilio', 'Salud', 'Tu cita', 'Confirmar']
const PASOS_INFO = [
  { titulo: 'Tus datos', texto: 'Escríbelos como aparecen en tu acta de nacimiento.' },
  { titulo: '¿Dónde vives?', texto: 'Tu domicilio actual, aunque no coincida con tu INE.' },
  { titulo: 'Un poco de tu salud', texto: 'Nos ayuda a interpretar mejor tus resultados.' },
  { titulo: 'Elige tu cita', texto: 'Día y hora de tu toma de muestra en el laboratorio.' },
  { titulo: 'Revisa y confirma', texto: 'Verifica que todo esté correcto antes de registrarte.' },
]
const MUNICIPIOS_AGS = [
  'Aguascalientes', 'Asientos', 'Calvillo', 'Cosío', 'El Llano', 'Jesús María', 'Pabellón de Arteaga',
  'Rincón de Romos', 'San Francisco de los Romo', 'San José de Gracia', 'Tepezalá',
]
const FUENTE = { fontFamily: "'Plus Jakarta Sans', 'Inter', ui-sans-serif, system-ui, sans-serif" }

function leerCurp(valor) {
  const curp = (valor || '').toUpperCase().replace(/[^A-Z0-9]/g, '')
  if (!CURP_RE.test(curp)) return null
  const suma = [...curp.slice(0, 17)].reduce((s, c, i) => s + CURP_VALORES.indexOf(c) * (18 - i), 0)
  if (String((10 - (suma % 10)) % 10) !== curp[17]) return null
  const anio = Number(curp.slice(4, 6)) + (/\d/.test(curp[16]) ? 1900 : 2000)
  const mes = Number(curp.slice(6, 8))
  const dia = Number(curp.slice(8, 10))
  const nac = new Date(anio, mes - 1, dia)
  if (nac.getMonth() !== mes - 1 || nac > new Date()) return null
  const hoy = new Date()
  let edad = hoy.getFullYear() - anio
  if (hoy.getMonth() < mes - 1 || (hoy.getMonth() === mes - 1 && hoy.getDate() < dia)) edad -= 1
  return { curp, nacimiento: nac, sexo: curp[10] === 'H' ? 'Hombre' : 'Mujer', edad }
}

// Misma regla que el backend (services/autorregistro.discrepancias_curp): letras 1-4 y consonantes 14-16 de RENAPO
const PARTICULAS = new Set(['DA', 'DAS', 'DE', 'DEL', 'DER', 'DI', 'DIE', 'DD', 'EL', 'LA', 'LOS', 'LAS', 'LE', 'LES', 'MAC', 'MC', 'VAN', 'VON', 'Y'])
const NOMBRES_COMUNES = new Set(['MARIA', 'MA', 'MA.', 'M', 'M.', 'JOSE', 'J', 'J.'])
const palabrasCurp = (t) => {
  const limpio = (t || '').toUpperCase().replace(/Ñ/g, '\u0000').normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/\u0000/g, 'Ñ').replace(/[^A-ZÑ. ]/g, ' ')
  const palabras = limpio.split(/\s+/).filter((p) => p.replace(/\./g, ''))
  const sin = palabras.filter((p) => !PARTICULAS.has(p))
  return sin.length ? sin : palabras
}
const inicial = (p) => (!p || p[0] === 'Ñ' ? 'X' : p[0])
const vocalInterna = (p) => [...p.slice(1)].find((c) => 'AEIOU'.includes(c)) || 'X'
const consonanteInterna = (p) => {
  const c = [...p.slice(1)].find((x) => /[A-ZÑ]/.test(x) && !'AEIOU'.includes(x)) || 'X'
  return c === 'Ñ' ? 'X' : c
}
function discrepanciasCurp(curp, nombre, apPat, apMat) {
  if (!curp || curp.length !== 18) return []
  const pat = palabrasCurp(apPat)[0] || ''
  const mat = palabrasCurp(apMat)[0] || ''
  let noms = palabrasCurp(nombre)
  if (noms.length > 1 && NOMBRES_COMUNES.has(noms[0])) noms = noms.slice(1)
  const nom = (noms[0] || '').replace(/\./g, '')
  if (!pat || !nom) return []
  const fallas = []
  if (curp[0] !== inicial(pat) || curp[13] !== consonanteInterna(pat) || ![vocalInterna(pat), 'X'].includes(curp[1])) fallas.push('apellido paterno')
  if (curp[2] !== (mat ? inicial(mat) : 'X') || curp[14] !== (mat ? consonanteInterna(mat) : 'X')) fallas.push('apellido materno')
  if (curp[3] !== inicial(nom) || curp[15] !== consonanteInterna(nom)) fallas.push('nombre')
  return fallas
}

const fechaLarga = (iso) => mayuscula(
  new Date(`${iso}T00:00:00`).toLocaleDateString('es-MX', { weekday: 'long', day: 'numeric', month: 'long' }))
const mayuscula = (t) => t.charAt(0).toUpperCase() + t.slice(1)
const partesFecha = (iso) => {
  const d = new Date(`${iso}T00:00:00`)
  return {
    semana: d.toLocaleDateString('es-MX', { weekday: 'short' }).replace('.', '').toUpperCase(),
    dia: d.getDate(),
    mes: d.toLocaleDateString('es-MX', { month: 'short' }).replace('.', ''),
    mesAnio: mayuscula(d.toLocaleDateString('es-MX', { month: 'long', year: 'numeric' })),
  }
}

// Solo para mostrar: corrige acentos y espacios de los catálogos sin cambiar el valor que se envía al backend
const ACENTOS = [
  [/\bNingun\b/g, 'Ningún'], [/\bAlgun\b/g, 'Algún'], [/corazon\b/g, 'corazón'], [/repeticion\b/g, 'repetición'],
  [/\(presión/g, ' (presión'], [/Quiste Renal/g, 'Quiste renal'],
]
const bonito = (t) => mayuscula(ACENTOS.reduce((s, [re, r]) => s.replace(re, r), t || '').replace(/\s+/g, ' ').trim())
const textoAgua = (t) => mayuscula(t.replace('rellanada', 'rellenada (garrafón)').replace(/\.$/, '').replace(/\.\)$/, ')'))

const VACIO = {
  nombre: '', apellido_paterno: '', apellido_materno: '', curp: '', telefono: '', email: '',
  domicilio: '', codigo_postal: '', estado_residencia: 'Aguascalientes', municipio_residencia: '',
  peso: '', estatura: '', derechohabiencia: '', derechohabiencia_otro: '', toma_suplemento: '', suplemento: '',
  tipo_agua: '', cocina_agua_llave: '', padecimientos: [], padecimiento_otro: '',
  fecha: '', hora: '', whatsapp: true, email_consent: false, entrega_resultados: true, acepta_aviso: false,
  curp_confirmada: false, sitio_web: '',
}

const base = 'w-full h-13 px-4 text-base font-medium text-[#0B2545] bg-white border-[1.5px] rounded-2xl placeholder:text-slate-400 focus:outline-none focus:ring-4 focus:ring-teal-600/15 focus:border-teal-700 transition'
const entrada = `${base} border-[#D5DEE8]`
const entradaError = '!border-red-500 focus:!border-red-600 focus:ring-red-500/15'

// ── Piezas de interfaz ──

function Rinones({ className, izq = 'currentColor', der = 'currentColor', relleno = false }) {
  const pIzq = 'M9 3C5.6 3 3.5 6.3 3.5 10.6S5.4 21 9.2 21c2.4 0 3-2.1 2.3-4-.6-1.6-.5-3 .3-4.2.9-1.3.9-3.1-.2-4.3C10.7 7.4 11.8 3 9 3z'
  const pDer = 'M15 3c3.4 0 5.5 3.3 5.5 7.6S18.6 21 14.8 21c-2.4 0-3-2.1-2.3-4 .6-1.6.5-3-.3-4.2-.9-1.3-.9-3.1.2-4.3C13.3 7.4 12.2 3 15 3z'
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" className={className} strokeWidth="1.8" strokeLinejoin="round">
      <path d={pIzq} fill={relleno ? izq : 'none'} stroke={relleno ? 'none' : izq} />
      <path d={pDer} fill={relleno ? der : 'none'} stroke={relleno ? 'none' : der} />
    </svg>
  )
}

function Tarjeta({ titulo, ayuda, error, children, className = '' }) {
  return (
    <div className={`bg-white rounded-[22px] p-4 sm:p-5 space-y-3 ${error ? 'ring-2 ring-red-500/40' : ''} ${className}`}>
      {(titulo || ayuda) && (
        <div>
          {titulo && <p className="text-[15px] font-bold text-[#0B2545]">{titulo}</p>}
          {ayuda && <p className="text-[13px] text-[#4A5B70] mt-0.5">{ayuda}</p>}
        </div>
      )}
      {children}
      {error && <p className="text-sm font-semibold text-red-700">{error}</p>}
    </div>
  )
}

function Campo({ label, opcional, ayuda, error, children }) {
  return (
    <label className="block">
      <span className="flex items-center justify-between text-sm font-semibold text-[#0B2545] mb-1.5">
        {label}
        {opcional && <span className="text-[11px] font-bold text-[#4A5B70] bg-[#EEF3F8] px-2 py-0.5 rounded-full">Opcional</span>}
      </span>
      {children}
      {ayuda && !error && <span className="block text-[13px] text-[#4A5B70] mt-1.5">{ayuda}</span>}
      {error && <span className="block text-sm font-semibold text-red-700 mt-1.5">{error}</span>}
    </label>
  )
}

function Pastilla({ marcada, onClick, children }) {
  return (
    <button
      type="button" aria-pressed={marcada} onClick={onClick}
      className={`min-h-12 px-2 rounded-2xl border-[1.5px] text-[15px] font-bold transition active:scale-[0.97] ${
        marcada ? 'bg-teal-700 border-teal-700 text-white' : 'bg-white border-[#D5DEE8] text-[#0B2545]'
      }`}
    >
      {children}
    </button>
  )
}

function Segmentos({ opciones, valor, onCambio }) {
  return (
    <div className="grid gap-1 p-1 rounded-2xl bg-[#EEF3F8]" style={{ gridTemplateColumns: `repeat(${opciones.length}, minmax(0, 1fr))` }}>
      {opciones.map((o) => (
        <button
          key={o} type="button" aria-pressed={valor === o} onClick={() => onCambio(o)}
          className={`h-11 rounded-xl text-[15px] font-bold text-[#0B2545] transition ${valor === o ? 'bg-white shadow-[0_1px_4px_rgba(11,37,69,0.15)]' : ''}`}
        >
          {o}
        </button>
      ))}
    </div>
  )
}

function Fila({ marcada, onClick, icono, children }) {
  return (
    <button
      type="button" aria-pressed={marcada} onClick={onClick}
      className={`w-full flex items-center gap-3 min-h-14 px-3.5 py-2 rounded-2xl border-[1.5px] text-left text-[15px] font-semibold text-[#0B2545] transition ${
        marcada ? 'border-teal-700 bg-teal-50' : 'border-[#D5DEE8] bg-white'
      }`}
    >
      {icono && <span className="w-9 h-9 shrink-0 rounded-xl bg-teal-50 text-teal-700 flex items-center justify-center">{icono}</span>}
      <span className="flex-1">{children}</span>
      <span className={`w-[22px] h-[22px] shrink-0 rounded-full border-2 flex items-center justify-center ${marcada ? 'border-teal-700 bg-teal-700 text-white' : 'border-[#D5DEE8]'}`}>
        {marcada && <Check className="w-3 h-3" strokeWidth={3.5} />}
      </span>
    </button>
  )
}

function Chip({ marcada, onClick, children }) {
  return (
    <button
      type="button" aria-pressed={marcada} onClick={onClick}
      className={`flex items-center gap-1.5 min-h-11 px-3.5 rounded-full border-[1.5px] text-sm font-semibold transition active:scale-[0.97] ${
        marcada ? 'bg-teal-700 border-teal-700 text-white' : 'bg-white border-[#D5DEE8] text-[#0B2545]'
      }`}
    >
      {marcada && <Check className="w-3.5 h-3.5" strokeWidth={3} />}
      {children}
    </button>
  )
}

function Interruptor({ id, activo, onCambio, children, linea = true }) {
  return (
    <div className={`flex items-center gap-4 py-3.5 ${linea ? 'border-b border-[#E6ECF2]' : ''}`}>
      <span id={id} className="flex-1 text-sm font-semibold leading-relaxed text-[#0B2545] cursor-pointer" onClick={onCambio}>{children}</span>
      <button
        type="button" role="switch" aria-checked={activo} aria-labelledby={id} onClick={onCambio}
        className={`w-12 h-7 shrink-0 rounded-full p-[3px] flex transition-colors ${activo ? 'bg-teal-700 justify-end' : 'bg-[#C3CDD8] justify-start'}`}
      >
        <span className="w-[22px] h-[22px] rounded-full bg-white shadow-[0_1px_3px_rgba(11,37,69,0.3)]" />
      </button>
    </div>
  )
}

function Anillo({ actual, total }) {
  const c = 2 * Math.PI * 18
  return (
    <div className="relative w-11 h-11 shrink-0" aria-label={`Paso ${actual} de ${total}`} role="img">
      <svg viewBox="0 0 44 44" className="w-11 h-11 -rotate-90" aria-hidden="true">
        <circle cx="22" cy="22" r="18" fill="none" stroke="#D5DEE8" strokeWidth="4" />
        <circle cx="22" cy="22" r="18" fill="none" stroke="#0F766E" strokeWidth="4" strokeLinecap="round"
          strokeDasharray={`${(actual / total) * c} ${c}`} className="transition-all duration-500" />
      </svg>
      <span className="absolute inset-0 flex items-center justify-center text-xs font-extrabold text-[#0B2545]">{actual}/{total}</span>
    </div>
  )
}

// ── Página ──

export default function RegistroPublicoPage() {
  const [params] = useSearchParams()
  const servicio = params.get('servicio')
  const [opciones, setOpciones] = useState(null)
  const [disp, setDisp] = useState(null)
  const [enInicio, setEnInicio] = useState(true)
  const [paso, setPaso] = useState(0)
  const [f, setF] = useState(VACIO)
  const [errores, setErrores] = useState({})
  const [enviando, setEnviando] = useState(false)
  const [errorEnvio, setErrorEnvio] = useState('')
  const [comprobante, setComprobante] = useState(null)
  const [fallaCarga, setFallaCarga] = useState(false)

  const cargarDisponibilidad = () =>
    getDisponibilidadRegistro().then((r) => setDisp(r.data)).catch(() => setFallaCarga(true))

  useEffect(() => {
    document.title = 'Registro para estudios de laboratorio'
    getOpcionesRegistro().then((r) => setOpciones(r.data)).catch(() => setFallaCarga(true))
    cargarDisponibilidad()
  }, [])

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }, [paso, comprobante, enInicio])

  const curp = useMemo(() => leerCurp(f.curp), [f.curp])
  const fallasCurp = useMemo(
    () => (curp ? discrepanciasCurp(curp.curp, f.nombre, f.apellido_paterno, f.apellido_materno) : []),
    [curp, f.nombre, f.apellido_paterno, f.apellido_materno],
  )
  const cambiar = (campo, valor) => {
    setF((x) => ({ ...x, [campo]: valor }))
    setErrores((e) => ({ ...e, [campo]: undefined }))
  }
  const alternarPadecimiento = (p) =>
    setF((x) => {
      const ninguno = opciones.ningun_padecimiento
      let lista = x.padecimientos.includes(p) ? x.padecimientos.filter((y) => y !== p) : [...x.padecimientos, p]
      if (p === ninguno && lista.includes(ninguno)) lista = [ninguno]
      else if (p !== ninguno) lista = lista.filter((y) => y !== ninguno)
      return { ...x, padecimientos: lista }
    })

  const validar = (n) => {
    const e = {}
    const requerido = (campo, msg = 'Este dato es obligatorio') => { if (!String(f[campo]).trim()) e[campo] = msg }
    if (n === 0) {
      requerido('nombre')
      requerido('apellido_paterno')
      if (!curp) e.curp = 'Revisa tu CURP: son 18 caracteres. Puedes consultarla en gob.mx/curp'
      else if (fallasCurp.length && !f.curp_confirmada) e.curp = 'Revisa la CURP o confirma que es correcta'
      if (f.telefono.replace(/\D/g, '').length !== 10) e.telefono = 'Escribe 10 dígitos'
      if (f.email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(f.email.trim())) e.email = 'Correo no válido'
    }
    if (n === 1) {
      requerido('domicilio')
      if (!/^\d{5}$/.test(f.codigo_postal)) e.codigo_postal = 'Escribe los 5 dígitos'
      requerido('estado_residencia')
      requerido('municipio_residencia')
    }
    if (n === 2) {
      const peso = Number(f.peso)
      const est = Number(f.estatura)
      if (!(peso >= 2 && peso <= 300)) e.peso = 'Escribe tu peso en kilos, por ejemplo 70'
      if (!(est >= 50 && est <= 230)) e.estatura = 'Escribe tu estatura en centímetros, por ejemplo 165'
      if (!f.derechohabiencia || (f.derechohabiencia === 'Otro' && !f.derechohabiencia_otro.trim())) e.derechohabiencia = 'Elige una opción'
      if (!f.toma_suplemento || (f.toma_suplemento === 'Sí' && !f.suplemento.trim())) e.suplemento = 'Indica si tomas algún suplemento y cuál'
      if (!f.tipo_agua) e.tipo_agua = 'Elige una opción'
      if (!f.cocina_agua_llave) e.cocina_agua_llave = 'Elige una opción'
      if (!f.padecimientos.length && !f.padecimiento_otro.trim()) e.padecimientos = 'Elige al menos una opción'
    }
    if (n === 3) {
      if (!f.fecha) e.fecha = 'Elige el día de tu cita'
      else if (disp?.con_horario && !f.hora) e.fecha = 'Elige el horario'
    }
    if (n === 4 && !f.acepta_aviso) e.acepta_aviso = 'Para registrarte debes aceptar el aviso de privacidad'
    setErrores(e)
    return Object.keys(e).length === 0
  }

  const siguiente = () => { if (validar(paso)) setPaso((p) => p + 1) }
  const atras = () => { setErrores({}); if (paso === 0) setEnInicio(true); else setPaso((p) => p - 1) }

  const enviar = async () => {
    if (!validar(4)) return
    setEnviando(true)
    setErrorEnvio('')
    const padecimientos = [...f.padecimientos]
    if (f.padecimiento_otro.trim()) padecimientos.push(f.padecimiento_otro.trim())
    try {
      const res = await enviarRegistro({
        nombre: f.nombre, apellido_paterno: f.apellido_paterno, apellido_materno: f.apellido_materno || null,
        curp: curp.curp, telefono: f.telefono, email: f.email.trim() || null,
        domicilio: f.domicilio, codigo_postal: f.codigo_postal, estado_residencia: f.estado_residencia,
        municipio_residencia: f.municipio_residencia, peso: Number(f.peso), estatura: Number(f.estatura),
        derechohabiencia: f.derechohabiencia === 'Otro' ? f.derechohabiencia_otro.trim() : f.derechohabiencia,
        suplemento: f.toma_suplemento === 'Sí' ? f.suplemento.trim() : 'No',
        tipo_agua: f.tipo_agua, cocina_agua_llave: f.cocina_agua_llave, padecimientos,
        fecha: f.fecha, hora: f.hora || null, servicio,
        consentimientos: { whatsapp: f.whatsapp, email: f.email_consent, entrega_resultados: f.entrega_resultados },
        acepta_aviso: f.acepta_aviso, curp_confirmada: f.curp_confirmada, sitio_web: f.sitio_web,
      })
      setComprobante(res.data)
    } catch (err) {
      const d = err.response?.data?.detail
      setErrorEnvio(typeof d === 'string' ? d : 'No se pudo enviar tu registro. Revisa tu conexión e intenta de nuevo.')
      if (err.response?.status === 409) {
        cargarDisponibilidad()
        if (/día|horario/.test(d || '')) {
          setF((x) => ({ ...x, fecha: '', hora: '' }))
          setPaso(3)
        }
      }
    } finally {
      setEnviando(false)
    }
  }

  // ── Comprobante ──
  if (comprobante) {
    const c = comprobante
    return (
      <Pantalla>
        <div className="flex flex-col items-center text-center gap-2 pt-2">
          <div className="w-[72px] h-[72px] rounded-full bg-[#1E9E61] text-white flex items-center justify-center shadow-[0_0_0_10px_#D7F0E3] print:hidden">
            <Check className="w-9 h-9" strokeWidth={3} />
          </div>
          <h1 className="mt-3 text-[26px] font-extrabold tracking-tight text-[#0B2545]">¡Listo, {c.nombre.split(' ')[0]}!</h1>
          <p className="text-[15px] text-[#4A5B70]">
            Tu cita quedó registrada.{f.whatsapp ? ' Te enviaremos un recordatorio por WhatsApp.' : ''}
          </p>
        </div>

        <div className="bg-white rounded-3xl overflow-hidden shadow-[0_8px_24px_rgba(11,37,69,0.08)] print:shadow-none print:border print:border-slate-300">
          <div className="p-5 bg-[#0B2545] text-white flex items-center justify-between gap-3 print:bg-white print:text-[#0B2545]">
            <div>
              <p className="text-xs font-bold uppercase tracking-wider text-white/70 print:text-slate-500">Tu cita</p>
              <p className="mt-1 text-base font-bold">{fechaLarga(c.fecha)}</p>
            </div>
            {c.hora && <p className="text-[34px] font-extrabold tracking-tight">{c.hora}</p>}
          </div>
          <div className="relative mx-5 border-t-2 border-dashed border-[#D5DEE8]">
            <span className="absolute -left-[30px] -top-[11px] w-5 h-5 rounded-full bg-[#EEF3F8] print:hidden" />
            <span className="absolute -right-[30px] -top-[11px] w-5 h-5 rounded-full bg-[#EEF3F8] print:hidden" />
          </div>
          <div className="px-5 pt-4 pb-5 flex flex-col items-center gap-2">
            <p className="text-[13px] font-semibold text-[#4A5B70]">Muestra este folio en recepción</p>
            <div className="flex justify-center [&_svg]:max-w-full" dangerouslySetInnerHTML={{ __html: c.codigo_barras_svg }} />
            <p className="text-2xl font-mono font-bold tracking-[0.2em] text-[#0B2545]">{c.folio}</p>
          </div>
        </div>

        {c.indicaciones.length > 0 && (
          <div className="rounded-[20px] border border-[#F3D3A1] bg-[#FFF4E5] p-4 text-[#6B4100]">
            <p className="font-bold mb-1">Para tu cita</p>
            <ul className="list-disc pl-5 space-y-1 text-sm leading-relaxed">
              {c.indicaciones.map((i) => <li key={i}>{i}</li>)}
            </ul>
          </div>
        )}

        <div className="bg-white rounded-[20px] p-4 space-y-3 text-sm leading-relaxed text-[#0B2545]">
          <p className="flex gap-2.5"><FlaskConical className="w-[18px] h-[18px] shrink-0 mt-0.5 text-teal-700" /><span><span className="font-bold">Estudios:</span> {c.estudios.join(', ')}</span></p>
          <p className="flex gap-2.5"><MapPin className="w-[18px] h-[18px] shrink-0 mt-0.5 text-teal-700" /><span>{c.laboratorio.direccion}</span></p>
          <p className="flex gap-2.5 items-center"><Phone className="w-[18px] h-[18px] shrink-0 text-teal-700" />
            <a href={`tel:${c.laboratorio.telefono.replace(/\D/g, '')}`} className="font-bold text-teal-700">{c.laboratorio.telefono}</a>
          </p>
        </div>
        <p className="text-xs text-[#4A5B70] text-center print:hidden">Toma una captura de pantalla de esta página o imprímela.</p>
        <button onClick={() => window.print()} className="w-full h-14 rounded-2xl bg-teal-700 text-white font-bold flex items-center justify-center gap-2 print:hidden">
          <Printer className="w-5 h-5" /> Imprimir o guardar
        </button>
      </Pantalla>
    )
  }

  if (fallaCarga) {
    return (
      <Pantalla>
        <div className="bg-white rounded-3xl p-6 text-center space-y-3">
          <AlertTriangle className="w-8 h-8 text-amber-500 mx-auto" />
          <p className="text-[#0B2545]">No pudimos cargar el formulario. Revisa tu conexión y vuelve a intentar.</p>
          <button onClick={() => window.location.reload()} className="px-5 h-12 rounded-2xl bg-teal-700 text-white font-bold">Reintentar</button>
        </div>
      </Pantalla>
    )
  }

  if (!opciones || !disp) {
    return <Pantalla><div className="flex justify-center py-20"><Loader2 className="w-8 h-8 text-teal-700 animate-spin" /></div></Pantalla>
  }

  // ── Bienvenida ──
  if (enInicio) {
    return (
      <Pantalla
        pie={(
          <button type="button" onClick={() => setEnInicio(false)} className="flex-1 h-14 rounded-2xl bg-teal-700 text-white text-base font-bold flex items-center justify-center gap-2 active:scale-[0.98] transition">
            Agendar mi cita <ArrowRight className="w-5 h-5" />
          </button>
        )}
      >
        <div className="relative overflow-hidden rounded-[28px] bg-[#0B2545] text-white px-[22px] pt-6 pb-[22px] space-y-3.5">
          <div aria-hidden="true" className="absolute -right-14 -top-14 w-[190px] h-[190px] rounded-full bg-teal-700/60" />
          <div aria-hidden="true" className="absolute right-6 -bottom-8 w-20 h-20 rounded-full bg-[#E8664F]/90" />
          <Rinones relleno izq="rgba(255,255,255,0.92)" der="#F7B5A6" className="absolute right-3.5 top-[18px] w-[92px] h-[92px]" />
          <span className="relative inline-block px-3 py-1.5 rounded-full bg-white/15 text-xs font-bold uppercase tracking-wider">Tamizaje renal</span>
          <h1 className="relative max-w-[220px] text-[30px] leading-[1.12] font-extrabold tracking-tight">Cuida tus riñones a tiempo</h1>
          <p className="relative max-w-[290px] text-[15px] leading-relaxed text-white/85">
            Agenda tu toma de muestra en el laboratorio del INAER. El registro te toma unos 5 minutos.
          </p>
          <div className="relative flex flex-wrap gap-2">
            <span className="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-white/15 text-[13px] font-semibold"><Clock className="w-[15px] h-[15px]" />5 minutos</span>
            <span className="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-white/15 text-[13px] font-semibold"><MapPin className="w-[15px] h-[15px]" />Junto al Hospital Hidalgo</span>
          </div>
        </div>

        {opciones.estudios?.length > 0 && (
          <section className="space-y-2.5">
            <h2 className="text-[17px] font-extrabold text-[#0B2545]">Qué incluye tu estudio</h2>
            <div className="bg-white rounded-[22px] px-4 py-1.5">
              {opciones.estudios.map((e, i) => (
                <div key={e} className={`flex items-center gap-3.5 py-3 ${i < opciones.estudios.length - 1 ? 'border-b border-[#E6ECF2]' : ''}`}>
                  <span className="w-[42px] h-[42px] shrink-0 rounded-[13px] bg-teal-50 text-teal-700 flex items-center justify-center"><FlaskConical className="w-5 h-5" /></span>
                  <p className="text-[15px] font-bold text-[#0B2545]">{e}</p>
                </div>
              ))}
            </div>
          </section>
        )}

        <section className="space-y-2.5">
          <h2 className="text-[17px] font-extrabold text-[#0B2545]">Así de fácil</h2>
          <div className="grid grid-cols-3 gap-2">
            {['Registra tus datos', 'Elige día y hora', 'Presenta tu folio'].map((t, i) => (
              <div key={t} className="bg-white rounded-[18px] p-3 space-y-2">
                <span className="w-7 h-7 rounded-full bg-[#0B2545] text-white text-[13px] font-extrabold flex items-center justify-center">{i + 1}</span>
                <p className="text-[13px] font-bold leading-snug text-[#0B2545]">{t}</p>
              </div>
            ))}
          </div>
        </section>

        {opciones.indicaciones?.length > 0 && (
          <div className="rounded-[22px] border border-[#F3D3A1] bg-[#FFF4E5] p-4 flex gap-3 text-[#6B4100]">
            <Info className="w-[22px] h-[22px] shrink-0 mt-0.5" />
            <div>
              <p className="text-[15px] font-bold">Para el día de tu cita</p>
              <ul className="mt-1 space-y-0.5 text-sm leading-relaxed">
                {opciones.indicaciones.map((i) => <li key={i}>{i}</li>)}
              </ul>
            </div>
          </div>
        )}
      </Pantalla>
    )
  }

  // ── Pasos ──
  const diaElegido = disp.dias.find((d) => d.fecha === f.fecha)
  const manana = diaElegido?.horarios.filter((h) => h < '12:00') || []
  const tarde = diaElegido?.horarios.filter((h) => h >= '12:00') || []
  const mesVisible = disp.dias.length ? partesFecha(f.fecha || disp.dias[0].fecha).mesAnio : ''
  const ultimo = paso === PASOS.length - 1

  const pie = (
    <>
      <button type="button" onClick={atras} className="h-14 px-5 rounded-2xl border-[1.5px] border-[#D5DEE8] bg-white text-[#0B2545] text-base font-bold flex items-center gap-1">
        <ChevronLeft className="w-5 h-5" /> Atrás
      </button>
      {!ultimo ? (
        <button type="button" onClick={siguiente} className="flex-1 h-14 rounded-2xl bg-teal-700 text-white text-base font-bold flex items-center justify-center gap-2 active:scale-[0.98] transition">
          Continuar <ArrowRight className="w-5 h-5" />
        </button>
      ) : (
        <button
          type="button" disabled={enviando} onClick={enviar}
          className={`flex-1 h-14 rounded-2xl text-base font-bold flex items-center justify-center gap-2 transition ${
            f.acepta_aviso ? 'bg-teal-700 text-white active:scale-[0.98]' : 'bg-[#D5DEE8] text-[#4A5B70]'
          } disabled:opacity-60`}
        >
          {enviando ? <Loader2 className="w-5 h-5 animate-spin" /> : <CalendarCheck className="w-5 h-5" />} Confirmar mi cita
        </button>
      )}
    </>
  )

  return (
    <Pantalla paso={paso + 1} total={PASOS.length} onAtras={atras} pie={pie}>
      <div className="space-y-1.5">
        <p className="text-[13px] font-bold text-teal-700">Paso {paso + 1} de {PASOS.length}</p>
        <h1 className="text-[26px] font-extrabold tracking-tight text-[#0B2545]">{PASOS_INFO[paso].titulo}</h1>
        <p className="text-[15px] leading-relaxed text-[#4A5B70]">{PASOS_INFO[paso].texto}</p>
      </div>

      {/* Campo trampa para bots: invisible para personas */}
      <input
        type="text" tabIndex={-1} autoComplete="off" aria-hidden="true" value={f.sitio_web}
        onChange={(e) => cambiar('sitio_web', e.target.value)}
        className="absolute -left-[9999px] w-px h-px opacity-0" name="sitio_web"
      />

      {paso === 0 && (
        <Tarjeta className="space-y-4">
          <Campo label="Nombre(s)" error={errores.nombre}>
            <input className={`${entrada} ${errores.nombre ? entradaError : ''}`} value={f.nombre} onChange={(e) => cambiar('nombre', e.target.value)} autoComplete="given-name" />
          </Campo>
          <Campo label="Apellido paterno" error={errores.apellido_paterno}>
            <input className={`${entrada} ${errores.apellido_paterno ? entradaError : ''}`} value={f.apellido_paterno} onChange={(e) => cambiar('apellido_paterno', e.target.value)} autoComplete="family-name" />
          </Campo>
          <Campo label="Apellido materno" opcional ayuda="Si no tienes, déjalo vacío">
            <input className={entrada} value={f.apellido_materno} onChange={(e) => cambiar('apellido_materno', e.target.value)} />
          </Campo>
          <div>
            <Campo label="CURP" error={errores.curp}>
              <input
                className={`${base} font-mono uppercase tracking-[0.08em] ${errores.curp ? `border-red-500 ${entradaError}` : curp ? 'border-[#1E9E61]' : 'border-[#D5DEE8]'}`}
                maxLength={18} value={f.curp} placeholder="18 caracteres"
                onChange={(e) => cambiar('curp', e.target.value.toUpperCase().replace(/[^A-Z0-9Ñ]/g, ''))}
                autoCapitalize="characters" autoCorrect="off" spellCheck="false"
              />
            </Campo>
            {!curp && !errores.curp && (
              <p className="mt-1.5 text-[13px] leading-relaxed text-[#4A5B70]">
                Con tu CURP obtenemos tu fecha de nacimiento y sexo.{' '}
                <a href="https://www.gob.mx/curp/" target="_blank" rel="noreferrer" className="font-bold text-teal-700 underline-offset-2 hover:underline">Consultar mi CURP</a>
              </p>
            )}
            {curp && (
              <p className="mt-2 flex items-center gap-2 px-3 py-2.5 rounded-xl bg-[#E7F6EE] text-[#11633A] text-[13px] font-semibold">
                <Check className="w-[18px] h-[18px] shrink-0" strokeWidth={2.6} />
                {curp.sexo} · nació el {curp.nacimiento.toLocaleDateString('es-MX')} · {curp.edad} años
              </p>
            )}
            {curp && fallasCurp.length > 0 && (
              <div className="mt-2 p-3 rounded-2xl bg-[#FFF4E5] border border-[#F3D3A1] space-y-2">
                <p className="text-sm text-[#6B4100]">
                  Esta CURP no corresponde a tu {fallasCurp.join(' ni a tu ')} como lo escribiste. Revisa que sea la
                  tuya y que tu nombre esté escrito como en tu acta de nacimiento.
                </p>
                <Fila marcada={f.curp_confirmada} onClick={() => cambiar('curp_confirmada', !f.curp_confirmada)}>
                  Ya lo revisé: la CURP es mía y está bien escrita
                </Fila>
              </div>
            )}
          </div>
          <Campo label="Teléfono celular" error={errores.telefono} ayuda="10 dígitos, de preferencia con WhatsApp">
            <span className={`flex h-13 rounded-2xl border-[1.5px] bg-white overflow-hidden focus-within:ring-4 focus-within:ring-teal-600/15 focus-within:border-teal-700 ${errores.telefono ? 'border-red-500' : 'border-[#D5DEE8]'}`}>
              <span className="flex items-center px-3 bg-[#F4F7FA] border-r-[1.5px] border-[#D5DEE8] text-[15px] font-bold text-[#4A5B70]">+52</span>
              <input className="flex-1 min-w-0 px-3.5 text-base font-medium text-[#0B2545] bg-transparent focus:outline-none" type="tel" inputMode="numeric"
                value={f.telefono} onChange={(e) => cambiar('telefono', e.target.value)} autoComplete="tel-national" />
            </span>
          </Campo>
          <Campo label="Correo electrónico" opcional error={errores.email}>
            <input className={`${entrada} ${errores.email ? entradaError : ''}`} type="email" placeholder="tu@correo.com" value={f.email} onChange={(e) => cambiar('email', e.target.value)} autoComplete="email" />
          </Campo>
        </Tarjeta>
      )}

      {paso === 1 && (
        <Tarjeta className="space-y-4">
          <Campo label="Calle, número y colonia" error={errores.domicilio}>
            <textarea className={`${entrada} h-auto py-3 resize-none leading-snug ${errores.domicilio ? entradaError : ''}`} rows={3} value={f.domicilio} onChange={(e) => cambiar('domicilio', e.target.value)} autoComplete="street-address" />
          </Campo>
          <Campo label="Código postal" error={errores.codigo_postal}>
            <input className={`${entrada} max-w-[160px] font-mono tracking-[0.12em] ${errores.codigo_postal ? entradaError : ''}`} inputMode="numeric" maxLength={5} value={f.codigo_postal}
              onChange={(e) => cambiar('codigo_postal', e.target.value.replace(/\D/g, ''))} autoComplete="postal-code" />
          </Campo>
          <Campo label="Estado donde vives" error={errores.estado_residencia}>
            <select className={entrada} value={f.estado_residencia} onChange={(e) => cambiar('estado_residencia', e.target.value)}>
              {opciones.estados.map((e) => <option key={e}>{e}</option>)}
            </select>
          </Campo>
          <Campo label="Municipio" error={errores.municipio_residencia} ayuda={f.estado_residencia === 'Aguascalientes' ? 'Escribe o elige de la lista' : null}>
            <input className={`${entrada} ${errores.municipio_residencia ? entradaError : ''}`} value={f.municipio_residencia}
              onChange={(e) => cambiar('municipio_residencia', e.target.value)} list={f.estado_residencia === 'Aguascalientes' ? 'municipios-ags' : undefined} />
            <datalist id="municipios-ags">{MUNICIPIOS_AGS.map((m) => <option key={m} value={m} />)}</datalist>
          </Campo>
        </Tarjeta>
      )}

      {paso === 2 && (
        <>
          <div className="grid grid-cols-2 gap-2.5">
            {[['peso', 'Peso', 'kg', '70', 'decimal'], ['estatura', 'Estatura', 'cm', '165', 'numeric']].map(([campo, label, unidad, ej, modo]) => (
              <label key={campo} className={`block bg-white rounded-[20px] px-4 py-3.5 ${errores[campo] ? 'ring-2 ring-red-500/40' : ''}`}>
                <span className="block text-[13px] font-bold text-[#4A5B70]">{label}</span>
                <span className="flex items-baseline gap-1.5">
                  <input className="w-full min-w-0 bg-transparent text-[28px] font-extrabold text-[#0B2545] placeholder:text-slate-300 focus:outline-none" inputMode={modo} placeholder={ej}
                    value={f[campo]} onChange={(e) => cambiar(campo, campo === 'peso' ? e.target.value.replace(',', '.') : e.target.value)} />
                  <span className="text-[15px] font-bold text-[#4A5B70]">{unidad}</span>
                </span>
                {errores[campo] && <span className="block text-xs font-semibold text-red-700 mt-1">{errores[campo]}</span>}
              </label>
            ))}
          </div>

          <Tarjeta titulo="Servicio médico" ayuda="¿A qué institución estás afiliado?" error={errores.derechohabiencia}>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {[...opciones.derechohabiencia, 'Otro'].map((o) => (
                <Pastilla key={o} marcada={f.derechohabiencia === o} onClick={() => cambiar('derechohabiencia', o)}>{o}</Pastilla>
              ))}
            </div>
            {f.derechohabiencia === 'Otro' && (
              <input className={entrada} placeholder="¿Cuál?" value={f.derechohabiencia_otro} onChange={(e) => cambiar('derechohabiencia_otro', e.target.value)} />
            )}
          </Tarjeta>

          <Tarjeta titulo="¿Tomas algún suplemento?" ayuda="Creatina, proteína, etc." error={errores.suplemento}>
            <Segmentos opciones={['No', 'Sí']} valor={f.toma_suplemento} onCambio={(o) => { cambiar('toma_suplemento', o); setErrores((e) => ({ ...e, suplemento: undefined })) }} />
            {f.toma_suplemento === 'Sí' && (
              <input className={entrada} placeholder="¿Cuál?" value={f.suplemento} onChange={(e) => cambiar('suplemento', e.target.value)} />
            )}
          </Tarjeta>

          <Tarjeta titulo="¿Qué agua tomas?" error={errores.tipo_agua}>
            <div className="space-y-2">
              {opciones.tipos_agua.map((o) => (
                <Fila key={o} marcada={f.tipo_agua === o} onClick={() => cambiar('tipo_agua', o)} icono={<Droplet className="w-[18px] h-[18px]" />}>
                  {textoAgua(o)}
                </Fila>
              ))}
            </div>
          </Tarjeta>

          <Tarjeta titulo="¿Cocinas con agua de la llave?" error={errores.cocina_agua_llave}>
            <Segmentos opciones={opciones.cocina_agua} valor={f.cocina_agua_llave} onCambio={(o) => cambiar('cocina_agua_llave', o)} />
          </Tarjeta>

          <Tarjeta titulo="¿Tienes alguno de estos padecimientos?" ayuda="Elige uno o varios" error={errores.padecimientos}>
            <div className="flex flex-wrap gap-2">
              {opciones.padecimientos.map((o) => (
                <Chip key={o} marcada={f.padecimientos.includes(o)} onClick={() => { alternarPadecimiento(o); setErrores((e) => ({ ...e, padecimientos: undefined })) }}>
                  {bonito(o)}
                </Chip>
              ))}
            </div>
            <input className={entrada} aria-label="Otro padecimiento" placeholder="Otro padecimiento (opcional)" value={f.padecimiento_otro}
              onChange={(e) => { cambiar('padecimiento_otro', e.target.value); setErrores((x) => ({ ...x, padecimientos: undefined })) }} />
          </Tarjeta>
        </>
      )}

      {paso === 3 && (
        <>
          {disp.dias.length === 0 ? (
            <p className="p-4 rounded-2xl bg-[#FFF4E5] text-[#6B4100]">
              Por ahora no hay lugares disponibles. Llama al laboratorio: {opciones.laboratorio.telefono}.
            </p>
          ) : (
            <>
              <section className="space-y-2.5">
                <div className="flex items-baseline justify-between">
                  <p className="text-[15px] font-bold text-[#0B2545]">Día</p>
                  <p className="text-[13px] font-semibold text-[#4A5B70]">{mesVisible}</p>
                </div>
                <div className="flex gap-2.5 overflow-x-auto -mx-4 px-4 pb-1.5 pt-0.5 snap-x [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
                  {disp.dias.map((d) => {
                    const p = partesFecha(d.fecha)
                    const sel = f.fecha === d.fecha
                    return (
                      <button
                        key={d.fecha} type="button" aria-pressed={sel} aria-label={fechaLarga(d.fecha)}
                        onClick={() => {
                          setF((x) => ({ ...x, fecha: d.fecha, hora: d.horarios.length === 1 ? d.horarios[0] : '' }))
                          setErrores((e) => ({ ...e, fecha: undefined }))
                          setTimeout(() => document.getElementById('horarios')?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 50)
                        }}
                        className={`snap-start shrink-0 w-[66px] h-[88px] rounded-[20px] border-[1.5px] flex flex-col items-center justify-center gap-0.5 transition active:scale-[0.96] ${
                          sel ? 'bg-[#0B2545] border-[#0B2545] text-white' : 'bg-white border-[#D5DEE8] text-[#0B2545]'
                        }`}
                      >
                        <span className="text-xs font-bold tracking-wider">{p.semana}</span>
                        <span className="text-[26px] font-extrabold leading-tight">{p.dia}</span>
                        <span className="text-xs font-semibold">{p.mes}</span>
                      </button>
                    )
                  })}
                </div>
              </section>

              {diaElegido && diaElegido.horarios.length > 0 && (
                <div id="horarios">
                  <Tarjeta titulo="Hora">
                    {[['Mañana', manana], ['Tarde', tarde]].filter(([, l]) => l.length).map(([nombre, lista]) => (
                      <div key={nombre} className="space-y-2">
                        <p className="text-xs font-bold uppercase tracking-wider text-[#4A5B70]">{nombre}</p>
                        <div className="grid grid-cols-3 gap-2">
                          {lista.map((h) => (
                            <Pastilla key={h} marcada={f.hora === h} onClick={() => cambiar('hora', h)}>{h}</Pastilla>
                          ))}
                        </div>
                      </div>
                    ))}
                  </Tarjeta>
                </div>
              )}

              <div className="flex items-center gap-3 px-4 py-3.5 rounded-[18px] bg-[#0B2545] text-white">
                <CalendarDays className="w-[22px] h-[22px] shrink-0" />
                <p className="text-sm font-semibold leading-snug">
                  {f.fecha
                    ? `${fechaLarga(f.fecha)}${f.hora ? ` · ${f.hora} h` : disp.con_horario ? ' · elige un horario' : ''}`
                    : `Elige un día. Las fechas empiezan a partir del ${fechaLarga(disp.primer_dia).toLowerCase()}.`}
                </p>
              </div>
            </>
          )}
          {errores.fecha && <p className="text-sm font-semibold text-red-700">{errores.fecha}</p>}
        </>
      )}

      {paso === 4 && (
        <>
          <div className="bg-white rounded-[22px] overflow-hidden">
            <div className="px-[18px] py-4 flex items-start gap-3">
              <div className="flex-1 min-w-0">
                <p className="text-[17px] font-extrabold text-[#0B2545]">{[f.nombre, f.apellido_paterno, f.apellido_materno].filter(Boolean).join(' ')}</p>
                <p className="mt-1 text-[13px] font-mono text-[#4A5B70] break-all">{curp?.curp}</p>
                <p className="text-sm text-[#4A5B70]">Tel. {f.telefono}</p>
              </div>
              <button type="button" onClick={() => setPaso(0)} className="min-h-11 px-3 text-sm font-bold text-teal-700">Editar</button>
            </div>
            <div className="h-px bg-[#E6ECF2] mx-[18px]" />
            <div className="px-[18px] py-4 flex items-center gap-3 bg-teal-50">
              <span className="w-11 h-11 shrink-0 rounded-2xl bg-teal-700 text-white flex items-center justify-center"><CalendarDays className="w-[22px] h-[22px]" /></span>
              <div className="flex-1 min-w-0">
                <p className="text-[15px] font-extrabold text-[#0B2545]">{f.fecha && fechaLarga(f.fecha)}</p>
                {f.hora && <p className="text-sm font-semibold text-[#2C3E55]">A las {f.hora} h</p>}
              </div>
              <button type="button" onClick={() => setPaso(3)} className="min-h-11 px-3 text-sm font-bold text-teal-700">Cambiar</button>
            </div>
          </div>

          <div className={`bg-white rounded-[22px] px-4 py-1 ${errores.acepta_aviso ? 'ring-2 ring-red-500/40' : ''}`}>
            <Interruptor id="c-wa" activo={f.whatsapp} onCambio={() => cambiar('whatsapp', !f.whatsapp)}>
              Acepto recibir por WhatsApp el recordatorio de mi cita
            </Interruptor>
            <Interruptor id="c-res" activo={f.entrega_resultados} onCambio={() => cambiar('entrega_resultados', !f.entrega_resultados)}>
              Acepto que me entreguen mis resultados por medios electrónicos
            </Interruptor>
            {f.email.trim() && (
              <Interruptor id="c-email" activo={f.email_consent} onCambio={() => cambiar('email_consent', !f.email_consent)}>
                Acepto recibir información por correo electrónico
              </Interruptor>
            )}
            <Interruptor id="c-aviso" linea={false} activo={f.acepta_aviso} onCambio={() => cambiar('acepta_aviso', !f.acepta_aviso)}>
              Acepto que el laboratorio trate mis datos personales y de salud para realizar mis estudios y entregar mis
              resultados, conforme al{' '}
              {opciones.aviso_privacidad_url ? (
                <a href={opciones.aviso_privacidad_url} target="_blank" rel="noreferrer" className="underline text-teal-700" onClick={(e) => e.stopPropagation()}>aviso de privacidad</a>
              ) : 'aviso de privacidad'}.
            </Interruptor>
          </div>
          {(errores.acepta_aviso || !f.acepta_aviso) && (
            <p className={`text-sm font-semibold ${errores.acepta_aviso ? 'text-red-700' : 'text-[#4A5B70]'}`}>
              Para confirmar tu cita, acepta el aviso de privacidad.
            </p>
          )}
          {errorEnvio && (
            <div className="p-4 rounded-2xl bg-red-50 border border-red-200 text-red-800 flex gap-2">
              <AlertTriangle className="w-5 h-5 shrink-0" /> <span>{errorEnvio}</span>
            </div>
          )}
        </>
      )}
    </Pantalla>
  )
}

function Pantalla({ children, paso, total, onAtras, pie }) {
  const enPasos = Boolean(paso)
  return (
    <div className="min-h-screen bg-[#EEF3F8] text-[#0B2545] print:bg-white" style={FUENTE}>
      <header className="sticky top-0 z-20 bg-[#EEF3F8] shadow-[0_1px_0_#E1E8F0] print:hidden">
        <div className="max-w-lg mx-auto px-4 sm:px-5 pt-4 pb-3 flex items-center gap-3">
          {enPasos ? (
            <button type="button" onClick={onAtras} aria-label="Regresar al paso anterior"
              className="w-11 h-11 shrink-0 rounded-2xl border-[1.5px] border-[#D5DEE8] bg-white flex items-center justify-center">
              <ChevronLeft className="w-5 h-5" strokeWidth={2.4} />
            </button>
          ) : (
            <span className="w-11 h-11 shrink-0 rounded-2xl bg-[#0B2545] flex items-center justify-center">
              <Rinones izq="#FFFFFF" der="#5EEAD4" className="w-6 h-6" />
            </span>
          )}
          <div className="flex-1 min-w-0">
            <p className="text-[15px] font-bold leading-tight">Laboratorio de función renal</p>
            <p className="text-xs font-medium text-[#4A5B70] mt-0.5">INAER · Registro de estudios</p>
          </div>
          {enPasos && <Anillo actual={paso} total={total} />}
        </div>
        {enPasos && (
          <div className="max-w-lg mx-auto px-4 sm:px-5 pb-2 flex gap-1.5" aria-hidden="true">
            {Array.from({ length: total }, (_, i) => (
              <div key={i} className={`h-1.5 flex-1 rounded-full transition-colors duration-500 ${i < paso ? 'bg-teal-700' : 'bg-[#D5DEE8]'}`} />
            ))}
          </div>
        )}
      </header>
      <main className="max-w-lg mx-auto px-4 sm:px-5 pt-3 pb-8 space-y-4">{children}</main>
      {pie && (
        <div className="sticky bottom-0 z-20 bg-white border-t border-[#E1E8F0] print:hidden">
          <div className="max-w-lg mx-auto px-4 sm:px-5 pt-3 pb-[max(1.25rem,env(safe-area-inset-bottom))] flex gap-2.5">{pie}</div>
        </div>
      )}
    </div>
  )
}
