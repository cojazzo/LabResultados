import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router'
import {
  CalendarCheck, CalendarClock, CalendarX, Clock, DoorOpen, Globe, Plus, Printer, Search, Settings, Trash2, UserPlus, X,
} from 'lucide-react'
import api, {
  actualizarCita, cerrarDiaCitas, crearCita, getCitas, getCitasCatalogo, getDisponibilidad, getEtiquetasCita,
  getFranjas, getPreregistroCita, getReglasAutorregistro, guardarFranjas, guardarReglasAutorregistro, registrarLlegada, revisarPreregistroCita,
} from '../api/client.js'
import Modal from '../components/Modal.jsx'
import LoadingSkeleton from '../components/LoadingSkeleton.jsx'
import { useAuth } from '../context/AuthContext.jsx'
import { useNotification } from '../context/NotificationContext.jsx'
import {
  ESTADO_CITA, ESTADO_MUESTRA, Etiqueta, fechaCorta, fechaLarga, horaCorta, hoyISO, imprimirPdf, mensajeError,
  sumarDias,
} from '../utils/citas.jsx'

// Agenda de toma de muestra para las personas captadas en la consulta del hospital: se agenda con la fecha de su
// próxima consulta (los resultados deben estar antes), se registra la llegada (genera las muestras con código de
// barras) y se imprimen las etiquetas.

// Días mínimos entre la toma y la consulta para que los resultados estén listos (solo para sugerir horarios).
const DIAS_ANTES_CONSULTA = 2
const DIAS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']

const campoBase = 'px-3 py-2 border border-slate-200 rounded-xl text-sm text-slate-700 focus:outline-none focus:border-teal-500'
const campo = `w-full ${campoBase}`
const etiquetaCampo = 'block text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1.5'
const botonPrimario = 'px-4 py-2 rounded-xl bg-teal-600 text-white text-sm font-medium hover:bg-teal-700 disabled:opacity-50 flex items-center gap-2'
const botonSecundario = 'px-3 py-2 rounded-xl border border-slate-200 text-slate-700 text-sm font-medium hover:bg-slate-50 flex items-center gap-2'

async function imprimirEtiquetas(citaId, notify) {
  try {
    const res = await getEtiquetasCita(citaId)
    imprimirPdf(res.data)
  } catch (err) {
    const texto = err.response?.data instanceof Blob ? JSON.parse(await err.response.data.text()).detail : null
    notify.error(texto || 'No se pudieron generar las etiquetas.')
  }
}

// ── Buscador de pacientes ─────────────────────────────────────────────────────

