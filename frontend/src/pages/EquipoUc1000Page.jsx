import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router'
import { AlertTriangle, CheckCircle2, RefreshCw, Search, TestTubeDiagonal, UserPlus, XCircle } from 'lucide-react'
import { aplicarLecturaEquipo, getLecturasEquipo, rechazarLecturaEquipo } from '../api/client.js'
import Modal from '../components/Modal.jsx'
import LoadingSkeleton from '../components/LoadingSkeleton.jsx'
import { useNotification } from '../context/NotificationContext.jsx'
import { mensajeError } from '../utils/citas.jsx'

// Bandeja de lecturas que el UC-1000 manda en línea (listener → /api/integraciones/uc1000).
// Llegar aquí NO carga resultados: una persona revisa cada lectura y la aplica al paciente (igual que subir el
// CSV del UC-1000: ALB/CRE de tira, ACR y precarga del químico del EGO) o la rechaza.
// La marca * es del equipo y solo se muestra; el sistema no interpreta resultados.
// Los avisos ! y ? del equipo: ese parámetro no se carga al aplicar; el químico lo revisa y lo captura a mano.

const PESTANAS = [
  ['pendiente', 'Por aplicar'],
  ['sin_asignar', 'Sin asignar'],
  ['error', 'Con error'],
  ['control', 'Controles'],
  ['aplicada', 'Aplicadas'],
  ['rechazada', 'Rechazadas'],
]
const ORDEN = ['URO', 'BLD', 'BIL', 'KET', 'GLU', 'PRO', 'pH', 'NIT', 'LEU', 'S.G', 'CRE', 'ALB', 'P/C', 'A/C']
const campo = 'w-full px-3 py-2 border border-slate-200 rounded-xl text-sm text-slate-700 focus:outline-none focus:border-teal-500'

// Hora del equipo: viene sin zona (hora local del UC-1000), no se convierte.
const horaEquipo = (iso) => {
  if (!iso) return ''
  const [f, h] = iso.split('T')
  const [a, m, d] = f.split('-')
  return `${d}/${m}/${a} ${h.slice(0, 5)}`
}
// El equipo quita el guion de la etiqueta (17-99924814 → 1799924814)
const idEtiqueta = (id) => (id && /^\d{10}$/.test(id) ? `${id.slice(0, 2)}-${id.slice(2)}` : id || '(sin ID)')

function Parametros({ parametros }) {
  return (
    <div className="grid grid-cols-4 sm:grid-cols-7 gap-1.5">
      {ORDEN.filter((k) => parametros[k]).map((k) => {
        const p = parametros[k]
        const diluida = p.grado === 'dilute'
        return (
          <div
            key={k}
            className={`rounded-lg px-2 py-1.5 text-center border ${
              p.alerta ? 'border-rose-300 bg-rose-50' : p.marca ? 'border-amber-300 bg-amber-50' : diluida ? 'border-sky-200 bg-sky-50' : 'border-slate-100 bg-slate-50'
            }`}
            title={p.alerta ? `${p.crudo} — aviso ${p.alerta} del equipo: no se carga, captúralo a mano` : p.crudo}
          >
            <div className="text-[10px] font-semibold text-slate-500">{k}</div>
            <div className="text-sm font-mono text-slate-800">
              {p.alerta && <span className="text-rose-600">{p.alerta}</span>}
              {p.marca && <span className="text-amber-600">*</span>}
              {diluida ? 'diluida' : p.grado || '—'}
            </div>
            {p.conc && <div className="text-[10px] font-mono text-slate-500">{p.conc} {p.unidad}</div>}
          </div>
        )
      })}
    </div>
  )
}

