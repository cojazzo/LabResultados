import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { AlertTriangle, CheckCircle2, History, PackageX, RefreshCw, ScanBarcode, XCircle } from 'lucide-react'
import {
  escanearMuestra, getHistorialMuestra, getIndicadoresCitas, getSeguimientoMuestras, registrarIncidencia,
} from '../api/client.js'
import Modal from '../components/Modal.jsx'
import LoadingSkeleton from '../components/LoadingSkeleton.jsx'
import { useNotification } from '../context/NotificationContext.jsx'
import { ESTADO_MUESTRA, Etiqueta, fechaCorta, fechaHora, hoyISO, mensajeError } from '../utils/citas.jsx'

// Cadena de custodia: se escanea la etiqueta al tomar la muestra y al recibirla en el área. Cuando llega su
// resultado (Vitros, UC-1000 o EGO capturado) se cierra sola; lo que queda abierto es lo que hay que buscar.

const campo = 'w-full px-3 py-2 border border-slate-200 rounded-xl text-sm text-slate-700 focus:outline-none focus:border-teal-500'
const etiquetaCampo = 'block text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1.5'
const MOTIVOS = ['Hemolizada', 'Cantidad insuficiente', 'Coagulada', 'Mal etiquetada', 'Frasco o tubo inadecuado', 'No se encontró']
const EVENTOS = {
  etiqueta: 'Etiqueta generada', reimpresion: 'Etiqueta reimpresa', tomada: 'Muestra tomada', recibida: 'Recibida en el área',
  resultado: 'Resultado cargado', rechazada: 'Rechazada', perdida: 'Marcada como perdida',
}

// ── Escáner ───────────────────────────────────────────────────────────────────

