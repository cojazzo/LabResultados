// Cita de seguimiento en línea: pacientes que ya están en la base de datos (control cada 3-6 meses). Se
// identifican con CURP + últimos 4 dígitos del teléfono registrado, indican su próxima consulta y eligen día y
// hora antes de ella. No capturan ni ven datos del expediente.
import { useEffect, useState } from 'react'
import { AlertTriangle, CalendarDays, Check, FlaskConical, Info, Loader2, Stethoscope } from 'lucide-react'
import {
  agendarSeguimiento, getDisponibilidadSeguimiento, getOpcionesSeguimiento, verificarSeguimiento,
} from '../api/client'
import {
  ACENTO, BotonPrincipal, BORDE, Campo, Comprobante, Error, Interruptor, Pantalla, Rinones, SelectorCita, TINTE,
  entrada, fechaLarga, leerCurp, sedeDeHora,
} from './RegistroPublicoPage.jsx'

const PASOS = ['Encuentra tu expediente', 'Tu próxima consulta', 'Elige tu cita', 'Revisa y confirma']
const SUBTITULOS = [
  'Con tu CURP y tu teléfono buscamos tus datos. No tienes que volver a llenarlos.',
  '¿Cuándo es tu próxima consulta? Así te damos cita a tiempo para que tus resultados estén listos.',
  'Elige el día y la hora que prefieras.',
  null,
]
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const detalle = (err, otro) => {
  const d = err.response?.data?.detail
  return typeof d === 'string' ? d : otro
}