function Lectura({ l, onAplicar, onAsignar, onRechazar }) {
  const [verCrudo, setVerCrudo] = useState(false)
  const diluida = ['P/C', 'A/C'].some((k) => l.parametros[k]?.grado === 'dilute')
  const aplicable = ['pendiente', 'sin_asignar', 'rechazada'].includes(l.estado) && l.serie !== 'control'
  return (
    <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-4 space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <span className="font-mono text-lg font-bold text-slate-800">{idEtiqueta(l.id_muestra)}</span>
            <span className="text-xs text-slate-400">#{l.id} · serie {l.serie} {l.consecutivo} · {l.tira}</span>
            {Object.values(l.parametros).some((p) => p.alerta) && (
              <span className="text-xs font-semibold text-rose-700 bg-rose-50 ring-1 ring-rose-200 rounded-full px-2 py-0.5">
                {Object.values(l.parametros).filter((p) => p.alerta).length} con aviso ! o ? (no se cargan)
              </span>
            )}
            {l.marcas > 0 && (
              <span className="text-xs font-semibold text-amber-700 bg-amber-50 ring-1 ring-amber-200 rounded-full px-2 py-0.5">
                {l.marcas} con marca *
              </span>
            )}
          </div>
          <div className="text-xs text-slate-500 mt-0.5">Leída en el equipo: {horaEquipo(l.medido_en)}</div>
        </div>
        <div className="text-right text-sm">
          {l.paciente ? (
            <Link to={`/perfiles/${l.paciente.id}`} className="font-semibold text-teal-700 hover:underline">
              {l.paciente.nombre}
            </Link>
          ) : (
            <span className="text-slate-400">Sin paciente</span>
          )}
          {l.paciente && <div className="text-xs font-mono text-slate-500">{l.paciente.identificacion}</div>}
        </div>
      </div>

      {l.mensaje && (
        <div className={`text-sm rounded-xl px-3 py-2 ${l.estado === 'error' ? 'bg-red-50 text-red-700' : 'bg-slate-50 text-slate-600'}`}>
          {l.mensaje}
        </div>
      )}
      {diluida && (
        <div className="text-sm rounded-xl px-3 py-2 bg-sky-50 text-sky-800 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4" /> Orina diluida para el cociente (P/C o A/C): valorar repetir la muestra.
        </div>
      )}

      {Object.keys(l.parametros).length > 0 && <Parametros parametros={l.parametros} />}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <button type="button" onClick={() => setVerCrudo((v) => !v)} className="text-xs text-slate-400 hover:text-slate-600">
          {verCrudo ? 'Ocultar' : 'Ver'} mensaje del equipo
        </button>
        {aplicable && (
          <div className="flex gap-2">
            <button type="button" onClick={() => onRechazar(l)}
              className="px-3 py-1.5 rounded-xl text-sm font-medium text-red-700 border border-red-200 hover:bg-red-50 flex items-center gap-1.5">
              <XCircle className="w-4 h-4" /> Rechazar
            </button>
            <button type="button" onClick={() => onAsignar(l)}
              className="px-3 py-1.5 rounded-xl text-sm font-medium text-slate-700 border border-slate-200 hover:bg-slate-50 flex items-center gap-1.5">
              <UserPlus className="w-4 h-4" /> {l.paciente ? 'Otro paciente' : 'Asignar'}
            </button>
            {l.paciente && (
              <button type="button" onClick={() => onAplicar(l)}
                className="px-3 py-1.5 rounded-xl text-sm font-semibold text-white bg-teal-600 hover:bg-teal-700 flex items-center gap-1.5">
                <CheckCircle2 className="w-4 h-4" /> Aplicar
              </button>
            )}
          </div>
        )}
      </div>
      {verCrudo && (
        <pre className="text-[11px] bg-slate-900 text-slate-100 rounded-xl p-3 overflow-x-auto whitespace-pre-wrap break-all">{l.crudo}</pre>
      )}
    </div>
  )
}