function Escaner({ onEscaneo }) {
  const notify = useNotification()
  const [accion, setAccion] = useState(() => localStorage.getItem('lab_escaneo_accion') || 'tomada')
  const [codigo, setCodigo] = useState('')
  const [ultimo, setUltimo] = useState(null)
  const [historial, setHistorial] = useState([])
  const entrada = useRef(null)

  useEffect(() => {
    localStorage.setItem('lab_escaneo_accion', accion)
    entrada.current?.focus()
  }, [accion])

  const enviar = async (e) => {
    e.preventDefault()
    const c = codigo.trim()
    if (!c) return
    setCodigo('')
    try {
      const res = await escanearMuestra(c, accion)
      const r = { ...res.data, codigo: c, ok: true, hora: new Date() }
      setUltimo(r)
      setHistorial((h) => [r, ...h].slice(0, 8))
      onEscaneo()
    } catch (err) {
      const r = { codigo: c, ok: false, mensaje: mensajeError(err, 'No se pudo registrar.'), hora: new Date() }
      setUltimo(r)
      setHistorial((h) => [r, ...h].slice(0, 8))
      notify.error(r.mensaje)
    } finally {
      entrada.current?.focus()
    }
  }

  const color = !ultimo ? '' : !ultimo.ok ? 'border-red-200 bg-red-50' : ultimo.aviso ? 'border-amber-200 bg-amber-50' : 'border-emerald-200 bg-emerald-50'

  return (
    <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="text-sm font-bold text-slate-800 uppercase tracking-wider flex items-center gap-2">
          <ScanBarcode className="w-4 h-4 text-teal-600" /> Escanear etiqueta
        </h3>
        <div className="flex rounded-xl border border-slate-200 p-0.5 text-sm">
          {[['tomada', 'Toma'], ['recibida', 'Recepción en el área']].map(([v, t]) => (
            <button
              key={v}
              type="button"
              onClick={() => setAccion(v)}
              className={`px-3 py-1.5 rounded-lg font-medium ${accion === v ? 'bg-teal-600 text-white' : 'text-slate-600 hover:bg-slate-50'}`}
            >
              {t}
            </button>
          ))}
        </div>
      </div>
      <form onSubmit={enviar}>
        <input
          ref={entrada}
          autoFocus
          value={codigo}
          onChange={(e) => setCodigo(e.target.value)}
          placeholder="Escanea o escribe el código (M0000001) y presiona Enter"
          className="w-full px-4 py-3 border-2 border-slate-200 rounded-xl text-lg font-mono tracking-wider focus:outline-none focus:border-teal-500"
        />
      </form>
      {ultimo && (
        <div className={`p-4 rounded-xl border ${color}`}>
          {ultimo.ok ? (
            <div className="flex items-start gap-3">
              {ultimo.aviso ? <AlertTriangle className="w-6 h-6 text-amber-600 shrink-0" /> : <CheckCircle2 className="w-6 h-6 text-emerald-600 shrink-0" />}
              <div>
                <p className="text-lg font-bold text-slate-800">{ultimo.paciente}</p>
                <p className="text-sm text-slate-600">
                  {ultimo.muestra.tipo_nombre} · <span className="font-mono">{ultimo.muestra.codigo}</span>
                  {ultimo.id_peticion ? ` · Petición ${ultimo.id_peticion}` : ''}
                </p>
                <p className="text-sm font-medium text-slate-700 mt-1">{ultimo.mensaje}</p>
                {ultimo.aviso && <p className="text-sm text-amber-700 mt-1">{ultimo.aviso}</p>}
              </div>
            </div>
          ) : (
            <div className="flex items-start gap-3">
              <XCircle className="w-6 h-6 text-red-600 shrink-0" />
              <div>
                <p className="text-sm font-mono text-slate-500">{ultimo.codigo}</p>
                <p className="text-sm font-medium text-red-700">{ultimo.mensaje}</p>
              </div>
            </div>
          )}
        </div>
      )}
      {historial.length > 1 && (
        <ul className="text-xs text-slate-500 divide-y divide-slate-100">
          {historial.slice(1).map((h, i) => (
            <li key={i} className="py-1.5 flex gap-2">
              <span className="text-slate-400">{h.hora.toLocaleTimeString('es-MX', { hour: '2-digit', minute: '2-digit' })}</span>
              <span className="font-mono">{h.codigo}</span>
              <span className={h.ok ? 'text-slate-600' : 'text-red-600'}>{h.ok ? `${h.paciente} — ${h.mensaje}` : h.mensaje}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

// ── Modales ───────────────────────────────────────────────────────────────────

function ModalIncidencia({ muestra, onCerrar, onGuardada }) {
  const notify = useNotification()
  const [tipo, setTipo] = useState('rechazada')
  const [motivo, setMotivo] = useState('')
  const [nuevaCita, setNuevaCita] = useState('')
  const [guardando, setGuardando] = useState(false)

  const guardar = async (e) => {
    e.preventDefault()
    if (motivo.trim().length < 3) return notify.warning('Escribe el motivo.')
    setGuardando(true)
    try {
      await registrarIncidencia(muestra.id, { tipo, motivo: motivo.trim(), nueva_cita: nuevaCita || null })
      notify.success(nuevaCita ? 'Incidencia registrada y nueva cita agendada.' : 'Incidencia registrada.')
      onGuardada()
    } catch (err) {
      notify.error(mensajeError(err, 'No se pudo registrar.'))
    } finally {
      setGuardando(false)
    }
  }

  return (
    <Modal open onClose={onCerrar} title={`Incidencia · ${muestra.codigo}`}>
      <form onSubmit={guardar} className="space-y-4">
        <p className="text-sm text-slate-700">{muestra.paciente} · {muestra.tipo_nombre}</p>
        <div className="flex gap-2">
          {[['rechazada', 'Rechazada'], ['perdida', 'Perdida']].map(([v, t]) => (
            <label key={v} className={`flex-1 flex items-center gap-2 px-3 py-2 rounded-xl border text-sm cursor-pointer ${tipo === v ? 'border-teal-500 bg-teal-50' : 'border-slate-200'}`}>
              <input type="radio" className="accent-teal-600" checked={tipo === v} onChange={() => setTipo(v)} /> {t}
            </label>
          ))}
        </div>
        <div>
          <label className={etiquetaCampo}>Motivo</label>
          <div className="flex flex-wrap gap-1.5 mb-2">
            {MOTIVOS.map((m) => (
              <button type="button" key={m} onClick={() => setMotivo(m)} className="px-2 py-1 rounded-lg border border-slate-200 text-xs text-slate-600 hover:bg-slate-50">{m}</button>
            ))}
          </div>
          <textarea value={motivo} onChange={(e) => setMotivo(e.target.value)} rows={2} className={campo} />
        </div>
        <div>
          <label className={etiquetaCampo}>Reagendar nueva toma (opcional)</label>
          <input type="date" min={hoyISO()} value={nuevaCita} onChange={(e) => setNuevaCita(e.target.value)} className={campo} />
          <p className="text-xs text-slate-400 mt-1">Se agenda solo con los estudios de esta muestra; el horario se ajusta en Citas.</p>
        </div>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onCerrar} className="px-3 py-2 rounded-xl border border-slate-200 text-sm">Cancelar</button>
          <button type="submit" disabled={guardando} className="px-4 py-2 rounded-xl bg-red-600 text-white text-sm font-medium hover:bg-red-700 disabled:opacity-50">Registrar</button>
        </div>
      </form>
    </Modal>
  )
}

function ModalHistorial({ codigo, onCerrar }) {
  const [datos, setDatos] = useState(null)
  useEffect(() => {
    getHistorialMuestra(codigo).then((r) => setDatos(r.data)).catch(console.error)
  }, [codigo])
  return (
    <Modal open onClose={onCerrar} title={`Historial · ${codigo}`}>
      {!datos ? <LoadingSkeleton count={2} /> : (
        <div className="space-y-3">
          <p className="text-sm text-slate-700">
            {datos.paciente} · {datos.muestra.tipo_nombre}{datos.id_peticion ? ` · Petición ${datos.id_peticion}` : ''}
          </p>
          <ol className="relative border-l-2 border-slate-100 ml-2 space-y-3">
            {datos.eventos.map((e, i) => (
              <li key={i} className="ml-4">
                <span className="absolute -left-[7px] w-3 h-3 rounded-full bg-teal-500" />
                <p className="text-sm font-medium text-slate-800">{EVENTOS[e.evento] || e.evento}</p>
                <p className="text-xs text-slate-500">{fechaHora(e.fecha)}{e.usuario ? ` · ${e.usuario}` : ''}</p>
                {e.detalle && <p className="text-xs text-slate-600">{e.detalle}</p>}
              </li>
            ))}
          </ol>
        </div>
      )}
    </Modal>
  )
}

// ── Página ────────────────────────────────────────────────────────────────────

export default function MuestrasPage() {
  const notify = useNotification()
  const [seg, setSeg] = useState(null)
  const [ind, setInd] = useState(null)
  const [cargando, setCargando] = useState(true)
  const [incidencia, setIncidencia] = useState(null)
  const [historial, setHistorial] = useState(null)

  const cargar = async (silencioso = false) => {
    if (!silencioso) setCargando(true)
    try {
      const s = await getSeguimientoMuestras(14) // primero: cierra las muestras con resultado
      const i = await getIndicadoresCitas()
      setSeg(s.data)
      setInd(i.data)
    } catch (err) {
      notify.error(mensajeError(err, 'No se pudo cargar el seguimiento.'))
    } finally {
      setCargando(false)
    }
  }

  useEffect(() => {
    cargar()
  }, [])

  const tarjetas = ind ? [
    ['Inasistencia (30 días)', ind.pct_inasistencia != null ? `${ind.pct_inasistencia}%` : '—', `${ind.no_asistio} de ${ind.citas_agendadas} citas`],
    ['Llegaron sin cita', ind.pct_sin_cita != null ? `${ind.pct_sin_cita}%` : '—', `${ind.sin_cita} de ${ind.atendidas} atendidas`],
    ['Muestras perdidas', ind.muestras_perdidas, `${ind.muestras_rechazadas} rechazadas`],
    ['Toma → resultado', ind.horas_toma_resultado_promedio != null ? `${ind.horas_toma_resultado_promedio} h` : '—', 'promedio'],
  ] : []

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <Escaner onEscaneo={() => cargar(true)} />
        <div className="grid grid-cols-2 gap-3 content-start">
          {tarjetas.map(([t, v, h]) => (
            <div key={t} className="p-4 bg-white rounded-2xl border border-slate-100 shadow-sm">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">{t}</p>
              <p className="text-2xl font-extrabold text-slate-800">{v}</p>
              <p className="text-xs text-slate-500">{h}</p>
            </div>
          ))}
        </div>
      </div>

      <div className="bg-white rounded-2xl border border-slate-100 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 p-4 border-b border-slate-100">
          <div>
            <h3 className="text-sm font-bold text-slate-800 uppercase tracking-wider">Muestras sin resultado (últimos 14 días)</h3>
            <p className="text-xs text-slate-400">
              En alerta: más de 24 h tomada sin resultado, o más de 2 h con etiqueta y sin toma. Se cierran solas al cargar el resultado.
            </p>
          </div>
          <button onClick={() => cargar()} className="px-3 py-2 rounded-xl border border-slate-200 text-sm text-slate-700 hover:bg-slate-50 flex items-center gap-2">
            <RefreshCw className="w-4 h-4" /> Actualizar
          </button>
        </div>
        {cargando ? <div className="p-4"><LoadingSkeleton count={3} /></div> : seg.abiertas.length === 0 ? (
          <p className="p-8 text-center text-sm text-slate-400">No hay muestras abiertas.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-4 py-3 text-left">Código</th>
                  <th className="px-4 py-3 text-left">Persona</th>
                  <th className="px-4 py-3 text-left">Muestra</th>
                  <th className="px-4 py-3 text-left">Último paso</th>
                  <th className="px-4 py-3 text-left">Tiempo</th>
                  <th className="px-4 py-3 text-right">Acciones</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {seg.abiertas.map((m) => (
                  <tr key={m.id} className={m.alerta ? 'bg-red-50/40' : ''}>
                    <td className="px-4 py-3 font-mono text-xs whitespace-nowrap">
                      {m.alerta && <AlertTriangle className="inline w-3.5 h-3.5 text-red-500 mr-1" />}{m.codigo}
                    </td>
                    <td className="px-4 py-3">
                      <Link to={`/perfiles/${m.paciente_id}`} className="font-medium text-slate-800 hover:text-teal-700">{m.paciente}</Link>
                      <p className="text-xs text-slate-400">{fechaCorta(m.fecha_cita)}{m.id_peticion ? ` · Pet. ${m.id_peticion}` : ''}</p>
                    </td>
                    <td className="px-4 py-3"><Etiqueta estado={m.estado} mapa={ESTADO_MUESTRA}>{m.tipo_nombre} · {ESTADO_MUESTRA[m.estado]?.texto}</Etiqueta></td>
                    <td className="px-4 py-3 text-xs text-slate-600">{m.ultimo_paso}</td>
                    <td className={`px-4 py-3 text-xs whitespace-nowrap ${m.alerta ? 'text-red-600 font-semibold' : 'text-slate-500'}`}>
                      {m.horas != null ? `${m.horas} h` : '—'}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex justify-end gap-1.5">
                        <button onClick={() => setHistorial(m.codigo)} className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100" title="Historial">
                          <History className="w-4 h-4" />
                        </button>
                        <button onClick={() => setIncidencia(m)} className="px-2.5 py-1.5 rounded-lg text-xs text-red-600 hover:bg-red-50 flex items-center gap-1">
                          <PackageX className="w-3.5 h-3.5" /> Incidencia
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {!cargando && (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-4">
            <h3 className="text-sm font-bold text-slate-800 uppercase tracking-wider">Resultados sin cita</h3>
            <p className="text-xs text-slate-400 mb-3">
              Llegaron resultados de Vitros o de la tira de personas sin llegada registrada: posible etiqueta equivocada o registro omitido.
            </p>
            {seg.huerfanos.length === 0 ? <p className="text-sm text-slate-400">Ninguno.</p> : (
              <ul className="divide-y divide-slate-100 text-sm">
                {seg.huerfanos.map((h) => (
                  <li key={`${h.paciente_id}-${h.fecha_toma}`} className="py-2 flex justify-between gap-3">
                    <span>
                      <Link to={`/perfiles/${h.paciente_id}`} className="font-medium text-slate-800 hover:text-teal-700">{h.paciente}</Link>
                      <span className="block text-xs text-slate-400">{h.identificacion}</span>
                    </span>
                    <span className="text-xs text-slate-500 text-right">
                      {fechaCorta(h.fecha_toma)}<br />{h.pruebas.join(', ')}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-4">
            <h3 className="text-sm font-bold text-slate-800 uppercase tracking-wider mb-3">Rechazadas y perdidas</h3>
            {seg.incidencias.length === 0 ? <p className="text-sm text-slate-400">Ninguna.</p> : (
              <ul className="divide-y divide-slate-100 text-sm">
                {seg.incidencias.map((m) => (
                  <li key={m.id} className="py-2 flex justify-between gap-3">
                    <span>
                      <span className="font-medium text-slate-800">{m.paciente}</span>
                      <span className="block text-xs text-slate-500">{m.motivo}</span>
                    </span>
                    <span className="text-right">
                      <Etiqueta estado={m.estado} mapa={ESTADO_MUESTRA}>{m.tipo_nombre} · {ESTADO_MUESTRA[m.estado]?.texto}</Etiqueta>
                      <button onClick={() => setHistorial(m.codigo)} className="block ml-auto mt-1 text-xs font-mono text-slate-400 hover:text-teal-700">{m.codigo}</button>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}

      {incidencia && <ModalIncidencia muestra={incidencia} onCerrar={() => setIncidencia(null)} onGuardada={() => { setIncidencia(null); cargar() }} />}
      {historial && <ModalHistorial codigo={historial} onCerrar={() => setHistorial(null)} />}
    </div>
  )
}
