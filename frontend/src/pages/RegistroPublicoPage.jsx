import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router'
import { AlertTriangle, CalendarCheck, Check, ChevronLeft, ChevronRight, FlaskConical, Loader2, Printer } from 'lucide-react'
import { enviarRegistro, getDisponibilidadRegistro, getOpcionesRegistro } from '../api/client.js'

// Autorregistro público (sin sesión), pensado para celular. Reemplaza al Google Form "2025 Formulario Tamizaje
// CHMH": mismas preguntas y opciones, pero la fecha de nacimiento, el sexo y la edad salen de la CURP, los números
// se validan y la persona elige su cita. Al final recibe un folio con código de barras para recepción.

const CURP_RE = /^[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]\d$/
const CURP_VALORES = '0123456789ABCDEFGHIJKLMNÑOPQRSTUVWXYZ'
const PASOS = ['Tus datos', 'Domicilio', 'Salud', 'Tu cita', 'Confirmar']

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

const VACIO = {
  nombre: '', apellido_paterno: '', apellido_materno: '', curp: '', telefono: '', email: '',
  domicilio: '', codigo_postal: '', estado_residencia: 'Aguascalientes', municipio_residencia: '',
  peso: '', estatura: '', derechohabiencia: '', derechohabiencia_otro: '', toma_suplemento: '', suplemento: '',
  tipo_agua: '', cocina_agua_llave: '', padecimientos: [], padecimiento_otro: '',
  fecha: '', hora: '', whatsapp: true, email_consent: false, entrega_resultados: true, acepta_aviso: false,
  curp_confirmada: false, sitio_web: '',
}

const entrada = 'w-full px-4 py-3 text-base bg-white border border-slate-300 rounded-xl focus:outline-none focus:ring-2 focus:ring-teal-500/30 focus:border-teal-600'

function Campo({ label, ayuda, error, children }) {
  return (
    <div>
      <label className="block text-sm font-semibold text-slate-700 mb-1.5">{label}</label>
      {children}
      {ayuda && !error && <p className="text-xs text-slate-500 mt-1">{ayuda}</p>}
      {error && <p className="text-sm text-red-600 mt-1">{error}</p>}
    </div>
  )
}