function BuscadorPaciente({ seleccionado, onSeleccionar }) {
  const [texto, setTexto] = useState('')
  const [resultados, setResultados] = useState([])
  const [buscando, setBuscando] = useState(false)

  useEffect(() => {
    if (texto.trim().length < 3) {
      setResultados([])
      return
    }
    const t = setTimeout(async () => {
      setBuscando(true)
      try {
        const res = await api.get('/pacientes', { params: { search: texto.trim(), limit: 8 } })
        setResultados(res.data || [])
      } catch (err) {
        console.error(err)
      } finally {
        setBuscando(false)
      }
    }, 300)
    return () => clearTimeout(t)
  }, [texto])

  if (seleccionado) {
    return (
      <div className="flex items-center justify-between gap-3 p-3 rounded-xl bg-teal-50 border border-teal-100">
        <div>
          <p className="text-sm font-semibold text-slate-800">
            {[seleccionado.nombre, seleccionado.apellido, seleccionado.apellido_materno].filter(Boolean).join(' ')}
          </p>
          <p className="text-xs text-slate-500">{seleccionado.identificacion}</p>
        </div>
        <button type="button" onClick={() => onSeleccionar(null)} className="p-1.5 rounded-lg hover:bg-white text-slate-500">
          <X className="w-4 h-4" />
        </button>
      </div>
    )
  }

  return (
    <div>
      <div className="relative">
        <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
        <input
          autoFocus
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
          placeholder="Nombre, apellido o CURP (mínimo 3 letras)"
          className={`${campo} pl-9`}
        />
      </div>
      {texto.trim().length >= 3 && (
        <ul className="mt-2 max-h-48 overflow-y-auto divide-y divide-slate-100 border border-slate-100 rounded-xl">
          {buscando && <li className="px-3 py-2 text-xs text-slate-400">Buscando…</li>}
          {!buscando && resultados.length === 0 && (
            <li className="px-3 py-2 text-xs text-slate-500">Sin coincidencias.</li>
          )}
          {resultados.map((p) => (
            <li key={p.id}>
              <button
                type="button"
                onClick={() => onSeleccionar(p)}
                className="w-full text-left px-3 py-2 hover:bg-slate-50"
              >
                <span className="text-sm text-slate-800">
                  {[p.nombre, p.apellido, p.apellido_materno].filter(Boolean).join(' ')}
                </span>
                <span className="block text-xs text-slate-400">
                  {p.identificacion}
                  {p.fecha_nacimiento ? ` · nac. ${p.fecha_nacimiento}` : ''}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <Link to="/perfiles/nuevo" className="mt-2 inline-flex items-center gap-1.5 text-xs font-medium text-teal-700 hover:underline">
        <UserPlus className="w-3.5 h-3.5" /> ¿No está registrada? Dar de alta
      </Link>
    </div>
  )
}

// ── Selector de horario ───────────────────────────────────────────────────────

function SelectorHorario({ fecha, hora, onCambiar, fechaConsulta }) {
  const [disp, setDisp] = useState(null)

  useEffect(() => {
    getDisponibilidad({ desde: hoyISO(), dias: 28 }).then((r) => setDisp(r.data)).catch(console.error)
  }, [])

  if (!disp) return <LoadingSkeleton count={1} />

  if (!disp.configurada) {
    return (
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className={etiquetaCampo}>Fecha</label>
          <input type="date" min={hoyISO()} value={fecha || ''} onChange={(e) => onCambiar(e.target.value, hora)} className={campo} required />
        </div>
        <div>
          <label className={etiquetaCampo}>Hora</label>
          <input type="time" value={hora ? horaCorta(hora) : ''} onChange={(e) => onCambiar(fecha, e.target.value)} className={campo} />
        </div>
        <p className="col-span-2 text-xs text-slate-400">
          Aún no hay horarios configurados: no se controla el cupo.
        </p>
      </div>
    )
  }

  const limite = fechaConsulta ? sumarDias(fechaConsulta, -DIAS_ANTES_CONSULTA) : null
  const dias = disp.dias.filter((d) => !fechaConsulta || d.fecha < fechaConsulta)

  return (
    <div className="max-h-64 overflow-y-auto space-y-2 pr-1">
      {dias.length === 0 && <p className="text-xs text-slate-500">No hay horarios antes de la consulta.</p>}
      {dias.map((d) => {
        const tarde = limite && d.fecha > limite
        return (
          <div key={d.fecha} className="flex flex-wrap items-center gap-2">
            <span className={`w-28 text-xs font-semibold ${tarde ? 'text-amber-600' : 'text-slate-600'}`}>
              {fechaCorta(d.fecha)}
              {tarde && <span className="block font-normal">muy cerca de la consulta</span>}
            </span>
            {d.franjas.map((f) => {
              const elegido = fecha === d.fecha && hora && horaCorta(hora) === horaCorta(f.hora_inicio)
              const lleno = f.disponibles === 0
              return (
                <button
                  type="button"
                  key={f.hora_inicio}
                  disabled={lleno}
                  onClick={() => onCambiar(d.fecha, horaCorta(f.hora_inicio))}
                  className={`px-2.5 py-1.5 rounded-lg text-xs border transition ${
                    elegido
                      ? 'bg-teal-600 border-teal-600 text-white'
                      : lleno
                        ? 'border-slate-100 text-slate-300 line-through'
                        : 'border-slate-200 text-slate-700 hover:border-teal-400'
                  }`}
                >
                  {horaCorta(f.hora_inicio)} · {f.disponibles} lib.
                </button>
              )
            })}
          </div>
        )
      })}
    </div>
  )
}

// ── Modal: nueva cita / llegada sin cita ──────────────────────────────────────

function ModalNuevaCita({ modo, catalogo, onCerrar, onGuardada }) {
  const notify = useNotification()
  const sinCita = modo === 'sin_cita'
  const [paciente, setPaciente] = useState(null)
  const [estudios, setEstudios] = useState(catalogo.estudios.map((e) => e.codigo))
  const [fecha, setFecha] = useState('')
  const [hora, setHora] = useState('')
  const [fechaConsulta, setFechaConsulta] = useState('')
  const [peticion, setPeticion] = useState('')
  const [servicio, setServicio] = useState('')
  const [notas, setNotas] = useState('')
  const [guardando, setGuardando] = useState(false)

  const alternar = (c) => setEstudios((xs) => (xs.includes(c) ? xs.filter((x) => x !== c) : [...xs, c]))

  const guardar = async (e) => {
    e.preventDefault()
    if (!paciente) return notify.warning('Selecciona a la persona.')
    if (estudios.length === 0) return notify.warning('Marca al menos un estudio.')
    if (!sinCita && !fecha) return notify.warning('Elige el día y horario de la cita.')
    setGuardando(true)
    try {
      const res = await crearCita({
        paciente_id: paciente.id,
        estudios,
        fecha: sinCita ? null : fecha,
        hora: hora || null,
        fecha_consulta: fechaConsulta || null,
        id_peticion: peticion.trim() || null,
        servicio: servicio.trim() || null,
        notas: notas.trim() || null,
        sin_cita: sinCita,
        registrar_llegada: sinCita,
      })
      notify.success(sinCita ? 'Llegada registrada. Imprimiendo etiquetas…' : 'Cita agendada.')
      if (sinCita) imprimirEtiquetas(res.data.id, notify)
      onGuardada(res.data)
    } catch (err) {
      notify.error(mensajeError(err, 'No se pudo guardar la cita.'))
    } finally {
      setGuardando(false)
    }
  }

  return (
    <Modal open onClose={onCerrar} size="lg" title={sinCita ? 'Llegó sin cita' : 'Agendar cita de toma'}>
      <form onSubmit={guardar} className="space-y-4 max-h-[75vh] overflow-y-auto pr-1">
        <div>
          <label className={etiquetaCampo}>Persona</label>
          <BuscadorPaciente seleccionado={paciente} onSeleccionar={setPaciente} />
        </div>

        <div>
          <label className={etiquetaCampo}>Estudios solicitados</label>
          <div className="flex flex-wrap gap-2">
            {catalogo.estudios.map((e) => (
              <label
                key={e.codigo}
                className={`flex items-center gap-2 px-3 py-1.5 rounded-xl border text-sm cursor-pointer ${
                  estudios.includes(e.codigo) ? 'border-teal-500 bg-teal-50 text-teal-800' : 'border-slate-200 text-slate-600'
                }`}
              >
                <input type="checkbox" className="accent-teal-600" checked={estudios.includes(e.codigo)} onChange={() => alternar(e.codigo)} />
                {e.nombre}
              </label>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className={etiquetaCampo}>Próxima consulta médica</label>
            <input type="date" min={hoyISO()} value={fechaConsulta} onChange={(e) => setFechaConsulta(e.target.value)} className={campo} />
          </div>
          <div>
            <label className={etiquetaCampo}>Núm. de petición (si ya la tiene)</label>
            <input value={peticion} onChange={(e) => setPeticion(e.target.value)} placeholder="8 dígitos" inputMode="numeric" className={campo} />
          </div>
          <div className="sm:col-span-2">
            <label className={etiquetaCampo}>Consultorio o servicio que la envía</label>
            <input value={servicio} onChange={(e) => setServicio(e.target.value)} className={campo} />
          </div>
        </div>

        {!sinCita && (
          <div>
            <label className={etiquetaCampo}>Día y horario</label>
            <SelectorHorario
              fecha={fecha}
              hora={hora}
              fechaConsulta={fechaConsulta}
              onCambiar={(f, h) => {
                setFecha(f)
                setHora(h)
              }}
            />
          </div>
        )}

        <div>
          <label className={etiquetaCampo}>Notas</label>
          <textarea value={notas} onChange={(e) => setNotas(e.target.value)} rows={2} className={campo} />
        </div>

        <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
          <button type="button" onClick={onCerrar} className={botonSecundario}>Cancelar</button>
          <button type="submit" disabled={guardando} className={botonPrimario}>
            {sinCita ? <><Printer className="w-4 h-4" /> Registrar e imprimir etiquetas</> : <><CalendarCheck className="w-4 h-4" /> Agendar</>}
          </button>
        </div>
      </form>
    </Modal>
  )
}

// ── Modal: registrar llegada ──────────────────────────────────────────────────

function ModalLlegada({ cita, catalogo, onCerrar, onGuardada }) {
  const notify = useNotification()
  const [peticion, setPeticion] = useState(cita.id_peticion || '')
  const [guardando, setGuardando] = useState(false)
  const [cambios, setCambios] = useState(null) // datos que envió en el autorregistro y difieren de su perfil
  const [aceptados, setAceptados] = useState([])
  const [revision, setRevision] = useState(null)
  const [asignarCurp, setAsignarCurp] = useState(true)
  const nombres = Object.fromEntries(catalogo.estudios.map((e) => [e.codigo, e.nombre]))

  useEffect(() => {
    if (!cita.datos_por_revisar) return
    getPreregistroCita(cita.id).then((r) => { setRevision(r.data); setCambios(r.data.cambios) }).catch(() => setCambios([]))
  }, [cita.id, cita.datos_por_revisar])

  const alternar = (campo) =>
    setAceptados((xs) => (xs.includes(campo) ? xs.filter((x) => x !== campo) : [...xs, campo]))

  const guardar = async (e) => {
    e.preventDefault()
    setGuardando(true)
    try {
      if (cita.datos_por_revisar) await revisarPreregistroCita(cita.id, aceptados, Boolean(revision?.perfil_sin_curp && asignarCurp))
      const res = await registrarLlegada(cita.id, { id_peticion: peticion.trim() || null })
      notify.success('Llegada registrada. Imprimiendo etiquetas…')
      imprimirEtiquetas(cita.id, notify)
      onGuardada(res.data)
    } catch (err) {
      notify.error(mensajeError(err, 'No se pudo registrar la llegada.'))
    } finally {
      setGuardando(false)
    }
  }

  return (
    <Modal open onClose={onCerrar} title="Registrar llegada">
      <form onSubmit={guardar} className="space-y-4">
        <div className="p-3 rounded-xl bg-slate-50">
          <p className="text-sm font-semibold text-slate-800">{cita.paciente}</p>
          <p className="text-xs text-slate-500">{cita.identificacion}</p>
          <p className="text-xs text-slate-600 mt-1">{cita.estudios.map((c) => nombres[c] || c).join(' · ')}</p>
          {cita.folio && <p className="text-xs text-teal-700 mt-1">Autorregistro · folio <span className="font-mono">{cita.folio}</span></p>}
        </div>
        {cita.alerta_curp?.length > 0 && (
          <div className="p-3 rounded-xl border border-red-200 bg-red-50 text-xs text-red-800">
            <span className="font-semibold">Verifica la CURP con su identificación:</span> no coincide con el{' '}
            {cita.alerta_curp.join(' ni con el ')} que escribió. La persona confirmó que era correcta al registrarse.
          </div>
        )}
        {cita.datos_por_revisar && (
          <div className="p-3 rounded-xl border border-amber-200 bg-amber-50 space-y-2">
            <p className="text-sm font-semibold text-amber-800">Datos enviados en el autorregistro</p>
            <p className="text-xs text-amber-700">
              La persona ya estaba registrada: su perfil no se cambió. Confirma con ella y marca lo que se debe actualizar.
            </p>
            {revision?.perfil_sin_curp && (
              <label className="flex items-start gap-2 text-xs cursor-pointer">
                <input type="checkbox" className="mt-0.5 accent-teal-600" checked={asignarCurp} onChange={() => setAsignarCurp((v) => !v)} />
                <span>
                  <span className="font-semibold text-slate-700">El perfil no tiene CURP</span> ({revision.identificacion_actual}).
                  Asignarle <span className="font-mono">{revision.curp}</span> (verifícala con su identificación)
                </span>
              </label>
            )}
            {cambios === null ? <LoadingSkeleton count={1} /> : cambios.length === 0 ? (
              <p className="text-xs text-slate-600">Sus datos coinciden con el perfil.</p>
            ) : (
              <ul className="max-h-48 overflow-y-auto divide-y divide-amber-100">
                {cambios.map((c) => (
                  <li key={c.campo} className="py-1.5">
                    <label className="flex items-start gap-2 text-xs cursor-pointer">
                      <input type="checkbox" className="mt-0.5 accent-teal-600" checked={aceptados.includes(c.campo)} onChange={() => alternar(c.campo)} />
                      <span>
                        <span className="font-semibold text-slate-700">{c.etiqueta}:</span>{' '}
                        <span className="text-slate-400 line-through">{c.actual || 'vacío'}</span>{' → '}
                        <span className="text-slate-800">{c.enviado}</span>
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        <div>
          <label className={etiquetaCampo}>Núm. de petición</label>
          <input autoFocus value={peticion} onChange={(e) => setPeticion(e.target.value)} placeholder="8 dígitos" inputMode="numeric" className={campo} />
          <p className="text-xs text-slate-400 mt-1">
            Queda ligada a la persona: así el Vitros y el UC-1000 encuentran su perfil.
          </p>
        </div>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onCerrar} className={botonSecundario}>Cancelar</button>
          <button type="submit" disabled={guardando} className={botonPrimario}>
            <Printer className="w-4 h-4" /> Registrar e imprimir etiquetas
          </button>
        </div>
      </form>
    </Modal>
  )
}

// ── Modal: reprogramar ────────────────────────────────────────────────────────

function ModalReprogramar({ cita, onCerrar, onGuardada }) {
  const notify = useNotification()
  const [fecha, setFecha] = useState('')
  const [hora, setHora] = useState('')
  const [guardando, setGuardando] = useState(false)

  const guardar = async () => {
    if (!fecha) return notify.warning('Elige el nuevo día y horario.')
    setGuardando(true)
    try {
      const res = await actualizarCita(cita.id, { fecha, hora: hora || null, ...(cita.estado !== 'agendada' ? { estado: 'agendada' } : {}) })
      notify.success('Cita reprogramada.')
      onGuardada(res.data)
    } catch (err) {
      notify.error(mensajeError(err, 'No se pudo reprogramar.'))
    } finally {
      setGuardando(false)
    }
  }

  return (
    <Modal open onClose={onCerrar} size="lg" title={`Reprogramar · ${cita.paciente}`}>
      <div className="space-y-4">
        <SelectorHorario fecha={fecha} hora={hora} fechaConsulta={cita.fecha_consulta} onCambiar={(f, h) => { setFecha(f); setHora(h) }} />
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onCerrar} className={botonSecundario}>Cancelar</button>
          <button type="button" disabled={guardando} onClick={guardar} className={botonPrimario}>Guardar</button>
        </div>
      </div>
    </Modal>
  )
}

// ── Modal: horarios (admin) ───────────────────────────────────────────────────

function ModalHorarios({ onCerrar }) {
  const notify = useNotification()
  const [franjas, setFranjas] = useState(null)
  const [guardando, setGuardando] = useState(false)

  useEffect(() => {
    getFranjas()
      .then((r) => setFranjas(r.data.map((f) => ({ ...f, hora_inicio: horaCorta(f.hora_inicio), hora_fin: horaCorta(f.hora_fin) }))))
      .catch(() => notify.error('No se pudieron cargar los horarios.'))
  }, [])

  const cambiar = (i, clave, valor) => setFranjas((fs) => fs.map((f, j) => (j === i ? { ...f, [clave]: valor } : f)))
  const agregar = () => setFranjas((fs) => [...fs, { dia_semana: 0, hora_inicio: '07:00', hora_fin: '08:00', cupo: 10, activa: true }])
  const copiarLunes = () => {
    const lunes = franjas.filter((f) => Number(f.dia_semana) === 0)
    if (!lunes.length) return notify.warning('Primero configura el lunes.')
    setFranjas([...lunes, ...[1, 2, 3, 4].flatMap((d) => lunes.map((f) => ({ ...f, id: undefined, dia_semana: d })))])
  }

  const guardar = async () => {
    setGuardando(true)
    try {
      await guardarFranjas(franjas.map((f) => ({
        dia_semana: Number(f.dia_semana), hora_inicio: f.hora_inicio, hora_fin: f.hora_fin, cupo: Number(f.cupo), activa: !!f.activa,
      })))
      notify.success('Horarios guardados.')
      onCerrar()
    } catch (err) {
      notify.error(mensajeError(err, 'No se pudieron guardar los horarios.'))
    } finally {
      setGuardando(false)
    }
  }

  const ordenadas = useMemo(() => franjas, [franjas])

  return (
    <Modal open onClose={onCerrar} size="lg" title="Horarios de toma y cupo">
      {!ordenadas ? <LoadingSkeleton count={2} /> : (
        <div className="space-y-3">
          <p className="text-xs text-slate-500">
            Cada franja admite su cupo de citas. Las personas que llegan sin cita no consumen cupo.
          </p>
          <div className="max-h-80 overflow-y-auto space-y-2">
            {ordenadas.map((f, i) => (
              <div key={i} className="flex flex-wrap items-center gap-2">
                <select value={f.dia_semana} onChange={(e) => cambiar(i, 'dia_semana', e.target.value)} className={`${campoBase} w-32`}>
                  {DIAS.map((d, n) => <option key={d} value={n}>{d}</option>)}
                </select>
                <input type="time" value={f.hora_inicio} onChange={(e) => cambiar(i, 'hora_inicio', e.target.value)} className={`${campoBase} w-36`} />
                <span className="text-slate-400 text-sm">a</span>
                <input type="time" value={f.hora_fin} onChange={(e) => cambiar(i, 'hora_fin', e.target.value)} className={`${campoBase} w-36`} />
                <input type="number" min={0} value={f.cupo} onChange={(e) => cambiar(i, 'cupo', e.target.value)} className={`${campoBase} w-20`} title="Cupo" />
                <span className="text-xs text-slate-400">lugares</span>
                <button type="button" onClick={() => setFranjas((fs) => fs.filter((_, j) => j !== i))} className="p-2 text-slate-400 hover:text-red-500">
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            ))}
            {ordenadas.length === 0 && <p className="text-sm text-slate-400">Sin horarios.</p>}
          </div>
          <div className="flex flex-wrap justify-between gap-2 pt-2 border-t border-slate-100">
            <div className="flex gap-2">
              <button type="button" onClick={agregar} className={botonSecundario}><Plus className="w-4 h-4" /> Franja</button>
              <button type="button" onClick={copiarLunes} className={botonSecundario}>Copiar lunes a viernes</button>
            </div>
            <button type="button" disabled={guardando} onClick={guardar} className={botonPrimario}>Guardar horarios</button>
          </div>
        </div>
      )}
    </Modal>
  )
}

// ── Modal: reglas del registro en línea ─────────────────────────────────────────

function ModalAutorregistro({ onCerrar }) {
  const notify = useNotification()
  const [reglas, setReglas] = useState(null)
  const [guardando, setGuardando] = useState(false)

  useEffect(() => {
    getReglasAutorregistro()
      .then((r) => setReglas(r.data))
      .catch(() => notify.error('No se pudieron cargar las reglas del registro en línea.'))
  }, [])

  const cambiar = (clave, valor) => setReglas((r) => ({ ...r, [clave]: valor }))
  const cambiarPeriodo = (i, clave, valor) =>
    setReglas((r) => ({ ...r, periodos: r.periodos.map((p, j) => (j === i ? { ...p, [clave]: valor } : p)) }))
  const agregarPeriodo = () =>
    setReglas((r) => ({ ...r, periodos: [...r.periodos, { fecha_inicio: hoyISO(), fecha_fin: hoyISO(), cupo_diario: 20, motivo: 'Campaña' }] }))

  const guardar = async () => {
    setGuardando(true)
    try {
      const res = await guardarReglasAutorregistro({
        cupo_diario: Number(reglas.cupo_diario),
        dias_habiles_min: Number(reglas.dias_habiles_min),
        periodos: reglas.periodos.map((p) => ({
          fecha_inicio: p.fecha_inicio, fecha_fin: p.fecha_fin, cupo_diario: Number(p.cupo_diario), motivo: p.motivo || null,
        })),
      })
      setReglas(res.data)
      notify.success('Reglas del registro en línea guardadas.')
      onCerrar()
    } catch (err) {
      notify.error(mensajeError(err, 'No se pudieron guardar las reglas.'))
    } finally {
      setGuardando(false)
    }
  }

  return (
    <Modal open onClose={onCerrar} size="lg" title="Registro en línea (autorregistro)">
      {!reglas ? <LoadingSkeleton count={2} /> : (
        <div className="space-y-4">
          <div className="p-3 rounded-xl bg-teal-50 text-sm text-teal-900">
            Hoy se aceptan <span className="font-semibold">{reglas.hoy.cupo_diario}</span> registros en línea por día
            {reglas.hoy.periodo ? <> ({reglas.hoy.periodo})</> : ' (cupo normal)'}.
          </div>
          <div className="flex flex-wrap gap-4">
            <div>
              <label className={etiquetaCampo}>Cupo normal por día</label>
              <input type="number" min={0} max={500} value={reglas.cupo_diario} onChange={(e) => cambiar('cupo_diario', e.target.value)} className={`${campoBase} w-28`} />
            </div>
            <div>
              <label className={etiquetaCampo}>Anticipación mínima</label>
              <div className="flex items-center gap-2">
                <input type="number" min={0} max={20} value={reglas.dias_habiles_min} onChange={(e) => cambiar('dias_habiles_min', e.target.value)} className={`${campoBase} w-20`} />
                <span className="text-xs text-slate-500">días hábiles</span>
              </div>
            </div>
          </div>
          <div>
            <p className={etiquetaCampo}>Periodos especiales</p>
            <p className="text-xs text-slate-500 mb-2">
              Campañas con más lugares, o 0 para cerrar el registro en línea esos días (vacaciones, inventario).
              Al terminar el periodo vuelve el cupo normal.
            </p>
            <div className="space-y-2">
              {reglas.periodos.map((p, i) => (
                <div key={i} className="flex flex-wrap items-center gap-2">
                  <input type="date" value={p.fecha_inicio} onChange={(e) => cambiarPeriodo(i, 'fecha_inicio', e.target.value)} className={`${campoBase} w-40`} />
                  <span className="text-slate-400 text-sm">al</span>
                  <input type="date" value={p.fecha_fin} onChange={(e) => cambiarPeriodo(i, 'fecha_fin', e.target.value)} className={`${campoBase} w-40`} />
                  <input type="number" min={0} max={500} value={p.cupo_diario} onChange={(e) => cambiarPeriodo(i, 'cupo_diario', e.target.value)} className={`${campoBase} w-20`} title="Registros por día" />
                  <span className="text-xs text-slate-400">por día</span>
                  <input value={p.motivo || ''} onChange={(e) => cambiarPeriodo(i, 'motivo', e.target.value)} placeholder="Motivo" className={`${campoBase} w-40`} />
                  <button type="button" onClick={() => setReglas((r) => ({ ...r, periodos: r.periodos.filter((_, j) => j !== i) }))} className="p-2 text-slate-400 hover:text-red-500">
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              ))}
              {reglas.periodos.length === 0 && <p className="text-sm text-slate-400">Sin periodos especiales.</p>}
            </div>
          </div>
          <p className="text-xs text-slate-500">
            Bajar el cupo no cancela citas ya agendadas: solo frena registros nuevos.
          </p>
          <div className="flex justify-between gap-2 pt-2 border-t border-slate-100">
            <button type="button" onClick={agregarPeriodo} className={botonSecundario}><Plus className="w-4 h-4" /> Periodo</button>
            <button type="button" disabled={guardando} onClick={guardar} className={botonPrimario}>Guardar</button>
          </div>
        </div>
      )}
    </Modal>
  )
}

// ── Página ────────────────────────────────────────────────────────────────────

export default function CitasPage() {
  const { user } = useAuth()
  const notify = useNotification()
  const esAdmin = user?.rol === 'admin' || user?.is_superuser
  const [fecha, setFecha] = useState(hoyISO())
  const [citas, setCitas] = useState([])
  const [catalogo, setCatalogo] = useState(null)
  const [cargando, setCargando] = useState(true)
  const [modal, setModal] = useState(null) // { tipo, cita? }

  const cargar = async (f = fecha) => {
    setCargando(true)
    try {
      const res = await getCitas({ fecha: f })
      setCitas(res.data)
    } catch (err) {
      notify.error(mensajeError(err, 'No se pudieron cargar las citas.'))
    } finally {
      setCargando(false)
    }
  }

  useEffect(() => {
    getCitasCatalogo().then((r) => setCatalogo(r.data)).catch(console.error)
  }, [])
  useEffect(() => {
    cargar(fecha)
  }, [fecha])

  const [folio, setFolio] = useState('')

  // Recepción escanea o escribe el folio del comprobante de autorregistro
  const buscarFolio = async (e) => {
    e.preventDefault()
    const f = folio.trim()
    if (!f) return
    try {
      const res = await getCitas({ folio: f })
      if (!res.data.length) return notify.warning(`No hay ninguna cita con el folio ${f.toUpperCase()}.`)
      const c = res.data[0]
      setFolio('')
      setFecha(c.fecha)
      if (c.estado === 'agendada') setModal({ tipo: 'llegada', cita: c })
      else notify.info(`${c.paciente}: cita del ${fechaCorta(c.fecha)} (${ESTADO_CITA[c.estado]?.texto || c.estado}).`)
    } catch (err) {
      notify.error(mensajeError(err, 'No se pudo buscar el folio.'))
    }
  }

  const cerrarModal = () => setModal(null)
  const trasGuardar = () => {
    setModal(null)
    cargar()
  }

  const cancelar = async (cita) => {
    if (!window.confirm(`¿Cancelar la cita de ${cita.paciente}?`)) return
    try {
      await actualizarCita(cita.id, { estado: 'cancelada' })
      cargar()
    } catch (err) {
      notify.error(mensajeError(err, 'No se pudo cancelar.'))
    }
  }

  const cerrarDia = async () => {
    const pendientes = citas.filter((c) => c.estado === 'agendada').length
    if (!pendientes) return notify.info('No hay citas pendientes de llegar.')
    if (!window.confirm(`Se marcarán ${pendientes} cita(s) como "No asistió". ¿Continuar?`)) return
    try {
      await cerrarDiaCitas(fecha)
      cargar()
    } catch (err) {
      notify.error(mensajeError(err, 'No se pudo cerrar el día.'))
    }
  }

  const nombres = Object.fromEntries((catalogo?.estudios || []).map((e) => [e.codigo, e.nombre]))
  const resumen = {
    agendadas: citas.filter((c) => !c.sin_cita && c.estado !== 'cancelada').length,
    porLlegar: citas.filter((c) => c.estado === 'agendada').length,
    atendidas: citas.filter((c) => ['llego', 'tomada'].includes(c.estado)).length,
    sinCita: citas.filter((c) => c.sin_cita).length,
    noAsistio: citas.filter((c) => c.estado === 'no_asistio').length,
  }
  const esHoy = fecha === hoyISO()

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 p-4 bg-white rounded-2xl shadow-sm border border-slate-100">
        <div>
          <h2 className="text-lg font-bold text-slate-800 flex items-center gap-2">
            <CalendarClock className="w-5 h-5 text-teal-600" /> Agenda de toma
          </h2>
          <p className="text-xs text-slate-400 capitalize">{fechaLarga(fecha)}</p>
        </div>
        <form onSubmit={buscarFolio} className="flex items-center gap-2">
          <input
            value={folio}
            onChange={(e) => setFolio(e.target.value)}
            placeholder="Folio de autorregistro"
            className={`${campoBase} w-48 font-mono uppercase`}
          />
          <button type="submit" className={botonSecundario}><Search className="w-4 h-4" /></button>
        </form>
        <div className="flex flex-wrap items-center gap-2">
          <button onClick={() => setFecha(sumarDias(fecha, -1))} className={botonSecundario}>‹</button>
          <input type="date" value={fecha} onChange={(e) => e.target.value && setFecha(e.target.value)} className={`${campoBase} w-40`} />
          <button onClick={() => setFecha(sumarDias(fecha, 1))} className={botonSecundario}>›</button>
          {!esHoy && <button onClick={() => setFecha(hoyISO())} className={botonSecundario}>Hoy</button>}
        </div>
        <div className="flex flex-wrap gap-2">
          {esAdmin && (
            <button onClick={() => setModal({ tipo: 'horarios' })} className={botonSecundario}>
              <Settings className="w-4 h-4" /> Horarios
            </button>
          )}
          {esAdmin && (
            <button onClick={() => setModal({ tipo: 'autorregistro' })} className={botonSecundario}>
              <Globe className="w-4 h-4" /> Registro en línea
            </button>
          )}
          {fecha <= hoyISO() && (
            <button onClick={cerrarDia} className={botonSecundario} title="Marcar como 'No asistió' a quien no llegó">
              <CalendarX className="w-4 h-4" /> Cerrar día
            </button>
          )}
          {esHoy && (
            <button disabled={!catalogo} onClick={() => setModal({ tipo: 'sin_cita' })} className={botonSecundario}>
              <DoorOpen className="w-4 h-4" /> Llegó sin cita
            </button>
          )}
          <button disabled={!catalogo} onClick={() => setModal({ tipo: 'nueva' })} className={botonPrimario}>
            <Plus className="w-4 h-4" /> Nueva cita
          </button>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        {[
          ['Agendadas', resumen.agendadas, 'text-slate-800'],
          ['Por llegar', resumen.porLlegar, 'text-blue-700'],
          ['Atendidas', resumen.atendidas, 'text-emerald-700'],
          ['Sin cita', resumen.sinCita, 'text-amber-700'],
          ['No asistió', resumen.noAsistio, 'text-red-700'],
        ].map(([t, v, c]) => (
          <div key={t} className="p-4 bg-white rounded-2xl border border-slate-100 shadow-sm">
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">{t}</p>
            <p className={`text-2xl font-extrabold ${c}`}>{v}</p>
          </div>
        ))}
      </div>

      <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
        {cargando ? (
          <div className="p-4"><LoadingSkeleton count={4} /></div>
        ) : citas.length === 0 ? (
          <p className="p-10 text-center text-sm text-slate-400">No hay citas este día.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-4 py-3 text-left">Hora</th>
                  <th className="px-4 py-3 text-left">Persona</th>
                  <th className="px-4 py-3 text-left">Estudios</th>
                  <th className="px-4 py-3 text-left">Petición</th>
                  <th className="px-4 py-3 text-left">Consulta</th>
                  <th className="px-4 py-3 text-left">Estado</th>
                  <th className="px-4 py-3 text-left">Muestras</th>
                  <th className="px-4 py-3 text-right">Acciones</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {citas.map((c) => (
                  <tr key={c.id} className={c.estado === 'cancelada' ? 'opacity-50' : ''}>
                    <td className="px-4 py-3 whitespace-nowrap text-slate-700">
                      <span className="flex items-center gap-1.5">
                        <Clock className="w-3.5 h-3.5 text-slate-400" />
                        {horaCorta(c.hora) || '—'}
                      </span>
                      {c.sin_cita && <span className="text-[10px] font-semibold text-amber-600 uppercase">sin cita</span>}
                      {(c.canal === 'autorregistro' || c.canal === 'seguimiento') && (
                        <span className="block text-[10px] font-semibold text-teal-700 uppercase" title={`Folio ${c.folio}`}>
                          {c.canal === 'seguimiento' ? 'seguimiento en línea' : 'en línea'}
                        </span>
                      )}
                      {c.alerta_curp?.length > 0 && (
                        <span className="block text-[10px] font-semibold text-red-600 uppercase">verificar curp</span>
                      )}
                      {c.datos_por_revisar && (
                        <span className="block text-[10px] font-semibold text-amber-600 uppercase">datos por revisar</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <Link to={`/perfiles/${c.paciente_id}`} className="font-medium text-slate-800 hover:text-teal-700">{c.paciente}</Link>
                      <p className="text-xs text-slate-400">{c.identificacion}{c.telefono ? ` · ${c.telefono}` : ''}</p>
                      {c.notas && <p className="text-xs text-slate-500 italic whitespace-pre-line">{c.notas}</p>}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {c.estudios.map((e) => (
                          <span key={e} title={nombres[e] || e} className="px-1.5 py-0.5 rounded-md bg-slate-100 text-[11px] font-semibold text-slate-600">{e}</span>
                        ))}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-slate-700 font-mono text-xs">{c.id_peticion || <span className="text-slate-300">—</span>}</td>
                    <td className="px-4 py-3 text-xs text-slate-600 whitespace-nowrap">{c.fecha_consulta ? fechaCorta(c.fecha_consulta) : '—'}</td>
                    <td className="px-4 py-3"><Etiqueta estado={c.estado} mapa={ESTADO_CITA} /></td>
                    <td className="px-4 py-3">
                      <div className="flex flex-col gap-1">
                        {c.muestras.map((m) => (
                          <span key={m.id} className="text-xs" title={m.codigo}>
                            <Etiqueta estado={m.estado} mapa={ESTADO_MUESTRA}>{m.tipo_nombre} · {ESTADO_MUESTRA[m.estado]?.texto}</Etiqueta>
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex justify-end gap-1.5 whitespace-nowrap">
                        {c.estado === 'agendada' && (
                          <button onClick={() => setModal({ tipo: 'llegada', cita: c })} className="px-2.5 py-1.5 rounded-lg bg-teal-600 text-white text-xs font-medium hover:bg-teal-700">
                            Llegó
                          </button>
                        )}
                        {['llego', 'tomada'].includes(c.estado) && (
                          <button onClick={() => imprimirEtiquetas(c.id, notify)} className="px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs text-slate-700 hover:bg-slate-50 flex items-center gap-1">
                            <Printer className="w-3.5 h-3.5" /> Etiquetas
                          </button>
                        )}
                        {['agendada', 'cancelada', 'no_asistio'].includes(c.estado) && (
                          <button onClick={() => setModal({ tipo: 'reprogramar', cita: c })} className="px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs text-slate-700 hover:bg-slate-50">
                            Reprogramar
                          </button>
                        )}
                        {c.estado === 'agendada' && (
                          <button onClick={() => cancelar(c)} className="px-2.5 py-1.5 rounded-lg text-xs text-red-600 hover:bg-red-50">
                            Cancelar
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {modal?.tipo === 'nueva' && <ModalNuevaCita modo="agendar" catalogo={catalogo} onCerrar={cerrarModal} onGuardada={(c) => { setModal(null); if (c.fecha === fecha) cargar(); else setFecha(c.fecha) }} />}
      {modal?.tipo === 'sin_cita' && <ModalNuevaCita modo="sin_cita" catalogo={catalogo} onCerrar={cerrarModal} onGuardada={trasGuardar} />}
      {modal?.tipo === 'llegada' && <ModalLlegada cita={modal.cita} catalogo={catalogo} onCerrar={cerrarModal} onGuardada={(c) => { setModal(null); if (c.fecha === fecha) cargar(); else setFecha(c.fecha) }} />}
      {modal?.tipo === 'reprogramar' && <ModalReprogramar cita={modal.cita} onCerrar={cerrarModal} onGuardada={trasGuardar} />}
      {modal?.tipo === 'horarios' && <ModalHorarios onCerrar={() => { setModal(null); cargar() }} />}
      {modal?.tipo === 'autorregistro' && <ModalAutorregistro onCerrar={() => setModal(null)} />}
    </div>
  )
}