export default function SeguimientoPublicoPage() {
  const [opciones, setOpciones] = useState(null)
  const [fallaCarga, setFallaCarga] = useState(false)
  const [paso, setPaso] = useState(0)
  const [f, setF] = useState({ curp: '', telefono4: '', consulta: '', fecha: '', hora: '', whatsapp: true, acepta_aviso: false, sitio_web: '' })
  const [persona, setPersona] = useState(null)
  const [disp, setDisp] = useState(null)
  const [errores, setErrores] = useState({})
  const [ocupado, setOcupado] = useState(false)
  const [comprobante, setComprobante] = useState(null)

  useEffect(() => {
    document.title = 'Cita de seguimiento – Laboratorio de función renal'
    getOpcionesSeguimiento().then((r) => setOpciones(r.data)).catch(() => setFallaCarga(true))
  }, [])
  useEffect(() => { window.scrollTo({ top: 0, behavior: 'smooth' }) }, [paso, comprobante])

  const cambiar = (campo, valor) => {
    setF((x) => ({ ...x, [campo]: valor }))
    setErrores((e) => ({ ...e, [campo]: undefined, general: undefined }))
  }
  const curp = leerCurp(f.curp)
  const manana = new Date()
  manana.setDate(manana.getDate() + 1)

  const buscar = async () => {
    const e = {}
    if (!curp) e.curp = 'Revisa tu CURP: son 18 caracteres. Puedes consultarla en gob.mx/curp'
    if (!/^\d{4}$/.test(f.telefono4)) e.telefono4 = 'Escribe los últimos 4 dígitos'
    setErrores(e)
    if (Object.keys(e).length) return
    setOcupado(true)
    try {
      const r = await verificarSeguimiento({ curp: curp.curp, telefono4: f.telefono4, sitio_web: f.sitio_web })
      setPersona(r.data)
      if (!r.data.cita_activa) setPaso(2)
    } catch (err) {
      setErrores({ general: detalle(err, 'No pudimos buscar tu expediente. Revisa tu conexión e intenta de nuevo.') })
    } finally {
      setOcupado(false)
    }
  }

  const verDias = async () => {
    if (!f.consulta) return setErrores({ consulta: 'Escribe la fecha de tu próxima consulta' })
    setOcupado(true)
    try {
      const r = await getDisponibilidadSeguimiento(f.consulta)
      setDisp(r.data)
      setF((x) => ({ ...x, fecha: '', hora: '' }))
      setPaso(3)
    } catch (err) {
      setErrores({ consulta: detalle(err, 'No pudimos cargar los días disponibles. Intenta de nuevo.') })
    } finally {
      setOcupado(false)
    }
  }

  const confirmar = async () => {
    if (!f.acepta_aviso) return setErrores({ acepta_aviso: 'Para confirmar tu cita, acepta el aviso de privacidad.' })
    setOcupado(true)
    try {
      const r = await agendarSeguimiento({
        curp: curp.curp, telefono4: f.telefono4, fecha_consulta: f.consulta, fecha: f.fecha, hora: f.hora || null,
        whatsapp: f.whatsapp, acepta_aviso: f.acepta_aviso, sitio_web: f.sitio_web,
      })
      setComprobante(r.data)
    } catch (err) {
      const msg = detalle(err, 'No se pudo agendar tu cita. Revisa tu conexión e intenta de nuevo.')
      if (err.response?.status === 409 && /día|horario/.test(msg)) {
        const r = await getDisponibilidadSeguimiento(f.consulta).catch(() => null)
        if (r) setDisp(r.data)
        setF((x) => ({ ...x, fecha: '', hora: '' }))
        setPaso(3)
        setErrores({ fecha: msg })
      } else {
        setErrores({ general: msg })
      }
    } finally {
      setOcupado(false)
    }
  }

  const siguiente = () => {
    if (paso === 0) return setPaso(1)
    if (paso === 1) return buscar()
    if (paso === 2) return verDias()
    if (paso === 3) {
      if (!f.fecha) return setErrores({ fecha: 'Elige el día de tu cita' })
      if (disp?.con_horario && !f.hora) return setErrores({ fecha: 'Elige el horario' })
      return setPaso(4)
    }
    return confirmar()
  }

  if (comprobante) return <Comprobante c={comprobante} />

  const tituloPantalla = 'INAER · Cita de seguimiento'
  if (fallaCarga) {
    return (
      <Pantalla subtitulo={tituloPantalla}>
        <div className="bg-white rounded-[22px] p-4 text-center space-y-3 py-6">
          <AlertTriangle className="w-8 h-8 text-amber-500 mx-auto" />
          <p>No pudimos cargar la página. Revisa tu conexión y vuelve a intentar.</p>
          <button onClick={() => window.location.reload()} className="px-5 h-12 rounded-2xl text-white font-bold" style={{ background: ACENTO }}>Reintentar</button>
        </div>
      </Pantalla>
    )
  }
  if (!opciones) {
    return <Pantalla subtitulo={tituloPantalla}><div className="flex justify-center py-20"><Loader2 className="w-8 h-8 animate-spin" style={{ color: ACENTO }} /></div></Pantalla>
  }

  const ultimo = paso === PASOS.length
  const bloqueado = paso === 1 && persona?.cita_activa
  const sede = sedeDeHora(opciones.sedes, f.hora)
  const atras = paso > 0 ? () => { setErrores({}); setPaso((p) => p - 1) } : null

  const pie = (
    <>
      {paso > 0 && (
        <button type="button" onClick={atras} className="h-14 px-5 rounded-2xl border-[1.5px] border-[#D5DEE8] bg-white text-base font-bold">Atrás</button>
      )}
      {!bloqueado && (
        <BotonPrincipal onClick={siguiente} deshabilitado={ocupado} gris={ultimo && !f.acepta_aviso}>
          {ocupado && <Loader2 className="w-5 h-5 animate-spin" />}
          {paso === 0 ? 'Agendar mi cita' : paso === 1 ? 'Buscar' : ultimo ? 'Confirmar mi cita' : 'Continuar'}
        </BotonPrincipal>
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
    <Pantalla atras={atras} extra={anillo} progreso={paso > 0 ? paso : null} pie={pie} pasos={PASOS} subtitulo={tituloPantalla}>
      <input type="text" tabIndex={-1} autoComplete="off" aria-hidden="true" value={f.sitio_web} name="sitio_web"
        onChange={(e) => cambiar('sitio_web', e.target.value)} className="absolute -left-[9999px] w-px h-px opacity-0" />

      {paso === 0 && (
        <>
          <div className="relative overflow-hidden rounded-[28px] bg-[#0B2545] text-white px-[22px] pt-6 pb-[22px] flex flex-col gap-3.5">
            <div aria-hidden="true" className="absolute -right-14 -top-14 w-[190px] h-[190px] rounded-full opacity-45" style={{ background: ACENTO }} />
            <div aria-hidden="true" className="absolute right-[26px] -bottom-[30px] w-20 h-20 rounded-full bg-[#E8664F] opacity-90" />
            <div className="absolute right-3.5 top-[18px]"><Rinones size={92} relleno /></div>
            <span className="relative self-start px-3 py-1.5 rounded-full bg-white/15 text-xs font-bold tracking-wider uppercase">Seguimiento</span>
            <h1 className="relative max-w-[220px] text-[30px] leading-[1.12] font-extrabold tracking-tight">Tu cita de control</h1>
            <p className="relative max-w-[290px] text-[15px] leading-normal text-white/85">
              Si ya eres paciente, agenda aquí tus estudios antes de tu próxima consulta. Solo necesitas tu CURP y tu teléfono.
            </p>
          </div>

          <div className="flex flex-col gap-2.5">
            <h2 className="text-[17px] font-extrabold">Qué incluye tu estudio</h2>
            <div className="bg-white rounded-[22px] px-4 py-1.5">
              {opciones.estudios_detalle.map((e, i, a) => (
                <div key={e.nombre} className={`flex items-center gap-3.5 py-3 ${i < a.length - 1 ? 'border-b border-[#E6ECF2]' : ''}`}>
                  <div className="w-[42px] h-[42px] shrink-0 rounded-[13px] flex items-center justify-center" style={{ background: TINTE, color: ACENTO }}>
                    <FlaskConical className="w-5 h-5" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-[15px] font-bold">{e.nombre}</p>
                    {e.descripcion && <p className="mt-0.5 text-[13px] leading-snug text-[#4A5B70]">{e.descripcion}</p>}
                  </div>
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
          <p className="text-[13px] leading-snug text-[#4A5B70] text-center">
            ¿Es tu primera vez? <a href="/registro" className="font-bold underline" style={{ color: ACENTO }}>Regístrate aquí</a>
          </p>
        </>
      )}

      {paso > 0 && (
        <div className="flex flex-col gap-1.5">
          <span className="text-[13px] font-bold" style={{ color: ACENTO }}>Paso {paso} de {PASOS.length}</span>
          <h1 className="text-[26px] font-extrabold tracking-tight">
            {paso === 2 && persona ? `Hola, ${persona.nombre}` : PASOS[paso - 1]}
          </h1>
          {SUBTITULOS[paso - 1] && <p className="text-[15px] leading-normal text-[#4A5B70]">{SUBTITULOS[paso - 1]}</p>}
        </div>
      )}

      {paso === 1 && (
        <>
          <div className="bg-white rounded-[22px] p-[18px] flex flex-col gap-4">
            <Campo label="CURP" error={errores.curp}>
              <input className={`${entrada} font-['JetBrains_Mono',monospace] uppercase tracking-[0.08em]`} maxLength={18}
                placeholder="18 caracteres" value={f.curp}
                style={curp ? { borderColor: '#1E9E61' } : f.curp.length === 18 ? { borderColor: '#B42318' } : undefined}
                onChange={(e) => { cambiar('curp', e.target.value.toUpperCase().replace(/[^A-Z0-9Ñ]/g, '')); setPersona(null) }}
                autoCapitalize="characters" autoCorrect="off" spellCheck="false" />
            </Campo>
            <Campo label="Últimos 4 dígitos de tu teléfono" error={errores.telefono4}>
              <input className={`${entrada} !w-[140px] font-['JetBrains_Mono',monospace] tracking-[0.3em]`} inputMode="numeric"
                maxLength={4} placeholder="0000" value={f.telefono4}
                onChange={(e) => { cambiar('telefono4', e.target.value.replace(/\D/g, '')); setPersona(null) }} />
            </Campo>
            <p className="text-[13px] leading-snug text-[#4A5B70]">El teléfono que nos diste en tu última visita.</p>
          </div>
          {errores.general && (
            <div className="p-4 rounded-[18px] bg-red-50 border border-red-200 text-red-800 flex gap-2 text-sm">
              <AlertTriangle className="w-5 h-5 shrink-0" /> <span>{errores.general}</span>
            </div>
          )}
          {persona?.cita_activa && (
            <div className="p-4 rounded-[18px] bg-[#FFF4E5] border border-[#F3D3A1] text-[#6B4100] text-sm leading-normal">
              <p className="font-bold">Hola, {persona.nombre}. Ya tienes una cita:</p>
              <p className="mt-1">{fechaLarga(persona.cita_activa.fecha)}{persona.cita_activa.hora ? ` a las ${persona.cita_activa.hora} h` : ''}.</p>
              <p className="mt-1">Si necesitas cambiarla, llama al laboratorio: <a className="font-bold underline" href={`tel:${opciones.laboratorio.telefono.replace(/\D/g, '')}`}>{opciones.laboratorio.telefono}</a>.</p>
            </div>
          )}
        </>
      )}

      {paso === 2 && (
        <div className="bg-white rounded-[22px] p-[18px] flex flex-col gap-3">
          <Campo label="Fecha de tu próxima consulta" error={errores.consulta}>
            <input type="date" className={entrada} min={iso(manana)} value={f.consulta} onChange={(e) => cambiar('consulta', e.target.value)} />
          </Campo>
          <div className="flex gap-2.5 text-[13px] leading-snug text-[#4A5B70]">
            <Stethoscope className="w-[18px] h-[18px] shrink-0" style={{ color: ACENTO }} />
            <p>No se puede agendar en los {opciones.dias_antes_consulta} días hábiles previos a tu consulta: así tu médico tendrá tus resultados a tiempo.</p>
          </div>
        </div>
      )}

      {paso === 3 && disp && (
        <>
          <div className="flex items-center gap-2 px-3.5 py-2.5 rounded-xl text-[13px] font-semibold" style={{ background: TINTE, color: ACENTO }}>
            <Stethoscope className="w-4 h-4 shrink-0" /> Tu consulta: {fechaLarga(f.consulta)}
          </div>
          <SelectorCita dias={disp.dias} fechaSel={f.fecha} horaSel={f.hora} error={errores.fecha}
            telefono={opciones.laboratorio.telefono}
            vacio={`No hay lugares antes de tu consulta. Llama al laboratorio para buscarte un espacio: ${opciones.laboratorio.telefono}.`}
            onElegir={(fecha, hora) => { setF((x) => ({ ...x, fecha, hora })); setErrores({}) }} />
        </>
      )}

      {paso === 4 && (
        <>
          <div className="bg-white rounded-[22px] overflow-hidden">
            <div className="px-[18px] py-4">
              <p className="text-[17px] font-extrabold">{persona?.nombre}</p>
              <p className="mt-1 text-sm font-['JetBrains_Mono',monospace] text-[#4A5B70]">{curp?.curp}</p>
              <p className="mt-0.5 text-sm text-[#4A5B70]">Consulta: {fechaLarga(f.consulta)}</p>
            </div>
            <div className="h-px bg-[#E6ECF2] mx-[18px]" />
            <div className="px-[18px] py-4 flex items-center gap-3" style={{ background: TINTE }}>
              <div className="w-11 h-11 shrink-0 rounded-[14px] text-white flex items-center justify-center" style={{ background: ACENTO }}>
                <CalendarDays className="w-[22px] h-[22px]" />
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-[15px] font-extrabold">{fechaLarga(f.fecha)}</p>
                {f.hora && <p className="mt-0.5 text-sm font-semibold text-[#2C3E55]">A las {f.hora} h</p>}
                {sede && <p className="mt-0.5 text-sm text-[#2C3E55]">{sede.nombre}</p>}
              </div>
              <button type="button" onClick={() => setPaso(3)} className="min-h-11 px-3 text-sm font-bold" style={{ color: ACENTO }}>Cambiar</button>
            </div>
          </div>

          <div className="bg-white rounded-[22px] px-4 py-1.5">
            <Interruptor activo={f.whatsapp} onClick={() => cambiar('whatsapp', !f.whatsapp)}>
              Acepto recibir por WhatsApp el recordatorio de mi cita
            </Interruptor>
            <Interruptor activo={f.acepta_aviso} onClick={() => cambiar('acepta_aviso', !f.acepta_aviso)} linea={false}>
              Acepto que el laboratorio trate mis datos personales y de salud para realizar mis estudios y entregar mis
              resultados, conforme al{' '}
              {opciones.aviso_privacidad_url ? (
                <a href={opciones.aviso_privacidad_url} target="_blank" rel="noreferrer" className="underline" style={{ color: ACENTO }}
                  onClick={(e) => e.stopPropagation()}>aviso de privacidad</a>
              ) : 'aviso de privacidad'}
            </Interruptor>
          </div>
          <Error>{errores.acepta_aviso}</Error>
          {errores.general && (
            <div className="p-4 rounded-[18px] bg-red-50 border border-red-200 text-red-800 flex gap-2 text-sm">
              <AlertTriangle className="w-5 h-5 shrink-0" /> <span>{errores.general}</span>
            </div>
          )}
          <p className="flex items-center justify-center gap-1.5 text-xs text-[#4A5B70]"><Check className="w-3.5 h-3.5" />Tus datos ya están en tu expediente</p>
        </>
      )}
    </Pantalla>
  )
}