function Opcion({ tipo = 'radio', marcada, onClick, children }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`w-full flex items-center gap-3 px-4 py-3 rounded-xl border text-left text-base transition ${
        marcada ? 'border-teal-600 bg-teal-50 text-teal-900' : 'border-slate-300 bg-white text-slate-700'
      }`}
    >
      <span className={`flex items-center justify-center w-5 h-5 shrink-0 border-2 ${tipo === 'radio' ? 'rounded-full' : 'rounded-md'} ${
        marcada ? 'border-teal-600 bg-teal-600 text-white' : 'border-slate-300'
      }`}>
        {marcada && <Check className="w-3.5 h-3.5" />}
      </span>
      {children}
    </button>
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
    document.title = 'Registro para estudios de laboratorio'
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
        <div className="bg-white rounded-3xl shadow-sm border border-slate-200 p-6 space-y-5 print:shadow-none print:border-0">
          <div className="text-center space-y-2">
            <div className="mx-auto w-14 h-14 rounded-full bg-emerald-100 flex items-center justify-center">
              <CalendarCheck className="w-7 h-7 text-emerald-700" />
            </div>
            <h1 className="text-2xl font-bold text-slate-800">¡Listo, {c.nombre.split(' ')[0]}!</h1>
            <p className="text-slate-600">Tu cita quedó registrada.</p>
          </div>
          <div className="rounded-2xl bg-teal-50 border border-teal-100 p-4 text-center">
            <p className="text-lg font-bold text-teal-900">{fechaLarga(c.fecha)}</p>
            {c.hora && <p className="text-3xl font-extrabold text-teal-800">{c.hora} h</p>}
          </div>
          <div className="text-center space-y-1">
            <p className="text-sm text-slate-500">Muestra este folio en recepción</p>
            <div className="flex justify-center [&_svg]:max-w-full" dangerouslySetInnerHTML={{ __html: c.codigo_barras_svg }} />
            <p className="text-3xl font-mono font-bold tracking-[0.2em] text-slate-800">{c.folio}</p>
          </div>
          {c.indicaciones.length > 0 && (
            <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4">
              <p className="font-semibold text-amber-900 mb-1">Para tu cita</p>
              <ul className="list-disc pl-5 text-amber-900 space-y-1">
                {c.indicaciones.map((i) => <li key={i}>{i}</li>)}
              </ul>
            </div>
          )}
          <div className="text-sm text-slate-600 space-y-1">
            <p><span className="font-semibold">Estudios:</span> {c.estudios.join(', ')}</p>
            <p><span className="font-semibold">Lugar:</span> {c.laboratorio.direccion}</p>
            <p><span className="font-semibold">Teléfono:</span> {c.laboratorio.telefono}</p>
          </div>
          <p className="text-xs text-slate-500 text-center">Toma una captura de pantalla de esta página o imprímela.</p>
          <button onClick={() => window.print()} className="w-full py-3 rounded-xl border border-slate-300 text-slate-700 font-semibold flex items-center justify-center gap-2 print:hidden">
            <Printer className="w-5 h-5" /> Imprimir o guardar
          </button>
        </div>
      </Pantalla>
    )
  }

  if (fallaCarga) {
    return (
      <Pantalla>
        <div className="bg-white rounded-3xl border border-slate-200 p-6 text-center space-y-3">
          <AlertTriangle className="w-8 h-8 text-amber-500 mx-auto" />
          <p className="text-slate-700">No pudimos cargar el formulario. Revisa tu conexión y vuelve a intentar.</p>
          <button onClick={() => window.location.reload()} className="px-5 py-3 rounded-xl bg-teal-700 text-white font-semibold">Reintentar</button>
        </div>
      </Pantalla>
    )
  }

  if (!opciones || !disp) {
    return <Pantalla><div className="flex justify-center py-20"><Loader2 className="w-8 h-8 text-teal-600 animate-spin" /></div></Pantalla>
  }

  const diaElegido = disp.dias.find((d) => d.fecha === f.fecha)

  return (
    <Pantalla>
      <div className="space-y-2">
        <p className="text-sm text-slate-500">Paso {paso + 1} de {PASOS.length}</p>
        <div className="flex gap-1.5">
          {PASOS.map((p, i) => <div key={p} className={`h-1.5 flex-1 rounded-full ${i <= paso ? 'bg-teal-600' : 'bg-slate-200'}`} />)}
        </div>
        <h1 className="text-2xl font-bold text-slate-800">{PASOS[paso]}</h1>
      </div>

      <div className="bg-white rounded-3xl shadow-sm border border-slate-200 p-5 space-y-5">
        {/* Campo trampa para bots: invisible para personas */}
        <input
          type="text" tabIndex={-1} autoComplete="off" aria-hidden="true" value={f.sitio_web}
          onChange={(e) => cambiar('sitio_web', e.target.value)}
          className="absolute -left-[9999px] w-px h-px opacity-0" name="sitio_web"
        />

        {paso === 0 && (
          <>
            <p className="text-slate-600">
              Para tus estudios de función renal necesitamos algunos datos. Te toma unos 5 minutos.
            </p>
            <Campo label="Nombre(s)" error={errores.nombre}>
              <input className={entrada} value={f.nombre} onChange={(e) => cambiar('nombre', e.target.value)} autoComplete="given-name" />
            </Campo>
            <Campo label="Apellido paterno" error={errores.apellido_paterno}>
              <input className={entrada} value={f.apellido_paterno} onChange={(e) => cambiar('apellido_paterno', e.target.value)} autoComplete="family-name" />
            </Campo>
            <Campo label="Apellido materno" ayuda="Si no tienes, déjalo vacío">
              <input className={entrada} value={f.apellido_materno} onChange={(e) => cambiar('apellido_materno', e.target.value)} />
            </Campo>
            <Campo label="CURP" error={errores.curp} ayuda={!curp ? 'Con tu CURP obtenemos tu fecha de nacimiento y sexo' : null}>
              <input
                className={`${entrada} font-mono uppercase tracking-wider`} maxLength={18} value={f.curp}
                onChange={(e) => cambiar('curp', e.target.value.toUpperCase().replace(/[^A-Z0-9Ñ]/g, ''))}
                autoCapitalize="characters" autoCorrect="off" spellCheck="false"
              />
              {curp && fallasCurp.length > 0 && (
                <div className="mt-2 p-3 rounded-xl bg-amber-50 border border-amber-200 space-y-2">
                  <p className="text-sm text-amber-900">
                    Esta CURP no corresponde a tu {fallasCurp.join(' ni a tu ')} como lo escribiste. Revisa que sea la
                    tuya y que tu nombre esté escrito como en tu acta de nacimiento.
                  </p>
                  <Opcion tipo="checkbox" marcada={f.curp_confirmada} onClick={() => cambiar('curp_confirmada', !f.curp_confirmada)}>
                    Ya lo revisé: la CURP es mía y está bien escrita
                  </Opcion>
                </div>
              )}
              {curp && (
                <p className="mt-2 text-sm text-emerald-700 flex items-center gap-1.5">
                  <Check className="w-4 h-4" />
                  {curp.sexo}, nacimiento {curp.nacimiento.toLocaleDateString('es-MX')} ({curp.edad} años)
                </p>
              )}
            </Campo>
            <Campo label="Teléfono celular" error={errores.telefono} ayuda="10 dígitos">
              <input className={entrada} type="tel" inputMode="numeric" value={f.telefono} onChange={(e) => cambiar('telefono', e.target.value)} autoComplete="tel-national" />
            </Campo>
            <Campo label="Correo electrónico (opcional)" error={errores.email}>
              <input className={entrada} type="email" value={f.email} onChange={(e) => cambiar('email', e.target.value)} autoComplete="email" />
            </Campo>
          </>
        )}

        {paso === 1 && (
          <>
            <Campo label="Calle, número y colonia" error={errores.domicilio}>
              <textarea className={entrada} rows={2} value={f.domicilio} onChange={(e) => cambiar('domicilio', e.target.value)} autoComplete="street-address" />
            </Campo>
            <Campo label="Código postal" error={errores.codigo_postal}>
              <input className={entrada} inputMode="numeric" maxLength={5} value={f.codigo_postal} onChange={(e) => cambiar('codigo_postal', e.target.value.replace(/\D/g, ''))} autoComplete="postal-code" />
            </Campo>
            <Campo label="Estado donde vives" error={errores.estado_residencia}>
              <select className={entrada} value={f.estado_residencia} onChange={(e) => cambiar('estado_residencia', e.target.value)}>
                {opciones.estados.map((e) => <option key={e}>{e}</option>)}
              </select>
            </Campo>
            <Campo label="Municipio" error={errores.municipio_residencia}>
              <input className={entrada} value={f.municipio_residencia} onChange={(e) => cambiar('municipio_residencia', e.target.value)} />
            </Campo>
          </>
        )}

        {paso === 2 && (
          <>
            <div className="grid grid-cols-2 gap-3">
              <Campo label="Peso (kg)" error={errores.peso}>
                <input className={entrada} inputMode="decimal" value={f.peso} onChange={(e) => cambiar('peso', e.target.value.replace(',', '.'))} placeholder="70" />
              </Campo>
              <Campo label="Estatura (cm)" error={errores.estatura}>
                <input className={entrada} inputMode="numeric" value={f.estatura} onChange={(e) => cambiar('estatura', e.target.value)} placeholder="165" />
              </Campo>
            </div>
            <Campo label="Servicio médico (derechohabiencia)" error={errores.derechohabiencia}>
              <div className="space-y-2">
                {[...opciones.derechohabiencia, 'Otro'].map((o) => (
                  <Opcion key={o} marcada={f.derechohabiencia === o} onClick={() => cambiar('derechohabiencia', o)}>{o}</Opcion>
                ))}
                {f.derechohabiencia === 'Otro' && (
                  <input className={entrada} placeholder="¿Cuál?" value={f.derechohabiencia_otro} onChange={(e) => cambiar('derechohabiencia_otro', e.target.value)} />
                )}
              </div>
            </Campo>
            <Campo label="¿Tomas algún suplemento? (creatina, proteína, etc.)" error={errores.suplemento}>
              <div className="grid grid-cols-2 gap-2">
                {['No', 'Sí'].map((o) => <Opcion key={o} marcada={f.toma_suplemento === o} onClick={() => cambiar('toma_suplemento', o)}>{o}</Opcion>)}
              </div>
              {f.toma_suplemento === 'Sí' && (
                <input className={`${entrada} mt-2`} placeholder="¿Cuál?" value={f.suplemento} onChange={(e) => cambiar('suplemento', e.target.value)} />
              )}
            </Campo>
            <Campo label="¿Qué tipo de agua tomas?" error={errores.tipo_agua}>
              <div className="space-y-2">
                {opciones.tipos_agua.map((o) => (
                  <Opcion key={o} marcada={f.tipo_agua === o} onClick={() => cambiar('tipo_agua', o)}>
                    <span className="first-letter:uppercase">{o.replace('rellanada', 'rellenada (garrafón)').replace(/\.$/, '')}</span>
                  </Opcion>
                ))}
              </div>
            </Campo>
            <Campo label="¿Cocinas con agua de la llave?" error={errores.cocina_agua_llave}>
              <div className="grid grid-cols-2 gap-2">
                {opciones.cocina_agua.map((o) => <Opcion key={o} marcada={f.cocina_agua_llave === o} onClick={() => cambiar('cocina_agua_llave', o)}>{o}</Opcion>)}
              </div>
            </Campo>
            <Campo label="Padecimientos (elige uno o varios)" error={errores.padecimientos}>
              <div className="space-y-2">
                {opciones.padecimientos.map((o) => (
                  <Opcion key={o} tipo="checkbox" marcada={f.padecimientos.includes(o)} onClick={() => { alternarPadecimiento(o); setErrores((e) => ({ ...e, padecimientos: undefined })) }}>
                    {o}
                  </Opcion>
                ))}
                <input className={entrada} placeholder="Otro padecimiento (opcional)" value={f.padecimiento_otro} onChange={(e) => cambiar('padecimiento_otro', e.target.value)} />
              </div>
            </Campo>
          </>
        )}

        {paso === 3 && (
          <>
            <p className="text-slate-600">
              Elige el día de tu toma de muestra. Las fechas empiezan a partir del <span className="font-semibold">{fechaLarga(disp.primer_dia).toLowerCase()}</span>.
            </p>
            {errores.fecha && <p className="text-sm text-red-600">{errores.fecha}</p>}
            {disp.dias.length === 0 ? (
              <p className="p-4 rounded-xl bg-amber-50 text-amber-900">
                Por ahora no hay lugares disponibles. Llama al laboratorio: {opciones.laboratorio.telefono}.
              </p>
            ) : (
              <div className="grid grid-cols-2 gap-2">
                {disp.dias.map((d) => (
                  <button
                    key={d.fecha} type="button"
                    onClick={() => {
                      cambiar('fecha', d.fecha)
                      setF((x) => ({ ...x, fecha: d.fecha, hora: d.horarios.length === 1 ? d.horarios[0] : '' }))
                      setTimeout(() => document.getElementById('horarios')?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 50)
                    }}
                    className={`px-3 py-3 rounded-xl border text-left ${f.fecha === d.fecha ? 'border-teal-600 bg-teal-50 text-teal-900 font-semibold' : 'border-slate-300 bg-white text-slate-700'}`}
                  >
                    {fechaLarga(d.fecha)}
                  </button>
                ))}
              </div>
            )}
            {diaElegido && diaElegido.horarios.length > 0 && (
              <div id="horarios">
                <p className="text-sm font-semibold text-slate-700 mb-2">Horario</p>
                <div className="grid grid-cols-3 gap-2">
                  {diaElegido.horarios.map((h) => (
                    <button key={h} type="button" onClick={() => cambiar('hora', h)}
                      className={`py-3 rounded-xl border text-base ${f.hora === h ? 'border-teal-600 bg-teal-600 text-white font-semibold' : 'border-slate-300 bg-white text-slate-700'}`}>
                      {h}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </>
        )}

        {paso === 4 && (
          <>
            <div className="rounded-2xl bg-slate-50 p-4 space-y-1 text-slate-700">
              <p className="font-semibold text-slate-800">{[f.nombre, f.apellido_paterno, f.apellido_materno].filter(Boolean).join(' ')}</p>
              <p className="text-sm font-mono">{curp?.curp}</p>
              <p className="text-sm">Tel. {f.telefono}</p>
              <p className="text-sm font-semibold text-teal-800 pt-1">
                Cita: {f.fecha && fechaLarga(f.fecha).toLowerCase()}{f.hora ? `, ${f.hora} h` : ''}
              </p>
            </div>
            <div className="space-y-2">
              <Opcion tipo="checkbox" marcada={f.whatsapp} onClick={() => cambiar('whatsapp', !f.whatsapp)}>
                Acepto recibir por WhatsApp el recordatorio de mi cita
              </Opcion>
              <Opcion tipo="checkbox" marcada={f.entrega_resultados} onClick={() => cambiar('entrega_resultados', !f.entrega_resultados)}>
                Acepto que me entreguen mis resultados por medios electrónicos
              </Opcion>
              {f.email.trim() && (
                <Opcion tipo="checkbox" marcada={f.email_consent} onClick={() => cambiar('email_consent', !f.email_consent)}>
                  Acepto recibir información por correo electrónico
                </Opcion>
              )}
              <Opcion tipo="checkbox" marcada={f.acepta_aviso} onClick={() => cambiar('acepta_aviso', !f.acepta_aviso)}>
                <span>
                  Acepto que el laboratorio trate mis datos personales y de salud para realizar mis estudios y entregar mis
                  resultados, conforme al{' '}
                  {opciones.aviso_privacidad_url ? (
                    <a href={opciones.aviso_privacidad_url} target="_blank" rel="noreferrer" className="underline text-teal-700" onClick={(e) => e.stopPropagation()}>aviso de privacidad</a>
                  ) : 'aviso de privacidad'}.
                </span>
              </Opcion>
              {errores.acepta_aviso && <p className="text-sm text-red-600">{errores.acepta_aviso}</p>}
            </div>
            {errorEnvio && (
              <div className="p-4 rounded-xl bg-red-50 border border-red-200 text-red-800 flex gap-2">
                <AlertTriangle className="w-5 h-5 shrink-0" /> <span>{errorEnvio}</span>
              </div>
            )}
          </>
        )}
      </div>

      <div className="flex gap-3">
        {paso > 0 && (
          <button type="button" onClick={() => setPaso((p) => p - 1)} className="px-5 py-3.5 rounded-xl border border-slate-300 bg-white text-slate-700 font-semibold flex items-center gap-1">
            <ChevronLeft className="w-5 h-5" /> Atrás
          </button>
        )}
        {paso < PASOS.length - 1 ? (
          <button type="button" onClick={siguiente} className="flex-1 py-3.5 rounded-xl bg-teal-700 text-white font-semibold flex items-center justify-center gap-1">
            Continuar <ChevronRight className="w-5 h-5" />
          </button>
        ) : (
          <button type="button" disabled={enviando} onClick={enviar} className="flex-1 py-3.5 rounded-xl bg-teal-700 text-white font-semibold flex items-center justify-center gap-2 disabled:opacity-60">
            {enviando ? <Loader2 className="w-5 h-5 animate-spin" /> : <CalendarCheck className="w-5 h-5" />} Registrarme
          </button>
        )}
      </div>
    </Pantalla>
  )
}

function Pantalla({ children }) {
  return (
    <div className="min-h-screen bg-slate-100">
      <header className="bg-[var(--color-sidebar)] text-white print:hidden">
        <div className="max-w-lg mx-auto px-5 py-4 flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-white/15 flex items-center justify-center">
            <FlaskConical className="w-5 h-5 text-emerald-300" />
          </div>
          <div>
            <p className="font-bold leading-tight">Laboratorio de función renal</p>
            <p className="text-xs text-white/60">Registro para estudios</p>
          </div>
        </div>
      </header>
      <main className="max-w-lg mx-auto px-4 py-6 space-y-5">{children}</main>
    </div>
  )
}