export default function EquipoUc1000Page() {
  const notify = useNotification()
  const [estado, setEstado] = useState('pendiente')
  const [buscar, setBuscar] = useState('')
  const [datos, setDatos] = useState({ lecturas: [], conteos: {} })
  const [cargando, setCargando] = useState(true)
  const [dialogo, setDialogo] = useState(null) // {tipo: 'aplicar'|'asignar'|'rechazar', l}
  const [texto, setTexto] = useState('')
  const [enviando, setEnviando] = useState(false)

  const cargar = useCallback(async () => {
    try {
      const res = await getLecturasEquipo({ estado, buscar: buscar.trim() || undefined })
      setDatos(res.data)
    } catch (err) {
      notify.error(mensajeError(err, 'No se pudieron cargar las lecturas.'))
    } finally {
      setCargando(false)
    }
  }, [estado, buscar, notify])

  useEffect(() => {
    setCargando(true)
    cargar()
    const t = setInterval(cargar, 15000) // el equipo manda cada tira al terminar de leerla
    return () => clearInterval(t)
  }, [cargar])

  const abrir = (tipo, l) => {
    setTexto('')
    setDialogo({ tipo, l })
  }

  const confirmar = async () => {
    const { tipo, l } = dialogo
    setEnviando(true)
    try {
      if (tipo === 'rechazar') {
        await rechazarLecturaEquipo(l.id, texto.trim())
        notify.success('Lectura rechazada.')
      } else {
        const res = await aplicarLecturaEquipo(l.id, tipo === 'asignar' ? texto.trim() : null)
        const avisos = res.data.avisos || []
        if (avisos.length) notify.warning(`Aplicada con avisos: ${avisos.join(' ')}`)
        else notify.success(`Lectura aplicada a ${res.data.lectura.paciente?.nombre || 'el paciente'}.`)
      }
      setDialogo(null)
      cargar()
    } catch (err) {
      notify.error(mensajeError(err, 'No se pudo completar la acción.'))
    } finally {
      setEnviando(false)
    }
  }

  const valido = dialogo?.tipo === 'aplicar' || texto.trim().length >= 3

  return (
    <div className="space-y-4">
      <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-4 flex flex-wrap items-center gap-3 justify-between">
        <div className="flex items-center gap-2 text-sm text-slate-600">
          <TestTubeDiagonal className="w-5 h-5 text-teal-600" />
          Las tiras llegan solas desde el UC-1000. Revisa cada lectura y aplícala al paciente; nada se carga sin tu confirmación.
        </div>
        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input value={buscar} onChange={(e) => setBuscar(e.target.value)} placeholder="ID de muestra"
              className="pl-9 pr-3 py-2 border border-slate-200 rounded-xl text-sm w-44 focus:outline-none focus:border-teal-500" />
          </div>
          <button type="button" onClick={cargar} className="p-2 rounded-xl border border-slate-200 hover:bg-slate-50" title="Actualizar">
            <RefreshCw className="w-4 h-4 text-slate-500" />
          </button>
        </div>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {PESTANAS.map(([v, t]) => (
          <button key={v} type="button" onClick={() => setEstado(v)}
            className={`px-3 py-1.5 rounded-xl text-sm font-medium ${
              estado === v ? 'bg-teal-600 text-white' : 'bg-white border border-slate-200 text-slate-600 hover:bg-slate-50'
            }`}>
            {t}
            {datos.conteos[v] ? <span className="ml-1.5 opacity-75">{datos.conteos[v]}</span> : null}
          </button>
        ))}
      </div>

      {cargando ? (
        <LoadingSkeleton />
      ) : datos.lecturas.length === 0 ? (
        <div className="bg-white rounded-2xl border border-slate-100 p-10 text-center text-sm text-slate-400">
          No hay lecturas en esta bandeja.
        </div>
      ) : (
        <div className="space-y-3">
          {datos.lecturas.map((l) => (
            <Lectura key={l.id} l={l}
              onAplicar={(x) => abrir('aplicar', x)} onAsignar={(x) => abrir('asignar', x)} onRechazar={(x) => abrir('rechazar', x)} />
          ))}
        </div>
      )}

      <Modal
        open={!!dialogo}
        onClose={() => !enviando && setDialogo(null)}
        title={{ aplicar: 'Aplicar lectura', asignar: 'Asignar a un paciente', rechazar: 'Rechazar lectura' }[dialogo?.tipo]}
        footer={
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setDialogo(null)} disabled={enviando}
              className="px-4 py-2 rounded-xl text-sm border border-slate-200 text-slate-600">Cancelar</button>
            <button type="button" onClick={confirmar} disabled={!valido || enviando}
              className={`px-4 py-2 rounded-xl text-sm font-semibold text-white disabled:opacity-50 ${
                dialogo?.tipo === 'rechazar' ? 'bg-red-600 hover:bg-red-700' : 'bg-teal-600 hover:bg-teal-700'}`}>
              {enviando ? 'Guardando…' : dialogo?.tipo === 'rechazar' ? 'Rechazar' : 'Aplicar'}
            </button>
          </div>
        }
      >
        {dialogo && (
          <div className="space-y-3 text-sm text-slate-600">
            <p>
              Muestra <span className="font-mono font-semibold">{idEtiqueta(dialogo.l.id_muestra)}</span>, leída el {horaEquipo(dialogo.l.medido_en)}.
            </p>
            {dialogo.tipo === 'aplicar' && (
              <p>
                Se cargará en el perfil de <strong>{dialogo.l.paciente?.nombre}</strong> ({dialogo.l.paciente?.identificacion}):
                albúmina y creatinina de tira (sin pisar valores del Vitros), ACR y el examen químico del EGO como precarga.
              </p>
            )}
            {dialogo.tipo === 'asignar' && (
              <>
                <p>Escribe la CURP, el folio o el ID de la etiqueta del paciente. La lectura se aplica a esa persona.</p>
                <input autoFocus value={texto} onChange={(e) => setTexto(e.target.value)} className={`${campo} font-mono`}
                  placeholder="CURP, folio o 17-XXXXXXXX" />
              </>
            )}
            {dialogo.tipo === 'rechazar' && (
              <>
                <p>La lectura queda guardada para auditoría pero no se carga a ningún paciente.</p>
                <input autoFocus value={texto} onChange={(e) => setTexto(e.target.value)} className={campo}
                  placeholder="Motivo (p. ej. tira mal colocada, se repitió)" />
              </>
            )}
          </div>
        )}
      </Modal>
    </div>
  )
}
