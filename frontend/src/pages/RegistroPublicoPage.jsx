import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import { AlertTriangle, ArrowRight, CalendarDays, Check, ChevronLeft, Droplet, FlaskConical, Info, Loader2, MapPin, Navigation, Phone } from 'lucide-react'
import { enviarRegistro, getDisponibilidadRegistro, getOpcionesRegistro } from '../api/client.js'

// Autorregistro público (sin sesión), pensado para celular. Reemplaza al Google Form "2025 Formulario Tamizaje
// CHMH": mismas preguntas y opciones, pero la fecha de nacimiento, el sexo y la edad salen de la CURP, los números
// se validan y la persona elige su cita. Al final recibe un folio con código de barras para recepción.
// Diseño visual: "Agenda tu cita – LabResultados" (Claude Design).

const CURP_RE = /^[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]\d$/
const CURP_VALORES = '0123456789ABCDEFGHIJKLMNÑOPQRSTUVWXYZ'
// Paso 0 es la bienvenida; los pasos 1 a 5 son el formulario.
const PASOS = ['Tus datos', '¿Dónde vives?', 'Un poco de tu salud', 'Elige tu cita', 'Revisa y confirma']
const SUBTITULOS = [
  'Escríbelos como aparecen en tu acta de nacimiento.',
  'Tu domicilio actual, aunque no coincida con tu INE.',
  'Nos ayuda a interpretar mejor tus resultados.',
  'Elige el día y la hora que prefieras.',
  null,
]
const MUNICIPIOS_AGS = ['Aguascalientes', 'Asientos', 'Calvillo', 'Cosío', 'El Llano', 'Jesús María', 'Pabellón de Arteaga',
  'Rincón de Romos', 'San Francisco de los Romo', 'San José de Gracia', 'Tepezalá']

// Paleta del diseño
export const ACENTO = '#0F766E'
export const TINTE = '#E7F1F0'
export const TINTA = '#0B2545'
export const BORDE = '#D5DEE8'

export function leerCurp(valor) {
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
  const limpio = (t || '').toUpperCase().replace(/Ñ/g, '\u0000').normalize('NFD').replace(/[̀-ͯ]/g, '')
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

const fecha = (iso) => new Date(`${iso}T00:00:00`)
const mayuscula = (t) => t.charAt(0).toUpperCase() + t.slice(1)
export const fechaLarga = (iso) => mayuscula(fecha(iso).toLocaleDateString('es-MX', { weekday: 'long', day: 'numeric', month: 'long' }))
const diaCorto = (iso) => fecha(iso).toLocaleDateString('es-MX', { weekday: 'short' }).replace('.', '').toUpperCase()
const mesCorto = (iso) => fecha(iso).toLocaleDateString('es-MX', { month: 'short' }).replace('.', '')
const mesAnio = (iso) => mayuscula(fecha(iso).toLocaleDateString('es-MX', { month: 'long', year: 'numeric' }).replace(' de ', ' '))
const textoAgua = (o) => mayuscula(o.replace('rellanada', 'rellenada (garrafón)').replace(/\.$/, ''))
  .replace('(ciel, bonafont, epura, etc)', '(Ciel, Bonafont, Epura…)')
const telefonoBonito = (t) => {
  const d = t.replace(/\D/g, '')
  return d.length === 10 ? `${d.slice(0, 3)} ${d.slice(3, 6)} ${d.slice(6)}` : t
}

const VACIO = {
  nombre: '', apellido_paterno: '', apellido_materno: '', curp: '', telefono: '', email: '',
  domicilio: '', codigo_postal: '', estado_residencia: 'Aguascalientes', municipio_residencia: '',
  peso: '', estatura: '', derechohabiencia: '', derechohabiencia_otro: '', toma_suplemento: '', suplemento: '',
  tipo_agua: '', cocina_agua_llave: '', padecimientos: [], padecimiento_otro: '',
  fecha: '', hora: '', whatsapp: true, email_consent: false, entrega_resultados: true, acepta_aviso: false,
  curp_confirmada: false, sitio_web: '',
}

export const entrada = 'w-full h-[52px] px-4 rounded-[14px] border-[1.5px] border-[#D5DEE8] bg-white text-base font-medium text-[#0B2545] placeholder:text-[#8A99AB] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/25 focus:border-[#0F766E]'
export const tarjeta = 'bg-white rounded-[22px] p-4'

// Sede de la toma según la hora (la regla y las direcciones vienen del backend).
export function sedeDeHora(sedes, hora) {
  if (!hora || !sedes?.length) return null
  return sedes.find((s) => (!s.desde || hora >= s.desde) && (!s.hasta || hora < s.hasta)) || null
}

export function TarjetaSede({ sede, titulo = 'Dónde es tu cita' }) {
  return (
    <div className="bg-white rounded-[20px] px-4 py-3.5 flex flex-col gap-2.5 text-sm leading-snug">
      <p className="text-xs font-bold tracking-wider uppercase text-[#4A5B70]">{titulo}</p>
      <div className="flex gap-2.5">
        <MapPin className="w-[18px] h-[18px] shrink-0 mt-px" style={{ color: ACENTO }} />
        <div>
          <p className="font-bold text-[#0B2545]">{sede.nombre}</p>
          <p className="mt-0.5 text-[#4A5B70]">{sede.direccion}</p>
        </div>
      </div>
      {sede.maps_url && (
        <a href={sede.maps_url} target="_blank" rel="noopener noreferrer"
          className="self-start min-h-11 px-4 rounded-full flex items-center gap-2 text-sm font-bold text-white print:hidden"
          style={{ background: ACENTO }}>
          <Navigation className="w-4 h-4" />Cómo llegar (Google Maps)
        </a>
      )}
      {sede.maps_url && <p className="hidden print:block text-xs text-[#4A5B70] break-all">{sede.maps_url}</p>}
    </div>
  )
}

export function Campo({ label, opcional, error, children }) {
  return (
    <label className="flex flex-col gap-1.5 text-sm font-semibold">
      <span className="flex items-center justify-between gap-1 whitespace-nowrap">
        {label}
        {opcional && <span className="text-[11px] font-bold text-[#4A5B70] bg-[#EEF3F8] px-1.5 py-0.5 rounded-full">Opcional</span>}
      </span>
      {children}
      {error && <span className="text-[13px] font-semibold text-[#B42318]">{error}</span>}
    </label>
  )
}

export const Error = ({ children }) => (children ? <p className="text-[13px] font-semibold text-[#B42318]">{children}</p> : null)

function Segmentado({ opciones, valor, onElegir }) {
  return (
    <div className="grid gap-1 p-1 rounded-[14px] bg-[#EEF3F8]" style={{ gridTemplateColumns: `repeat(${opciones.length}, minmax(0, 1fr))` }}>
      {opciones.map((o) => (
        <button key={o} type="button" aria-pressed={valor === o} onClick={() => onElegir(o)}
          className={`h-[42px] rounded-[11px] text-[15px] font-bold transition ${valor === o ? 'bg-white shadow-[0_1px_4px_rgba(11,37,69,0.15)]' : ''}`}>
          {o}
        </button>
      ))}
    </div>
  )
}

export function Chip({ activo, onClick, children, className = '' }) {
  return (
    <button type="button" aria-pressed={activo} onClick={onClick}
      className={`border-[1.5px] transition ${className}`}
      style={{ background: activo ? ACENTO : '#FFFFFF', color: activo ? '#FFFFFF' : TINTA, borderColor: activo ? ACENTO : BORDE }}>
      {children}
    </button>
  )
}

export function Interruptor({ activo, onClick, children, linea = true }) {
  return (
    <button type="button" role="switch" aria-checked={activo} onClick={onClick}
      className={`w-full flex items-center gap-3.5 py-3.5 text-left ${linea ? 'border-b border-[#E6ECF2]' : ''}`}>
      <span className="flex-1 text-sm font-semibold leading-snug">{children}</span>
      <span className="w-12 h-7 shrink-0 rounded-full p-[3px] flex transition-colors"
        style={{ background: activo ? ACENTO : '#C3CDD8', justifyContent: activo ? 'flex-end' : 'flex-start' }}>
        <span className="w-[22px] h-[22px] rounded-full bg-white shadow-[0_1px_3px_rgba(11,37,69,0.3)]" />
      </span>
    </button>
  )
}

export function Rinones({ size = 24, relleno = false }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" strokeWidth="1.8" strokeLinejoin="round">
      <path d="M9 3C5.6 3 3.5 6.3 3.5 10.6S5.4 21 9.2 21c2.4 0 3-2.1 2.3-4-.6-1.6-.5-3 .3-4.2.9-1.3.9-3.1-.2-4.3C10.7 7.4 11.8 3 9 3z"
        stroke={relleno ? 'none' : '#FFFFFF'} fill={relleno ? '#FFFFFF' : 'none'} fillOpacity="0.92" />
      <path d="M15 3c3.4 0 5.5 3.3 5.5 7.6S18.6 21 14.8 21c-2.4 0-3-2.1-2.3-4 .6-1.6.5-3-.3-4.2-.9-1.3-.9-3.1.2-4.3C13.3 7.4 12.2 3 15 3z"
        stroke={relleno ? 'none' : '#7FB8B2'} fill={relleno ? '#F7B5A6' : 'none'} />
    </svg>
  )
}

