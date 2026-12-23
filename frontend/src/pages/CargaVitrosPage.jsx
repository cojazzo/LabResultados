import { useCallback, useEffect, useRef, useState } from 'react'
import {
  AlertTriangle, CheckCircle2, Clock, FileSpreadsheet, FlaskConical, Loader2, Lock, LogOut, UploadCloud, User, XCircle,
} from 'lucide-react'
import {
  entrarCargaVitros, getCargasVitros, getSesionCargaVitros, getTokenCargaVitros, salirCargaVitros, subirExcelVitros,
} from '../api/client.js'
import logoBlanco from '../assets/marca/inaer-blanco.png'
import logoColor from '../assets/marca/inaer-color.png'

// Página externa para que los químicos suban el Excel del Vitros.
// Se publica sola por su subdominio (nginx :8081). Entran los usuarios de LabResultados con rol Químico.
// Mismo estilo que el panel: azul marino de la barra lateral, acentos verde azulado, tarjetas blancas.

const ALT_INAER = 'Instituto de Atención Integral de Enfermedades Renales del Estado de Aguascalientes'

const mensajeError = (e) =>
  e?.response?.data?.detail || (e?.response ? `Error ${e.response.status}` : 'No hay conexión con el servidor.')

const fecha = (iso) =>
  iso ? new Date(iso).toLocaleString('es-MX', { dateStyle: 'medium', timeStyle: 'short' }) : ''

