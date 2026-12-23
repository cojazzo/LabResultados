import { useCallback, useEffect, useRef, useState } from 'react'
import { AlertTriangle, CheckCircle2, FileSpreadsheet, FlaskConical, Loader2, LogIn, LogOut, UploadCloud, XCircle } from 'lucide-react'
import {
  entrarCargaVitros, getCargasVitros, getSesionCargaVitros, getTokenCargaVitros, salirCargaVitros, subirExcelVitros,
} from '../api/client.js'

// Página externa para que los químicos del CHMH suban el Excel del Vitros.
// Se publica sola por su subdominio (nginx :8081). Se entra con un usuario de LabResultados con rol carga_vitros.

const mensajeError = (e) =>
  e?.response?.data?.detail || (e?.response ? `Error ${e.response.status}` : 'No hay conexión con el servidor.')

const fecha = (iso) =>
  iso ? new Date(iso).toLocaleString('es-MX', { dateStyle: 'medium', timeStyle: 'short' }) : ''

function Resultado({ r }) {
  if (r.estado === 'cargado') {
    const conError = r.con_error > 0
    return (
      <div className={`rounded-xl border p-4 ${conError ? 'border-amber-300 bg-amber-50' : 'border-emerald-300 bg-emerald-50'}`}>
        <div className="flex items-start gap-3">
          {conError ? <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
            : <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />}
          <div className="min-w-0">
            <p className="font-medium text-slate-900">{r.archivo}</p>
            <p className="text-sm text-slate-700">
              {r.exitosos} de {r.total} filas cargadas{conError ? `, ${r.con_error} con error` : ''}. Lote {r.lote_id}.
            </p>
          </div>
        </div>
        {r.errores?.length > 0 && (
          <ul className="mt-3 max-h-64 space-y-1 overflow-auto text-sm text-slate-700">
            {r.errores.map((e, i) => (
              <li key={i}>
                {e.fila ? <b>Fila {e.fila}: </b> : null}{e.error}
              </li>
            ))}
          </ul>
        )}
      </div>
    )
  }
  const duplicado = r.estado === 'duplicado'
  return (
    <div className={`flex items-start gap-3 rounded-xl border p-4 ${duplicado ? 'border-slate-300 bg-slate-50' : 'border-red-300 bg-red-50'}`}>
      {duplicado ? <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-slate-500" />
        : <XCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-600" />}
      <div>
        <p className="font-medium text-slate-900">{r.archivo}</p>
        <p className="text-sm text-slate-700">{r.mensaje}</p>
      </div>
    </div>
  )
}

function Entrar({ onEntrar }) {
  const [usuario, setUsuario] = useState('')
  const [contrasena, setContrasena] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [error, setError] = useState('')

  const enviar = async (e) => {
    e.preventDefault()
    setEnviando(true)
    setError('')
    try {
      await entrarCargaVitros(usuario, contrasena)
      onEntrar()
    } catch (err) {
      setError(mensajeError(err))
      setContrasena('')
    } finally {
      setEnviando(false)
    }
  }

  return (
    <form onSubmit={enviar} className="mx-auto max-w-sm space-y-4 rounded-2xl bg-white p-6 shadow-sm">
      <p className="text-sm text-slate-600">Entra con el usuario que te dio el laboratorio.</p>
      <label className="block space-y-1">
        <span className="text-sm font-medium text-slate-700">Usuario</span>
        <input value={usuario} onChange={(e) => setUsuario(e.target.value)} autoComplete="username" required autoFocus
          className="w-full rounded-lg border border-slate-300 px-3 py-2 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20" />
      </label>
      <label className="block space-y-1">
        <span className="text-sm font-medium text-slate-700">Contraseña</span>
        <input type="password" value={contrasena} onChange={(e) => setContrasena(e.target.value)}
          autoComplete="current-password" required
          className="w-full rounded-lg border border-slate-300 px-3 py-2 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20" />
      </label>
      {error && <p className="text-sm text-red-700">{error}</p>}
      <button type="submit" disabled={enviando}
        className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-blue-700 px-5 py-2.5 font-medium text-white hover:bg-blue-800 disabled:bg-slate-300">
        {enviando ? <Loader2 className="h-4 w-4 animate-spin" /> : <LogIn className="h-4 w-4" />} Entrar
      </button>
    </form>
  )
}

export default function CargaVitrosPage() {
  const [sesion, setSesion] = useState(null)
  const [pedirEntrada, setPedirEntrada] = useState(!getTokenCargaVitros())
  const [errorSesion, setErrorSesion] = useState('')
  const [archivo, setArchivo] = useState(null)
  const [progreso, setProgreso] = useState(null)
  const [resultado, setResultado] = useState(null)
  const [error, setError] = useState('')
  const [cargas, setCargas] = useState([])
  const [arrastrando, setArrastrando] = useState(false)
  const input = useRef(null)

  const actualizarCargas = useCallback(() => {
    getCargasVitros().then((r) => setCargas(r.data)).catch(() => {})
  }, [])

  const salir = useCallback(() => {
    salirCargaVitros()
    setSesion(null)
    setCargas([])
    setResultado(null)
    setArchivo(null)
    setPedirEntrada(true)
  }, [])

  const cargarSesion = useCallback(() => {
    setErrorSesion('')
    getSesionCargaVitros()
      .then((r) => { setSesion(r.data); setPedirEntrada(false); actualizarCargas() })
      .catch((e) => (e?.response?.status === 401 ? salir() : setErrorSesion(mensajeError(e))))
  }, [actualizarCargas, salir])

  useEffect(() => {
    document.title = 'Carga del Excel del Vitros'
    if (getTokenCargaVitros()) cargarSesion()
  }, [cargarSesion])

  const elegir = (f) => {
    setResultado(null)
    setError('')
    if (!f) return
    if (!/\.(xlsx|xls)$/i.test(f.name)) { setArchivo(null); setError('Elige un archivo de Excel (.xlsx o .xls).'); return }
    if (sesion && f.size > sesion.max_mb * 1024 * 1024) { setArchivo(null); setError(`El archivo pasa de ${sesion.max_mb} MB.`); return }
    setArchivo(f)
  }

  const subir = async () => {
    if (!archivo) return
    setError('')
    setResultado(null)
    setProgreso(0)
    try {
      const r = await subirExcelVitros(archivo, (ev) => ev.total && setProgreso(Math.round((ev.loaded * 100) / ev.total)))
      setResultado(r.data)
      setArchivo(null)
      if (input.current) input.current.value = ''
      actualizarCargas()
    } catch (e) {
      if (e?.response?.status === 401) salir()
      else setError(mensajeError(e))
    } finally {
      setProgreso(null)
    }
  }

  const subiendo = progreso !== null

  return (
    <div className="min-h-screen bg-slate-100">
      <header className="bg-blue-800 text-white">
        <div className="mx-auto flex max-w-3xl items-center gap-3 px-4 py-4">
          <FlaskConical className="h-7 w-7" />
          <div className="min-w-0 flex-1">
            <h1 className="text-lg font-semibold leading-tight">Carga del Excel del Vitros</h1>
            <p className="text-sm text-blue-100">LabResultados · INAER</p>
          </div>
          {sesion && (
            <div className="flex min-w-0 items-center gap-3">
              <span className="truncate text-sm text-blue-100">{sesion.nombre || sesion.usuario}</span>
              <button type="button" onClick={salir} title="Salir"
                className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-sm text-blue-100 hover:bg-blue-700 hover:text-white">
                <LogOut className="h-4 w-4" /> Salir
              </button>
            </div>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-3xl space-y-6 px-4 py-6">
        {pedirEntrada ? (
          <Entrar onEntrar={cargarSesion} />
        ) : errorSesion ? (
          <div className="flex items-start gap-3 rounded-xl border border-red-300 bg-red-50 p-4 text-red-800">
            <XCircle className="mt-0.5 h-5 w-5 shrink-0" />
            <p>{errorSesion}</p>
          </div>
        ) : !sesion ? (
          <div className="flex items-center gap-2 text-slate-600"><Loader2 className="h-5 w-5 animate-spin" /> Cargando…</div>
        ) : (
          <>
            <section className="rounded-2xl bg-white p-5 shadow-sm">
              <p className="mb-4 text-sm text-slate-600">
                Sube el Excel que exportas del sistema del CHMH, sin modificarlo. Los resultados se cargan a
                LabResultados y el laboratorio los revisa antes de entregarlos. Si subes el mismo archivo dos veces,
                no se duplica.
              </p>
              <label
                onDragOver={(e) => { e.preventDefault(); setArrastrando(true) }}
                onDragLeave={() => setArrastrando(false)}
                onDrop={(e) => { e.preventDefault(); setArrastrando(false); elegir(e.dataTransfer.files?.[0]) }}
                className={`flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed px-4 py-10 text-center transition ${
                  arrastrando ? 'border-blue-500 bg-blue-50' : 'border-slate-300 hover:border-blue-400 hover:bg-slate-50'}`}
              >
                {archivo ? <FileSpreadsheet className="h-10 w-10 text-emerald-600" /> : <UploadCloud className="h-10 w-10 text-slate-400" />}
                <span className="font-medium text-slate-800">{archivo ? archivo.name : 'Arrastra aquí el Excel o haz clic para elegirlo'}</span>
                <span className="text-xs text-slate-500">.xlsx o .xls · máximo {sesion.max_mb} MB</span>
                <input ref={input} type="file" accept=".xlsx,.xls" className="hidden" disabled={subiendo}
                  onChange={(e) => elegir(e.target.files?.[0])} />
              </label>

              {error && <p className="mt-3 text-sm text-red-700">{error}</p>}

              <div className="mt-4 flex justify-end">
                <button type="button" onClick={subir} disabled={!archivo || subiendo}
                  className="inline-flex items-center gap-2 rounded-lg bg-blue-700 px-5 py-2.5 font-medium text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:bg-slate-300">
                  {subiendo ? <Loader2 className="h-4 w-4 animate-spin" /> : <UploadCloud className="h-4 w-4" />}
                  {subiendo ? (progreso < 100 ? `Subiendo ${progreso}%` : 'Procesando…') : 'Cargar'}
                </button>
              </div>

              {resultado && <div className="mt-4"><Resultado r={resultado} /></div>}
            </section>

            <section className="rounded-2xl bg-white p-5 shadow-sm">
              <h2 className="mb-3 font-semibold text-slate-800">Tus últimas cargas</h2>
              {cargas.length === 0 ? (
                <p className="text-sm text-slate-500">Todavía no has cargado archivos desde esta página.</p>
              ) : (
                <ul className="divide-y divide-slate-100 text-sm">
                  {cargas.map((c) => (
                    <li key={c.lote_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                      <span className="min-w-0 truncate text-slate-800">{c.archivo}</span>
                      <span className="text-slate-500">
                        {fecha(c.fecha)} · {c.exitosos}/{c.total} filas
                        {c.con_error > 0 && <span className="text-amber-700"> · {c.con_error} con error</span>}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </>
        )}
      </main>
    </div>
  )
}