export default function RegistroPublicoPage() {
  const [params] = useSearchParams()
  const servicio = params.get('servicio')
  const [opciones, setOpciones] = useState(null)
  const [disp, setDisp] = useState(null)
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
    document.title = 'Agenda tu cita – Laboratorio de función renal'
    getOpcionesRegistro().then((r) => setOpciones(r.data)).catch(() => setFallaCarga(true))
    cargarDisponibilidad()
  }, [])

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }, [paso, comprobante])

  const curp = useMemo(() => leerCurp(f.curp), [f.curp])
  const fallasCurp = useMemo(
    () => (curp ? discrepanciasCurp(curp.curp, f.nombre, f.apellido_paterno, f.apellido_materno) : []),
    [curp, f.nombre, f.apellido_paterno, f.apellido_materno],
  )
  const cambiar = (campo, valor) => {
    setF((x) => ({ ...x, [campo]: valor }))
    setErrores((e) => ({ ...e, [campo]: undefined }))
  }
  const alternarPadecimiento = (p) => {
    setF((x) => {
      const ninguno = opciones.ningun_padecimiento
      let lista = x.padecimientos.includes(p) ? x.padecimientos.filter((y) => y !== p) : [...x.padecimientos, p]
      if (p === ninguno && lista.includes(ninguno)) lista = [ninguno]
      else if (p !== ninguno) lista = lista.filter((y) => y !== ninguno)
      return { ...x, padecimientos: lista }
    })
    setErrores((e) => ({ ...e, padecimientos: undefined }))
  }

  // n = paso del formulario (0 a 4), sin contar la bienvenida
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
      if (!(peso >= 2 && peso <= 300)) e.peso = 'En kilos, por ejemplo 70'
      if (!(est >= 50 && est <= 230)) e.estatura = 'En centímetros, por ejemplo 165'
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
    if (n === 4 && !f.acepta_aviso) e.acepta_aviso = 'Para confirmar tu cita, acepta el aviso de privacidad.'
    setErrores(e)
    return Object.keys(e).length === 0
  }

  const siguiente = () => { if (paso === 0 || validar(paso - 1)) setPaso((p) => p + 1) }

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
          setPaso(4)
        }
      }
    } finally {
      setEnviando(false)
    }
  }

  if (comprobante) return <Comprobante c={comprobante} />

  if (fallaCarga) {
    return (
      <Pantalla>
        <div className={`${tarjeta} text-center space-y-3 py-6`}>
          <AlertTriangle className="w-8 h-8 text-amber-500 mx-auto" />
          <p>No pudimos cargar el formulario. Revisa tu conexión y vuelve a intentar.</p>
          <button onClick={() => window.location.reload()} className="px-5 h-12 rounded-2xl text-white font-bold" style={{ background: ACENTO }}>Reintentar</button>
        </div>
      </Pantalla>
    )
  }

  if (!opciones || !disp) {
    return <Pantalla><div className="flex justify-center py-20"><Loader2 className="w-8 h-8 animate-spin" style={{ color: ACENTO }} /></div></Pantalla>
  }

  const sedes = opciones?.sedes || []
  const sedeElegida = sedeDeHora(sedes, f.hora)
  const estudios = opciones.estudios_detalle || opciones.estudios.map((nombre) => ({ nombre }))
  const ultimo = paso === PASOS.length

  const pie = (
    <>
      {paso > 0 && (
        <button type="button" onClick={() => setPaso((p) => p - 1)}
          className="h-14 px-5 rounded-2xl border-[1.5px] border-[#D5DEE8] bg-white text-base font-bold">
          Atrás
        </button>
      )}
      {ultimo ? (
        <BotonPrincipal onClick={enviar} deshabilitado={enviando} gris={!f.acepta_aviso}>
          {enviando && <Loader2 className="w-5 h-5 animate-spin" />}
          Confirmar mi cita
        </BotonPrincipal>
      ) : (
        <BotonPrincipal onClick={siguiente}>{paso === 0 ? 'Agendar mi cita' : 'Continuar'}</BotonPrincipal>
      )}
    </>
  )

  const anillo = paso > 0 && (
    <div className="relative w-11 h-11 shrink-0">
      <svg aria-hidden="true" width="44" height="44" viewBox="0 0 44 44" className="-rotate-90">
        <circle cx="22" cy="22" r="18" fill="none" stroke={BORDE} strokeWidth="4" />
        <circle cx="22" cy="22" r="18" fill="none" stroke={ACENTO} strokeWidth="4" strokeLinecap="round"
          strokeDasharray={`${((paso / PASOS.length) * 113.1).toFixed(1)} 113.1`} />
      </svg>
      <span className="absolute inset-0 flex items-center justify-center text-xs font-extrabold">{paso}/{PASOS.length}</span>
    </div>
  )

  return (
    <Pantalla atras={paso > 0 ? () => setPaso((p) => p - 1) : null} extra={anillo} progreso={paso > 0 ? paso : null} pie={pie}>
      {/* Campo trampa para bots: invisible para personas */}
      <input
        type="text" tabIndex={-1} autoComplete="off" aria-hidden="true" value={f.sitio_web}
        onChange={(e) => cambiar('sitio_web', e.target.value)}
        className="absolute -left-[9999px] w-px h-px opacity-0" name="sitio_web"
      />

      {paso === 0 && (
        <>
          <div className="relative overflow-hidden rounded-[28px] bg-[#0B2545] text-white px-[22px] lg:px-9 pt-6 lg:pt-9 pb-[22px] lg:pb-9 flex flex-col gap-3.5">
            <div aria-hidden="true" className="absolute -right-14 -top-14 w-[190px] h-[190px] rounded-full opacity-45" style={{ background: ACENTO }} />
            <div aria-hidden="true" className="absolute right-[26px] -bottom-[30px] w-20 h-20 rounded-full bg-[#E8664F] opacity-90" />
            <div className="absolute right-3.5 top-[18px]"><Rinones size={92} relleno /></div>
            <span className="relative self-start px-3 py-1.5 rounded-full bg-white/15 text-xs font-bold tracking-wider uppercase">Tamizaje renal</span>
            <h1 className="relative max-w-[220px] lg:max-w-[440px] text-[30px] lg:text-[40px] leading-[1.12] font-extrabold tracking-tight">Cuida tus riñones a tiempo</h1>
            <p className="relative max-w-[290px] lg:max-w-[460px] text-[15px] lg:text-[17px] leading-normal text-white/85">
              La enfermedad renal casi no da síntomas al principio. Una prueba sencilla puede detectarla a tiempo.
            </p>
          </div>

          <div className="flex flex-col gap-5 lg:grid lg:grid-cols-2 lg:items-start">
          <div className="flex flex-col gap-2.5">
            <h2 className="text-[17px] font-extrabold">¿Por qué hacerte la prueba?</h2>
            <div className="bg-white rounded-[22px] px-4 py-1.5">
              {[
                ['Puede avanzar en silencio', 'Cuando aparecen molestias, el riñón suele llevar tiempo dañado.'],
                ['Hay factores de riesgo comunes', 'Diabetes, presión alta, sobrepeso o familiares con enfermedad renal.'],
                ['A tiempo se puede frenar', 'Detectarla pronto permite cuidar tus riñones y evitar que empeore.'],
              ].map(([t, d], i, a) => (
                <div key={t} className={`flex items-start gap-3.5 py-3 ${i < a.length - 1 ? 'border-b border-[#E6ECF2]' : ''}`}>
                  <span className="w-7 h-7 shrink-0 rounded-full text-white text-[13px] font-extrabold flex items-center justify-center" style={{ background: ACENTO }}>{i + 1}</span>
                  <div className="min-w-0">
                    <p className="text-[15px] font-bold">{t}</p>
                    <p className="mt-0.5 text-[13px] leading-snug text-[#4A5B70]">{d}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="flex flex-col gap-2.5">
            <h2 className="text-[17px] font-extrabold">Qué incluye tu estudio</h2>
            <div className="bg-white rounded-[22px] px-4 py-1.5">
              {estudios.map((e, i) => (
                <div key={e.nombre} className={`flex items-center gap-3.5 py-3 ${i < estudios.length - 1 ? 'border-b border-[#E6ECF2]' : ''}`}>
                  <div className="w-[42px] h-[42px] shrink-0 rounded-[13px] flex items-center justify-center" style={{ background: TINTE, color: ACENTO }}>
                    <FlaskConical className="w-5 h-5" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-[15px] font-bold">{e.nombre}</p>
                    {e.descripcion
                      ? <p className="mt-0.5 text-[13px] leading-snug text-[#4A5B70]">{e.descripcion}</p>
                      : e.muestra && <p className="mt-0.5 text-[13px] text-[#4A5B70]">{e.muestra === 'suero' ? 'Muestra de sangre' : 'Muestra de orina'}</p>}
                  </div>
                </div>
              ))}
            </div>
          </div>
          </div>

          <div className="flex flex-col gap-2.5">
            <h2 className="text-[17px] font-extrabold">Así de fácil</h2>
            <div className="grid grid-cols-3 gap-2">
              {['Registra tus datos', 'Elige día y hora', 'Presenta tu folio'].map((t, i) => (
                <div key={t} className="bg-white rounded-[18px] px-3 py-3.5 flex flex-col gap-2">
                  <span className="w-7 h-7 rounded-full bg-[#0B2545] text-white text-[13px] font-extrabold flex items-center justify-center">{i + 1}</span>
                  <p className="text-[13px] lg:text-[15px] font-bold leading-tight">{t}</p>
                </div>
              ))}
            </div>
          </div>

          {opciones.indicaciones.length > 0 && (
            <div className="bg-[#FFF4E5] border border-[#F3D3A1] rounded-[22px] px-[18px] py-4 flex gap-3 text-[#6B4100]">
              <Info className="w-[22px] h-[22px] shrink-0 mt-px" />
              <div className="flex flex-col gap-1">
                <p className="text-[15px] font-bold">Para el día de tu cita</p>
                {opciones.indicaciones.map((i) => <p key={i} className="text-sm leading-normal">{i}</p>)}
              </div>
            </div>
          )}
        </>
      )}

      {paso > 0 && (
        <div className="flex flex-col gap-1.5">
          <span className="text-[13px] font-bold" style={{ color: ACENTO }}>Paso {paso} de {PASOS.length}</span>
          <h1 className="text-[26px] font-extrabold tracking-tight">{PASOS[paso - 1]}</h1>
          {SUBTITULOS[paso - 1] && <p className="text-[15px] leading-normal text-[#4A5B70]">{SUBTITULOS[paso - 1]}</p>}
        </div>
      )}

      {paso === 1 && (
        <div className="bg-white rounded-[22px] p-[18px] lg:p-7 flex flex-col gap-4 lg:grid lg:grid-cols-2 lg:gap-x-5 lg:gap-y-5 lg:items-start">
          <Campo label="Nombre(s)" error={errores.nombre}>
            <input className={entrada} value={f.nombre} onChange={(e) => cambiar('nombre', e.target.value)} autoComplete="given-name" />
          </Campo>
          <div className="grid grid-cols-2 gap-3 items-start">
            <Campo label="Apellido paterno" error={errores.apellido_paterno}>
              <input className={entrada} value={f.apellido_paterno} onChange={(e) => cambiar('apellido_paterno', e.target.value)} autoComplete="family-name" />
            </Campo>
            <Campo label="Ap. materno" opcional>
              <input className={entrada} value={f.apellido_materno} onChange={(e) => cambiar('apellido_materno', e.target.value)} />
            </Campo>
          </div>
          <div className="flex flex-col gap-2">
            <Campo label="CURP" error={errores.curp}>
              <input
                className={`${entrada} font-['JetBrains_Mono',monospace] uppercase tracking-[0.08em]`} maxLength={18} value={f.curp}
                placeholder="18 caracteres"
                style={curp ? { borderColor: '#1E9E61' } : f.curp.length === 18 ? { borderColor: '#B42318' } : undefined}
                onChange={(e) => cambiar('curp', e.target.value.toUpperCase().replace(/[^A-Z0-9Ñ]/g, ''))}
                autoCapitalize="characters" autoCorrect="off" spellCheck="false"
              />
            </Campo>
            {curp && (
              <div className="flex items-center gap-2 px-3 py-2.5 rounded-xl bg-[#E7F6EE] text-[#11633A] text-[13px] font-semibold">
                <Check className="w-[18px] h-[18px] shrink-0" strokeWidth={2.4} />
                {curp.sexo} · nació el {curp.nacimiento.toLocaleDateString('es-MX', { day: '2-digit', month: '2-digit', year: 'numeric' })} · {curp.edad} años
              </div>
            )}
            {!curp && f.curp.length === 18 && !errores.curp && (
              <p className="text-[13px] font-semibold text-[#B42318]">Revisa tu CURP: no coincide con el formato oficial.</p>
            )}
            {curp && fallasCurp.length > 0 && (
              <div className="p-3 rounded-xl bg-[#FFF4E5] border border-[#F3D3A1] text-[#6B4100] space-y-2.5">
                <p className="text-[13px] leading-snug">
                  Esta CURP no corresponde a tu {fallasCurp.join(' ni a tu ')} como lo escribiste. Revisa que sea la
                  tuya y que tu nombre esté escrito como en tu acta de nacimiento.
                </p>
                <button type="button" aria-pressed={f.curp_confirmada} onClick={() => cambiar('curp_confirmada', !f.curp_confirmada)}
                  className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-xl bg-white border-[1.5px] text-left text-sm font-semibold text-[#0B2545]"
                  style={{ borderColor: f.curp_confirmada ? ACENTO : BORDE }}>
                  <span className="w-5 h-5 shrink-0 rounded-md border-2 flex items-center justify-center text-white"
                    style={{ borderColor: f.curp_confirmada ? ACENTO : BORDE, background: f.curp_confirmada ? ACENTO : '#FFFFFF' }}>
                    {f.curp_confirmada && <Check className="w-3.5 h-3.5" strokeWidth={3} />}
                  </span>
                  Ya lo revisé: la CURP es mía y está bien escrita
                </button>
              </div>
            )}
            {!curp && f.curp.length < 18 && (
              <p className="text-[13px] leading-snug text-[#4A5B70]">
                Con tu CURP obtenemos tu fecha de nacimiento y sexo.{' '}
                <a href="https://www.gob.mx/curp/" target="_blank" rel="noreferrer" className="font-bold underline" style={{ color: ACENTO }}>Consultar mi CURP</a>
              </p>
            )}
          </div>
          <Campo label="Teléfono celular" error={errores.telefono}>
            <span className="flex h-[52px] rounded-[14px] border-[1.5px] border-[#D5DEE8] bg-white overflow-hidden focus-within:ring-2 focus-within:ring-[#0F766E]/25 focus-within:border-[#0F766E]">
              <span className="flex items-center px-3 bg-[#F4F7FA] border-r-[1.5px] border-[#D5DEE8] text-[15px] font-bold text-[#4A5B70]">+52</span>
              <input type="tel" inputMode="numeric" placeholder="10 dígitos" value={f.telefono} onChange={(e) => cambiar('telefono', e.target.value)}
                autoComplete="tel-national" className="flex-1 min-w-0 px-3.5 text-base font-medium bg-transparent placeholder:text-[#8A99AB] focus:outline-none" />
            </span>
          </Campo>
          <Campo label="Correo electrónico" opcional error={errores.email}>
            <input className={entrada} type="email" placeholder="tu@correo.com" value={f.email} onChange={(e) => cambiar('email', e.target.value)} autoComplete="email" />
          </Campo>
        </div>
      )}

      {paso === 2 && (
        <div className="bg-white rounded-[22px] p-[18px] lg:p-7 flex flex-col gap-4 lg:grid lg:grid-cols-2 lg:gap-x-5 lg:gap-y-5 lg:items-start lg:[&>label:first-child]:col-span-2">
          <Campo label="Calle, número y colonia" error={errores.domicilio}>
            <textarea className={`${entrada} h-auto py-3.5 leading-snug resize-none`} rows={3}
              value={f.domicilio} onChange={(e) => cambiar('domicilio', e.target.value)} autoComplete="street-address" />
          </Campo>
          <Campo label="Código postal" error={errores.codigo_postal}>
            <input className={`${entrada} !w-[140px] font-['JetBrains_Mono',monospace] tracking-[0.1em]`}
              inputMode="numeric" maxLength={5} placeholder="20000" value={f.codigo_postal}
              onChange={(e) => cambiar('codigo_postal', e.target.value.replace(/\D/g, ''))} autoComplete="postal-code" />
          </Campo>
          <Campo label="Estado donde vives" error={errores.estado_residencia}>
            <select className={`${entrada} px-3.5`} value={f.estado_residencia}
              onChange={(e) => { cambiar('estado_residencia', e.target.value); cambiar('municipio_residencia', '') }}>
              {opciones.estados.map((e) => <option key={e}>{e}</option>)}
            </select>
          </Campo>
          <Campo label="Municipio" error={errores.municipio_residencia}>
            {f.estado_residencia === 'Aguascalientes' ? (
              <select className={`${entrada} px-3.5`} value={f.municipio_residencia} onChange={(e) => cambiar('municipio_residencia', e.target.value)}>
                <option value="">Elige tu municipio</option>
                {MUNICIPIOS_AGS.map((m) => <option key={m}>{m}</option>)}
              </select>
            ) : (
              <input className={entrada} value={f.municipio_residencia} onChange={(e) => cambiar('municipio_residencia', e.target.value)} />
            )}
          </Campo>
        </div>
      )}

      {paso === 3 && (
        <div className="flex flex-col gap-5 lg:grid lg:grid-cols-2 lg:gap-4 lg:items-start">
          <div className="grid grid-cols-2 gap-2.5 -mt-1 lg:mt-0 lg:col-span-2">
            {[['peso', 'Peso', 'kg', '70', 'decimal'], ['estatura', 'Estatura', 'cm', '165', 'numeric']].map(([campo, label, unidad, ph, modo]) => (
              <label key={campo} className="bg-white rounded-[20px] px-4 py-3.5 flex flex-col gap-1 text-[13px] font-bold text-[#4A5B70]">
                {label}
                <span className="flex items-baseline gap-1.5">
                  <input inputMode={modo} placeholder={ph} value={f[campo]}
                    onChange={(e) => cambiar(campo, campo === 'peso' ? e.target.value.replace(',', '.') : e.target.value)}
                    className="w-full min-w-0 p-0 text-[28px] font-extrabold text-[#0B2545] bg-transparent placeholder:text-[#C3CDD8] focus:outline-none" />
                  <span className="text-[15px] font-bold">{unidad}</span>
                </span>
                {errores[campo] && <span className="text-xs font-semibold text-[#B42318]">{errores[campo]}</span>}
              </label>
            ))}
          </div>

          <div className={`${tarjeta} flex flex-col gap-3`}>
            <p className="text-[15px] font-bold">Servicio médico</p>
            <div className="grid grid-cols-4 gap-2">
              {[...opciones.derechohabiencia, 'Otro'].map((o) => (
                <Chip key={o} activo={f.derechohabiencia === o} onClick={() => cambiar('derechohabiencia', o)} className="h-[46px] rounded-[14px] text-sm font-bold">{o}</Chip>
              ))}
            </div>
            {f.derechohabiencia === 'Otro' && (
              <input className={`${entrada} h-12`} placeholder="¿Cuál?" value={f.derechohabiencia_otro} onChange={(e) => cambiar('derechohabiencia_otro', e.target.value)} />
            )}
            <Error>{errores.derechohabiencia}</Error>
          </div>

          <div className={`${tarjeta} flex flex-col gap-3`}>
            <div>
              <p className="text-[15px] font-bold">¿Tomas algún suplemento?</p>
              <p className="mt-0.5 text-[13px] text-[#4A5B70]">Creatina, proteína, etc.</p>
            </div>
            <Segmentado opciones={['No', 'Sí']} valor={f.toma_suplemento} onElegir={(o) => cambiar('toma_suplemento', o)} />
            {f.toma_suplemento === 'Sí' && (
              <Campo label="¿Cuál?">
                <input className={`${entrada} h-12`} placeholder="Ej. creatina" value={f.suplemento} onChange={(e) => cambiar('suplemento', e.target.value)} />
              </Campo>
            )}
            <Error>{errores.suplemento}</Error>
          </div>

          <div className={`${tarjeta} flex flex-col gap-2.5`}>
            <p className="text-[15px] font-bold">¿Qué agua tomas?</p>
            {opciones.tipos_agua.map((o) => {
              const on = f.tipo_agua === o
              return (
                <button key={o} type="button" aria-pressed={on} onClick={() => cambiar('tipo_agua', o)}
                  className="flex items-center gap-3 min-h-14 px-3.5 py-2 rounded-2xl border-[1.5px] text-left text-[15px] font-semibold"
                  style={{ borderColor: on ? ACENTO : BORDE, background: on ? TINTE : '#FFFFFF' }}>
                  <span className="w-9 h-9 shrink-0 rounded-[11px] flex items-center justify-center" style={{ background: TINTE, color: ACENTO }}>
                    <Droplet className="w-[18px] h-[18px]" />
                  </span>
                  <span className="flex-1">{textoAgua(o)}</span>
                  <span className="w-[22px] h-[22px] shrink-0 rounded-full border-2 flex items-center justify-center text-white"
                    style={{ borderColor: on ? ACENTO : BORDE, background: on ? ACENTO : '#FFFFFF' }}>
                    {on && <Check className="w-3 h-3" strokeWidth={3.5} />}
                  </span>
                </button>
              )
            })}
            <Error>{errores.tipo_agua}</Error>
          </div>

          <div className={`${tarjeta} flex flex-col gap-3`}>
            <p className="text-[15px] font-bold">¿Cocinas con agua de la llave?</p>
            <Segmentado opciones={opciones.cocina_agua} valor={f.cocina_agua_llave} onElegir={(o) => cambiar('cocina_agua_llave', o)} />
            <Error>{errores.cocina_agua_llave}</Error>
          </div>

          <div className={`${tarjeta} flex flex-col gap-3 lg:col-span-2`}>
            <div>
              <p className="text-[15px] font-bold">¿Tienes alguno de estos padecimientos?</p>
              <p className="mt-0.5 text-[13px] text-[#4A5B70]">Elige uno o varios</p>
            </div>
            <div className="flex flex-wrap gap-2">
              {opciones.padecimientos.map((o) => {
                const on = f.padecimientos.includes(o)
                return (
                  <Chip key={o} activo={on} onClick={() => alternarPadecimiento(o)} className="flex items-center gap-1.5 min-h-11 px-3.5 py-2 rounded-[22px] text-sm font-semibold text-left">
                    {on && <Check className="w-3.5 h-3.5 shrink-0" strokeWidth={3} />}
                    {o.replace(/(\S)\(/, '$1 (')}
                  </Chip>
                )
              })}
            </div>
            <input aria-label="Otro padecimiento" className={`${entrada} h-12 text-[15px]`} placeholder="Otro padecimiento (opcional)"
              value={f.padecimiento_otro} onChange={(e) => cambiar('padecimiento_otro', e.target.value)} />
            <Error>{errores.padecimientos}</Error>
          </div>
        </div>
      )}

      {paso === 4 && (
        <>
          <SelectorCita dias={disp.dias} fechaSel={f.fecha} horaSel={f.hora} error={errores.fecha}
            telefono={opciones.laboratorio.telefono}
            onElegir={(fecha, hora) => { setF((x) => ({ ...x, fecha, hora })); setErrores((e) => ({ ...e, fecha: undefined })) }} />
        </>
      )}

      {paso === 5 && (
        <>
          <div className="flex flex-col gap-5 lg:grid lg:grid-cols-2 lg:gap-4 lg:items-start">
          <div className="bg-white rounded-[22px] overflow-hidden">
            <div className="px-[18px] py-4 flex items-start gap-3">
              <div className="flex-1 min-w-0">
                <p className="text-[17px] font-extrabold">{[f.nombre, f.apellido_paterno, f.apellido_materno].filter(Boolean).join(' ')}</p>
                <p className="mt-1 text-sm font-['JetBrains_Mono',monospace] text-[#4A5B70]">{curp?.curp}</p>
                <p className="mt-0.5 text-sm text-[#4A5B70]">Tel. {telefonoBonito(f.telefono)}</p>
              </div>
              <button type="button" onClick={() => setPaso(1)} className="min-h-11 px-3 text-sm font-bold" style={{ color: ACENTO }}>Editar</button>
            </div>
            <div className="h-px bg-[#E6ECF2] mx-[18px]" />
            <div className="px-[18px] py-4 flex items-center gap-3" style={{ background: TINTE }}>
              <div className="w-11 h-11 shrink-0 rounded-[14px] text-white flex items-center justify-center" style={{ background: ACENTO }}>
                <CalendarDays className="w-[22px] h-[22px]" />
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-[15px] font-extrabold">{f.fecha ? fechaLarga(f.fecha) : 'Sin día elegido'}</p>
                {f.hora && <p className="mt-0.5 text-sm font-semibold text-[#2C3E55]">A las {f.hora} h</p>}
                {sedeElegida && <p className="mt-0.5 text-sm text-[#2C3E55]">{sedeElegida.nombre}</p>}
              </div>
              <button type="button" onClick={() => setPaso(4)} className="min-h-11 px-3 text-sm font-bold" style={{ color: ACENTO }}>Cambiar</button>
            </div>
          </div>

          <div className="bg-white rounded-[22px] px-4 py-1.5">
            <Interruptor activo={f.whatsapp} onClick={() => cambiar('whatsapp', !f.whatsapp)}>
              Acepto recibir por WhatsApp el recordatorio de mi cita
            </Interruptor>
            <Interruptor activo={f.entrega_resultados} onClick={() => cambiar('entrega_resultados', !f.entrega_resultados)}>
              Acepto que me entreguen mis resultados por medios electrónicos
            </Interruptor>
            {f.email.trim() && (
              <Interruptor activo={f.email_consent} onClick={() => cambiar('email_consent', !f.email_consent)}>
                Acepto recibir información por correo electrónico
              </Interruptor>
            )}
            <Interruptor activo={f.acepta_aviso} onClick={() => cambiar('acepta_aviso', !f.acepta_aviso)} linea={false}>
              Acepto que el laboratorio trate mis datos personales y de salud para realizar mis estudios y entregar mis
              resultados, conforme al{' '}
              {opciones.aviso_privacidad_url ? (
                <a href={opciones.aviso_privacidad_url} target="_blank" rel="noreferrer" className="underline" style={{ color: ACENTO }}
                  onClick={(e) => e.stopPropagation()}>aviso de privacidad</a>
              ) : 'aviso de privacidad'}
            </Interruptor>
          </div>
          </div>
          <Error>{errores.acepta_aviso}</Error>
          {errorEnvio && (
            <div className="p-4 rounded-[18px] bg-red-50 border border-red-200 text-red-800 flex gap-2 text-sm">
              <AlertTriangle className="w-5 h-5 shrink-0" /> <span>{errorEnvio}</span>
            </div>
          )}
        </>
      )}
    </Pantalla>
  )
}

export function BotonPrincipal({ onClick, children, deshabilitado = false, gris = false }) {
  return (
    <button type="button" onClick={onClick} disabled={deshabilitado}
      className="flex-1 lg:flex-none lg:min-w-[260px] lg:px-8 h-14 rounded-2xl text-base font-bold flex items-center justify-center gap-2 disabled:opacity-70 hover:brightness-110 transition"
      style={{ background: gris ? BORDE : ACENTO, color: gris ? '#4A5B70' : '#FFFFFF' }}>
      {children}
      <ArrowRight className="w-5 h-5" strokeWidth={2.4} />
    </button>
  )
}

export function Pantalla({ children, atras = null, extra = null, progreso = null, pie = null, pasos = PASOS, subtitulo = 'INAER · Registro de estudios', completo = false }) {
  const sinBarra = !atras && progreso == null
  return (
    <div className="min-h-dvh bg-[#EEF3F8] print:bg-white lg:flex text-[#0B2545] font-['Plus_Jakarta_Sans',system-ui,sans-serif]">
      <PanelLateral pasos={pasos} progreso={progreso} subtitulo={subtitulo} completo={completo} />
      <div className="min-h-dvh w-full max-w-md lg:max-w-3xl mx-auto flex flex-col lg:flex-1 lg:min-w-0">
        <header className={`sticky top-0 z-10 bg-[#EEF3F8] print:hidden ${sinBarra ? 'lg:hidden' : ''}`}>
          <div className="flex items-center gap-3 px-5 lg:px-10 pt-[18px] lg:pt-8 pb-3">
            {atras ? (
              <button type="button" aria-label="Regresar al paso anterior" onClick={atras}
                className="w-11 h-11 shrink-0 rounded-[14px] border-[1.5px] border-[#D5DEE8] bg-white flex items-center justify-center hover:border-[#0F766E] transition-colors">
                <ChevronLeft className="w-5 h-5" strokeWidth={2.2} />
              </button>
            ) : (
              <div className="w-11 h-11 shrink-0 rounded-[14px] bg-[#0B2545] flex items-center justify-center lg:hidden"><Rinones /></div>
            )}
            <div className="flex-1 min-w-0 lg:hidden">
              <p className="text-[15px] font-bold leading-tight">Laboratorio de función renal</p>
              <p className="mt-0.5 text-xs font-medium text-[#4A5B70]">{subtitulo}</p>
            </div>
            {progreso != null && (
              <div className="hidden lg:flex flex-1 gap-1.5" aria-hidden="true">
                {pasos.map((p, i) => <div key={p} className="flex-1 h-1.5 rounded-full transition-colors" style={{ background: i < progreso ? ACENTO : BORDE }} />)}
              </div>
            )}
            {extra && <div className="lg:hidden">{extra}</div>}
          </div>
          {progreso != null && (
            <div className="flex gap-1.5 px-5 pb-1.5 lg:hidden">
              {pasos.map((p, i) => <div key={p} className="flex-1 h-1.5 rounded-full" style={{ background: i < progreso ? ACENTO : BORDE }} />)}
            </div>
          )}
        </header>
        <main className={`flex-1 lg:flex-none px-5 lg:px-10 pt-3 pb-7 lg:pb-10 flex flex-col gap-5 ${sinBarra ? 'lg:pt-10' : ''}`}>{children}</main>
        {pie && (
          <footer className="sticky bottom-0 px-5 lg:px-10 pt-3 pb-[max(26px,env(safe-area-inset-bottom))] lg:pb-8 bg-white lg:bg-[#EEF3F8] border-t border-[#E1E8F0] lg:border-0 flex gap-2.5 lg:justify-end print:hidden">
            {pie}
          </footer>
        )}
      </div>
    </div>
  )
}

// Solo en escritorio (lg): marca, nombre del trámite y los pasos con su avance
function PanelLateral({ pasos, progreso, subtitulo, completo }) {
  const tramite = subtitulo.split('·')[1]?.trim() || 'Registro de estudios'
  const actual = completo ? pasos.length : progreso == null ? -1 : progreso - 1
  return (
    <aside className="hidden lg:flex sticky top-0 h-dvh w-[380px] xl:w-[440px] shrink-0 flex-col justify-between overflow-hidden bg-[#0B2545] text-white px-10 xl:px-12 py-10 print:hidden">
      <div aria-hidden="true" className="absolute -right-24 -top-24 w-[300px] h-[300px] rounded-full opacity-45" style={{ background: ACENTO }} />
      <div aria-hidden="true" className="absolute -left-10 -bottom-12 w-40 h-40 rounded-full bg-[#E8664F] opacity-90" />

      <div className="relative flex items-center gap-3">
        <div className="w-12 h-12 shrink-0 rounded-[15px] bg-white/10 flex items-center justify-center"><Rinones size={26} /></div>
        <div className="min-w-0">
          <p className="text-base font-bold leading-tight">Laboratorio de función renal</p>
          <p className="mt-0.5 text-[13px] font-medium text-white/70">INAER · Aguascalientes</p>
        </div>
      </div>

      <div className="relative flex flex-col gap-8">
        <div className="flex flex-col gap-3">
          <span className="self-start px-3 py-1.5 rounded-full bg-white/15 text-xs font-bold tracking-wider uppercase">{tramite}</span>
          <p className="text-[34px] xl:text-[38px] leading-[1.1] font-extrabold tracking-tight">{completo ? '¡Cita registrada!' : 'Agenda tu cita'}</p>
        </div>
        <ol className="flex flex-col">
          {pasos.map((p, i) => {
            const hecho = i < actual
            const ahora = i === actual
            return (
              <li key={p} className="flex items-stretch gap-4" aria-current={ahora ? 'step' : undefined}>
                <div className="flex flex-col items-center">
                  <span className={`w-9 h-9 shrink-0 rounded-full flex items-center justify-center text-sm font-extrabold transition-colors ${
                    ahora ? 'bg-white text-[#0B2545]' : hecho ? 'text-white' : 'border-2 border-white/30 text-white/70'}`}
                    style={hecho ? { background: ACENTO } : undefined}>
                    {hecho ? <Check className="w-[18px] h-[18px]" strokeWidth={3} /> : i + 1}
                  </span>
                  {i < pasos.length - 1 && <span className={`w-0.5 flex-1 min-h-4 my-1 rounded-full ${hecho ? '' : 'bg-white/20'}`} style={hecho ? { background: ACENTO } : undefined} />}
                </div>
                <p className={`pt-1.5 pb-5 text-[15px] leading-snug ${ahora ? 'font-extrabold text-white' : hecho ? 'font-semibold text-white/85' : 'font-semibold text-white/65'}`}>{p}</p>
              </li>
            )
          })}
        </ol>
      </div>

      <p className="relative text-[13px] leading-snug text-white/70 max-w-[260px]">Instituto de Atención Integral de Enfermedades Renales</p>
    </aside>
  )
}

// Tira de días + horas agrupadas en mañana/tarde + resumen de lo elegido
export function SelectorCita({ dias, fechaSel, horaSel, onElegir, error, telefono, vacio }) {
  const horariosRef = useRef(null)
  const diaElegido = dias.find((d) => d.fecha === fechaSel)
  const gruposHoras = !diaElegido ? [] : [
    ['Mañana', diaElegido.horarios.filter((h) => Number(h.slice(0, 2)) < 12)],
    ['Tarde', diaElegido.horarios.filter((h) => Number(h.slice(0, 2)) >= 12)]]
  return (
    <>
      {dias.length === 0 ? (
        <p className="p-4 rounded-[20px] bg-[#FFF4E5] border border-[#F3D3A1] text-[#6B4100]">
          {vacio || `Por ahora no hay lugares disponibles. Llama al laboratorio: ${telefono}.`}
        </p>
      ) : (
        <div className="flex flex-col gap-2.5">
          <div className="flex items-baseline justify-between">
            <p className="text-[15px] font-bold">Día</p>
            <p className="text-[13px] font-semibold text-[#4A5B70]">{mesAnio(fechaSel || dias[0].fecha)}</p>
          </div>
          <div className="flex gap-2.5 overflow-x-auto -mx-5 px-5 pt-0.5 pb-1.5 [scrollbar-width:none] lg:mx-0 lg:px-0 lg:flex-wrap lg:overflow-visible">
            {dias.map((d) => {
              const on = fechaSel === d.fecha
              return (
                <button key={d.fecha} type="button" aria-pressed={on} aria-label={fechaLarga(d.fecha)}
                  onClick={() => {
                    onElegir(d.fecha, d.horarios.length === 1 ? d.horarios[0] : '')
                    setTimeout(() => horariosRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 50)
                  }}
                  className="shrink-0 w-[66px] h-[88px] lg:w-[74px] rounded-[20px] border-[1.5px] flex flex-col items-center justify-center gap-0.5 hover:border-[#0F766E] transition-colors"
                  style={{ background: on ? TINTA : '#FFFFFF', color: on ? '#FFFFFF' : TINTA, borderColor: on ? TINTA : BORDE }}>
                  <span className="text-xs font-bold tracking-wider">{diaCorto(d.fecha)}</span>
                  <span className="text-[26px] font-extrabold leading-tight">{fecha(d.fecha).getDate()}</span>
                  <span className="text-xs font-semibold">{mesCorto(d.fecha)}</span>
                </button>
              )
            })}
          </div>
        </div>
      )}

      {diaElegido && diaElegido.horarios.length > 0 && (
        <div ref={horariosRef} className={`${tarjeta} flex flex-col gap-3`}>
          <p className="text-[15px] font-bold">Hora</p>
          {gruposHoras.filter(([, l]) => l.length).map(([t, lista]) => (
            <div key={t} className="flex flex-col gap-2.5">
              <p className="text-xs font-bold tracking-wider uppercase text-[#4A5B70]">{t}</p>
              <div className="grid grid-cols-3 lg:grid-cols-5 gap-2">
                {lista.map((h) => (
                  <Chip key={h} activo={horaSel === h} onClick={() => onElegir(fechaSel, h)}
                    className="h-12 rounded-[14px] text-[15px] font-bold">{h}</Chip>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      <Error>{error}</Error>

      {dias.length > 0 && (
        <div className="flex items-center gap-3 px-4 py-3.5 rounded-[18px] bg-[#0B2545] text-white">
          <CalendarDays className="w-[22px] h-[22px] shrink-0" />
          <p className="text-sm font-semibold leading-snug">
            {fechaSel
              ? `${fechaLarga(fechaSel)}${horaSel ? ` · ${horaSel} h` : diaElegido?.horarios.length ? ' · elige un horario' : ''}`
              : 'Elige un día para ver los horarios'}
          </p>
        </div>
      )}
    </>
  )
}

export function Comprobante({ c }) {
  return (
    <Pantalla completo pie={<BotonPrincipal onClick={() => window.print()}>Guardar o imprimir</BotonPrincipal>}>
      <div className="flex flex-col items-center gap-2 pt-1 text-center">
        <div className="w-[72px] h-[72px] rounded-full bg-[#1E9E61] text-white flex items-center justify-center shadow-[0_0_0_10px_#D7F0E3] print:shadow-none">
          <Check className="w-9 h-9" strokeWidth={3} />
        </div>
        <h1 className="mt-2.5 text-[26px] font-extrabold tracking-tight">¡Listo, {c.nombre.split(' ')[0]}!</h1>
        <p className="text-[15px] leading-normal text-[#4A5B70]">
          Tu cita quedó registrada.
        </p>
      </div>

      <div className="flex flex-col gap-5 lg:grid lg:grid-cols-2 lg:gap-4 lg:items-start">
      <div className="bg-white rounded-3xl overflow-hidden shadow-[0_8px_24px_rgba(11,37,69,0.08)] print:shadow-none print:border print:border-slate-300">
        <div className="p-[18px] bg-[#0B2545] text-white flex items-center justify-between gap-3 print:bg-white print:text-[#0B2545]">
          <div>
            <p className="text-xs font-bold tracking-wider uppercase text-white/70 print:text-slate-500">Tu cita</p>
            <p className="mt-1 text-base font-bold">{fechaLarga(c.fecha)}</p>
            {c.fecha_consulta && <p className="mt-0.5 text-xs font-semibold text-white/70 print:text-slate-500">Tu consulta: {fechaLarga(c.fecha_consulta)}</p>}
          </div>
          {c.hora && <p className="text-[34px] font-extrabold tracking-tight">{c.hora}</p>}
        </div>
        <div className="relative mx-[18px] border-t-2 border-dashed border-[#D5DEE8]">
          <span className="absolute -left-[30px] -top-[11px] w-5 h-5 rounded-full bg-[#EEF3F8] print:hidden" />
          <span className="absolute -right-[30px] -top-[11px] w-5 h-5 rounded-full bg-[#EEF3F8] print:hidden" />
        </div>
        <div className="px-[18px] pt-4 pb-[18px] flex flex-col items-center gap-2">
          <p className="text-[13px] font-semibold text-[#4A5B70]">Muestra este folio en recepción</p>
          <div className="flex justify-center [&_svg]:max-w-full" dangerouslySetInnerHTML={{ __html: c.codigo_barras_svg }} />
          <p className="font-['JetBrains_Mono',monospace] text-2xl font-bold tracking-[0.2em]">{c.folio}</p>
        </div>
      </div>

      <div className="flex flex-col gap-5 lg:gap-4">
      {c.indicaciones.length > 0 && (
        <div className="bg-[#FFF4E5] border border-[#F3D3A1] rounded-[20px] px-4 py-3.5 text-[#6B4100]">
          <p className="mb-1.5 text-[15px] font-bold">Para tu cita</p>
          {c.indicaciones.map((i) => <p key={i} className="text-sm leading-normal">• {i}</p>)}
        </div>
      )}

      {c.sede && <TarjetaSede sede={c.sede} />}

      <div className="bg-white rounded-[20px] px-4 py-3.5 flex flex-col gap-3 text-sm leading-snug">
        <p className="text-[#4A5B70]"><span className="font-semibold text-[#0B2545]">Estudios:</span> {c.estudios.join(', ')}</p>
        {!c.sede && <div className="flex gap-2.5"><MapPin className="w-[18px] h-[18px] shrink-0 mt-px" style={{ color: ACENTO }} /><span>{c.laboratorio.direccion}</span></div>}
        <div className="flex gap-2.5 items-center">
          <Phone className="w-[18px] h-[18px] shrink-0" style={{ color: ACENTO }} />
          <a href={`tel:${c.laboratorio.telefono.replace(/\D/g, '')}`} className="font-bold" style={{ color: ACENTO }}>{c.laboratorio.telefono}</a>
        </div>
      </div>
      </div>
      </div>
      <p className="text-xs text-[#4A5B70] text-center print:hidden">Toma una captura de pantalla de esta página o imprímela.</p>
    </Pantalla>
  )
}