function Resultado({ r }) {
  if (r.estado === 'cargado') {
    const conError = r.con_error > 0
    return (
      <div className={`rounded-xl border p-4 ${conError ? 'border-amber-200 bg-amber-50' : 'border-emerald-200 bg-emerald-50'}`}>
        <div className="flex items-start gap-3">
          {conError ? <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
            : <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />}
          <div className="min-w-0">
            <p className="font-semibold text-slate-800">{r.archivo}</p>
            <p className="text-sm text-slate-600">
              {r.exitosos} de {r.total} filas cargadas{conError ? `, ${r.con_error} con error` : ''} · Lote {r.lote_id}
            </p>
          </div>
        </div>
        {r.errores?.length > 0 && (
          <ul className="mt-3 max-h-64 space-y-1 overflow-auto rounded-lg bg-white/70 p-3 text-sm text-slate-700">
            {r.errores.map((e, i) => (
              <li key={i}>
                {e.fila ? <span className="font-semibold">Fila {e.fila}: </span> : null}{e.error}
              </li>
            ))}
          </ul>
        )}
      </div>
    )
  }
  const duplicado = r.estado === 'duplicado'
  return (
    <div className={`flex items-start gap-3 rounded-xl border p-4 ${duplicado ? 'border-slate-200 bg-slate-50' : 'border-red-200 bg-red-50'}`}>
      {duplicado ? <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-slate-500" />
        : <XCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-600" />}
      <div>
        <p className="font-semibold text-slate-800">{r.archivo}</p>
        <p className="text-sm text-slate-600">{r.mensaje}</p>
      </div>
    </div>
  )
}

const campo = 'w-full pl-10 pr-4 py-3 bg-slate-800/50 border border-slate-700/50 text-white rounded-xl placeholder-slate-500 ' +
  'focus:outline-none focus:ring-2 focus:ring-teal-500/50 focus:border-teal-500 transition duration-200'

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
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-900 bg-gradient-to-tr from-slate-950 via-slate-900 to-teal-950 px-4 py-10">
      <img src={logoBlanco} alt={ALT_INAER} className="mb-8 w-full max-w-sm" />
      <div className="w-full max-w-md rounded-2xl border border-white/10 bg-white/10 p-8 shadow-2xl backdrop-blur-xl">
        <div className="mb-8 flex flex-col items-center">
          <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl border border-teal-500/30 bg-teal-500/20 text-teal-400">
            <FlaskConical className="h-7 w-7" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-white">LabResultados</h1>
          <p className="mt-1 text-sm text-slate-400">Carga del Excel del Vitros</p>
        </div>

        <form onSubmit={enviar} className="space-y-6">
          <div>
            <label htmlFor="usuario" className="mb-2 block text-xs font-semibold uppercase tracking-wider text-slate-300">Usuario</label>
            <div className="relative">
              <span className="absolute inset-y-0 left-0 flex items-center pl-3 text-slate-400"><User className="h-5 w-5" /></span>
              <input id="usuario" value={usuario} onChange={(e) => setUsuario(e.target.value)} autoComplete="username"
                placeholder="Tu usuario de LabResultados" required autoFocus disabled={enviando} className={campo} />
            </div>
          </div>
          <div>
            <label htmlFor="contrasena" className="mb-2 block text-xs font-semibold uppercase tracking-wider text-slate-300">Contraseña</label>
            <div className="relative">
              <span className="absolute inset-y-0 left-0 flex items-center pl-3 text-slate-400"><Lock className="h-5 w-5" /></span>
              <input id="contrasena" type="password" value={contrasena} onChange={(e) => setContrasena(e.target.value)}
                autoComplete="current-password" placeholder="••••••••" required disabled={enviando} className={campo} />
            </div>
          </div>
          {error && (
            <p className="rounded-xl border border-red-400/30 bg-red-500/10 px-3 py-2 text-sm text-red-200">{error}</p>
          )}
          <button type="submit" disabled={enviando}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-teal-500 to-emerald-500 py-3 font-semibold text-white shadow-lg shadow-teal-500/20 transition duration-200 hover:from-teal-600 hover:to-emerald-600 disabled:opacity-60">
            {enviando ? <><Loader2 className="h-5 w-5 animate-spin" /> Entrando…</> : 'Entrar'}
          </button>
        </form>
      </div>
      <p className="mt-8 text-xs text-slate-500">Laboratorio del INAER · Solo personal autorizado</p>
    </div>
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
    document.title = 'Carga del Excel del Vitros — LabResultados'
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

  if (pedirEntrada) return <Entrar onEntrar={cargarSesion} />

  const subiendo = progreso !== null
  const nombre = sesion?.nombre || sesion?.usuario || ''

  return (
    <div className="flex min-h-screen flex-col bg-[var(--color-bg)]">
      <header className="bg-[var(--color-sidebar)] text-white shadow-lg shadow-black/10">
        <div className="mx-auto flex max-w-4xl items-center gap-4 px-4 py-4 sm:px-6">
          <img src={logoBlanco} alt={ALT_INAER} className="h-9 w-auto sm:h-11" />
          {sesion && (
            <div className="ml-auto flex min-w-0 items-center gap-3">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-emerald-400 to-teal-600 text-sm font-bold">
                {nombre.charAt(0).toUpperCase()}
              </div>
              <span className="hidden truncate text-sm font-medium text-white/80 sm:block">{nombre}</span>
              <button type="button" onClick={salir} title="Salir"
                className="flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm text-white/60 transition hover:bg-white/10 hover:text-white">
                <LogOut className="h-4 w-4" /> <span className="hidden sm:inline">Salir</span>
              </button>
            </div>
          )}
        </div>
      </header>

      <main className="mx-auto w-full max-w-4xl flex-1 space-y-6 px-4 py-8 sm:px-6">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-teal-50 text-teal-600 ring-1 ring-teal-100">
            <FlaskConical className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-xl font-bold tracking-tight text-slate-800">Carga del Excel del Vitros</h1>
            <p className="text-sm text-slate-500">LabResultados · Laboratorio del INAER</p>
          </div>
        </div>

        {errorSesion ? (
          <div className="flex items-start gap-3 rounded-2xl border border-red-200 bg-red-50 p-4 text-red-800">
            <XCircle className="mt-0.5 h-5 w-5 shrink-0" />
            <p>{errorSesion}</p>
          </div>
        ) : !sesion ? (
          <div className="flex items-center gap-2 text-slate-500"><Loader2 className="h-5 w-5 animate-spin" /> Cargando…</div>
        ) : (
          <>
            <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              <p className="mb-5 text-sm text-slate-600">
                Sube el Excel que exportas del sistema del CHMH, sin modificarlo. Los resultados se cargan a
                LabResultados y el laboratorio los revisa antes de entregarlos. Si subes el mismo archivo dos veces,
                no se duplica.
              </p>
              <label
                onDragOver={(e) => { e.preventDefault(); setArrastrando(true) }}
                onDragLeave={() => setArrastrando(false)}
                onDrop={(e) => { e.preventDefault(); setArrastrando(false); elegir(e.dataTransfer.files?.[0]) }}
                className={`flex cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed px-4 py-12 text-center transition ${
                  arrastrando ? 'border-teal-500 bg-teal-50' : archivo ? 'border-emerald-300 bg-emerald-50/50'
                    : 'border-slate-200 bg-slate-50 hover:border-teal-400 hover:bg-teal-50/40'}`}
              >
                <div className={`mb-1 flex h-14 w-14 items-center justify-center rounded-2xl ${archivo ? 'bg-emerald-100 text-emerald-600' : 'bg-white text-teal-600 shadow-sm ring-1 ring-slate-200'}`}>
                  {archivo ? <FileSpreadsheet className="h-7 w-7" /> : <UploadCloud className="h-7 w-7" />}
                </div>
                <span className="font-semibold text-slate-700">{archivo ? archivo.name : 'Arrastra aquí el Excel o haz clic para elegirlo'}</span>
                <span className="text-xs text-slate-400">.xlsx o .xls · máximo {sesion.max_mb} MB</span>
                <input ref={input} type="file" accept=".xlsx,.xls" className="hidden" disabled={subiendo}
                  onChange={(e) => elegir(e.target.files?.[0])} />
              </label>

              {error && <p className="mt-3 text-sm text-red-600">{error}</p>}

              <div className="mt-5 flex justify-end">
                <button type="button" onClick={subir} disabled={!archivo || subiendo}
                  className="flex items-center gap-2 rounded-xl bg-gradient-to-r from-teal-500 to-emerald-500 px-6 py-2.5 font-semibold text-white shadow-lg shadow-teal-500/20 transition hover:from-teal-600 hover:to-emerald-600 disabled:cursor-not-allowed disabled:from-slate-300 disabled:to-slate-300 disabled:shadow-none">
                  {subiendo ? <Loader2 className="h-4 w-4 animate-spin" /> : <UploadCloud className="h-4 w-4" />}
                  {subiendo ? (progreso < 100 ? `Subiendo ${progreso}%` : 'Procesando…') : 'Cargar'}
                </button>
              </div>

              {resultado && <div className="mt-5"><Resultado r={resultado} /></div>}
            </section>

            <section className="rounded-2xl border border-slate-200 bg-white shadow-sm">
              <div className="flex items-center gap-2 border-b border-slate-100 px-6 py-4">
                <Clock className="h-4 w-4 text-slate-400" />
                <h2 className="font-semibold text-slate-800">Tus últimas cargas</h2>
              </div>
              {cargas.length === 0 ? (
                <p className="px-6 py-5 text-sm text-slate-500">Todavía no has cargado archivos desde esta página.</p>
              ) : (
                <ul className="divide-y divide-slate-100 text-sm">
                  {cargas.map((c) => (
                    <li key={c.lote_id} className="flex flex-wrap items-center justify-between gap-2 px-6 py-3">
                      <span className="flex min-w-0 items-center gap-2 text-slate-700">
                        <FileSpreadsheet className="h-4 w-4 shrink-0 text-emerald-500" />
                        <span className="truncate font-medium">{c.archivo}</span>
                      </span>
                      <span className="flex items-center gap-3 text-slate-500">
                        {fecha(c.fecha)}
                        <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${c.con_error > 0 ? 'bg-amber-100 text-amber-700' : 'bg-emerald-100 text-emerald-700'}`}>
                          {c.exitosos}/{c.total} filas{c.con_error > 0 ? ` · ${c.con_error} con error` : ''}
                        </span>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </>
        )}
      </main>

      <footer className="border-t border-slate-200 bg-white">
        <div className="mx-auto flex max-w-4xl flex-col items-center gap-2 px-4 py-6 sm:flex-row sm:justify-between sm:px-6">
          <img src={logoColor} alt={ALT_INAER} className="h-10 w-auto" />
          <p className="text-xs text-slate-400">LabResultados · Laboratorio Clínico</p>
        </div>
      </footer>
    </div>
  )
}
