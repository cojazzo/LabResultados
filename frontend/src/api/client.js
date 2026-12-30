import axios from 'axios'

const client = axios.create({
  baseURL: '/api',
  headers: { 'Content-Type': 'application/json' },
})

// ── Request interceptor: attach Bearer token ──────────────────────
client.interceptors.request.use((config) => {
  const token = localStorage.getItem('lab_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// ── Response interceptor: redirect on 401 ─────────────────────────
client.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err.response?.status === 401 && !err.config?.url?.includes('/auth/login')) {
      localStorage.removeItem('lab_token')
      if (window.location.pathname !== '/login') {
        window.location.href = '/login'
      }
    }
    return Promise.reject(err)
  },
)

// ── Auth ───────────────────────────────────────────────────────────
export const login = (username, password) =>
  client.post('/auth/login', new URLSearchParams({ username, password }), {
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
  })

export const getMe = () => client.get('/auth/me')

// ── Upload / Lotes ────────────────────────────────────────────────
export const uploadExcel = (files) => {
  const fd = new FormData()
  files.forEach((f) => fd.append('files', f))
  return client.post('/upload/excel', fd, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export const uploadTamizajeExcel = (files, campanaId = null) => {
  const fd = new FormData()
  files.forEach((f) => fd.append('files', f))
  let url = '/upload/tamizaje'
  if (campanaId) url += `?campana_id=${campanaId}`
  return client.post(url, fd, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export const uploadSecundarias = (files, campanaId) => {
  const fd = new FormData()
  files.forEach((f) => fd.append('files', f))
  return client.post(`/upload/secundarias?campana_id=${campanaId}`, fd, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export const uploadUC1000 = (files) => {
  const fd = new FormData()
  files.forEach((f) => fd.append('files', f))
  return client.post('/upload/uc1000', fd, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export const getLotes = (page = 1) =>
  client.get('/upload/lotes', { params: { page } })

export const getLote = (id) => client.get(`/upload/lotes/${id}`)

// ── Resultados ────────────────────────────────────────────────────
export const getResultados = (filters = {}) =>
  client.get('/resultados', { params: filters })

export const getResultado = (id) => client.get(`/resultados/${id}`)

// ── Pacientes ─────────────────────────────────────────────────────
export const getPacientes = (search = '') =>
  client.get('/pacientes', { params: { search } })

export const getPacienteResultados = (id) =>
  client.get(`/pacientes/${id}/resultados`)

// ── Reportes ──────────────────────────────────────────────────────
export const generarReporte = (data) =>
  client.post('/reportes/generar', data)

export const getNotaReporte = (pacienteId, fechaToma) =>
  client.get('/reportes/nota', { params: { paciente_id: pacienteId, fecha_toma: fechaToma } })

export const generarMasivo = (data) =>
  client.post('/reportes/generar-masivo', data)

export const getReportes = (page = 1) =>
  client.get('/reportes', { params: { page } })

export const descargarReporte = (id) =>
  client.get(`/reportes/${id}/descargar`, { responseType: 'blob' })

export const exportarReporteExcel = (fechaInicio, fechaFin, campos, pruebaIds, campanaId) => {
  const params = {}
  if (fechaInicio) params.fecha_inicio = fechaInicio
  if (fechaFin) params.fecha_fin = fechaFin
  if (campos && campos.length > 0) params.campos = campos.join(',')
  if (pruebaIds && pruebaIds.length > 0) params.prueba_ids = pruebaIds.join(',')
  if (campanaId) params.campana_id = campanaId
  return client.get('/reportes/exportar-excel', { params, responseType: 'blob' })
}

export const descargarTemplateExcel = () =>
  client.get('/upload/template-excel', { responseType: 'blob' })

// ── Envíos ────────────────────────────────────────────────────────

export const enviarEmail = (data) =>
  client.post('/envios/email', data)

export const enviarWhatsapp = (data) =>
  client.post('/envios/whatsapp', data)

export const getEnvios = (filters = {}) =>
  client.get('/envios', { params: filters })

export const reintentarEnvio = (id) =>
  client.post(`/envios/${id}/reintentar`)

// ── Dashboard ─────────────────────────────────────────────────────
export const getDashboardResumen = (filters = {}) =>
  client.get('/dashboard/resumen', { params: filters })

export const getDashboardTendencia = (params = {}) =>
  client.get('/dashboard/tendencia', { params })

export const getDashboardAnormales = (params = {}) =>
  client.get('/dashboard/anormales', { params })

export const getDashboardRiesgoKdigo = (params = {}) =>
  client.get('/dashboard/riesgo-kdigo', { params })

export const getDashboardTopPruebas = (limit = 10, params = {}) =>
  client.get('/dashboard/top-pruebas', { params: { limit, ...params } })

export const getDashboardRecientes = (limit = 15) =>
  client.get('/dashboard/recientes', { params: { limit } })

export const getDashboardMapaHexbin = () =>
  client.get('/dashboard/mapa-hexbin')

export const geocodificarPacientes = () =>
  client.post('/dashboard/geocodificar')

// ── Catálogo ──────────────────────────────────────────────────────
export const getPruebas = () => client.get('/catalogo/pruebas')

export const createPrueba = (data) =>
  client.post('/catalogo/pruebas', data)

export const updatePrueba = (id, data) =>
  client.put(`/catalogo/pruebas/${id}`, data)


// ── Campañas ────────────────────────────────────────────────────────
export const getCampanas = (filters = {}) => client.get('/campanas', { params: filters })
export const getCampana = (id) => client.get(`/campanas/${id}`)
export const createCampana = (data) => client.post('/campanas', data)
export const updateCampana = (id, data) => client.patch(`/campanas/${id}`, data)
export const getCampanaPacientes = (id, params = {}) => client.get(`/campanas/${id}/pacientes`, { params })
export const descargarReportesPdfCampana = (id) =>
  client.get(`/campanas/${id}/reportes-pdf`, { responseType: 'blob' })
export const getCampanasStatsPorOrigen = () => client.get('/campanas/stats/por-origen')

// ── Químicos ──────────────────────────────────────────────────────
export const getQuimicos = () => client.get('/quimicos')
export const getQuimicosActivos = () => client.get('/quimicos/activos')
export const createQuimico = (data) => client.post('/quimicos', data)
export const updateQuimico = (id, data) => client.put(`/quimicos/${id}`, data)

// ── Usuarios (admin) ──────────────────────────────────────────────
export const getUsuarios = () => client.get('/auth/users')
export const createUsuario = (data) => client.post('/auth/register', data)
export const updateUsuario = (id, data) => client.put(`/auth/users/${id}`, data)
export const toggleUsuarioActivo = (id) => client.patch(`/auth/users/${id}/toggle-active`)

export default client

// ── Examen General de Orina (EGO) ─────────────────────────────────
export const getEgoCampos = () => client.get('/ego/campos')

export const getEgoPendientes = (fecha) =>
  client.get('/ego/pendientes', { params: fecha ? { fecha } : {} })

export const getEgo = (pacienteId, fechaToma) =>
  client.get('/ego', { params: { paciente_id: pacienteId, fecha_toma: fechaToma } })

export const guardarEgo = (data) => client.put('/ego', data)

export const descargarFormatoEgo = () => client.get('/ego/formato', { responseType: 'blob' })
export const descargarEgoPdf = (id) =>
  client.get(`/ego/${id}/pdf`, { responseType: 'blob' })

// ── Citas de toma y seguimiento de muestras ───────────────────────
export const getCitasCatalogo = () => client.get('/citas/catalogo')
export const getCitas = (params = {}) => client.get('/citas', { params })
export const crearCita = (data) => client.post('/citas', data)
export const actualizarCita = (id, data) => client.patch(`/citas/${id}`, data)
export const registrarLlegada = (id, data = {}) => client.post(`/citas/${id}/llegada`, data)
export const getEtiquetasCita = (id, params = {}) =>
  client.get(`/citas/${id}/etiquetas`, { params, responseType: 'blob' })
export const cerrarDiaCitas = (fecha) => client.post('/citas/cerrar-dia', null, { params: { fecha } })
export const getIndicadoresCitas = (params = {}) => client.get('/citas/indicadores', { params })

export const getFranjas = () => client.get('/agenda/franjas')
export const guardarFranjas = (franjas) => client.put('/agenda/franjas', franjas)
export const getReglasAutorregistro = () => client.get('/agenda/autorregistro')
export const guardarReglasAutorregistro = (reglas) => client.put('/agenda/autorregistro', reglas)
export const getDisponibilidad = (params = {}) => client.get('/agenda/disponibilidad', { params })

export const escanearMuestra = (codigo, accion) => client.post('/muestras/escaneo', { codigo, accion })
export const registrarIncidencia = (id, data) => client.post(`/muestras/${id}/incidencia`, data)
export const getSeguimientoMuestras = (dias = 14) => client.get('/muestras/seguimiento', { params: { dias } })
export const getHistorialMuestra = (codigo) => client.get(`/muestras/${encodeURIComponent(codigo)}/historial`)

// ── Autorregistro ─────────────────────────────────────────────────
export const getPreregistroCita = (citaId) => client.get(`/citas/${citaId}/preregistro`)
export const revisarPreregistroCita = (citaId, campos, asignarCurp = false) =>
  client.post(`/citas/${citaId}/preregistro/revisar`, { campos, asignar_curp: asignarCurp })

// API pública (sin sesión): no usa el cliente con token ni redirige al login
const publico = axios.create({ baseURL: '/api/publico', headers: { 'Content-Type': 'application/json' } })
export const getOpcionesRegistro = () => publico.get('/registro/opciones')
export const getDisponibilidadRegistro = () => publico.get('/registro/disponibilidad')
export const enviarRegistro = (data) => publico.post('/registro', data)
export const getOpcionesSeguimiento = () => publico.get('/seguimiento/opciones')
export const verificarSeguimiento = (data) => publico.post('/seguimiento/verificar', data)
export const getDisponibilidadSeguimiento = (consulta) => publico.get('/seguimiento/disponibilidad', { params: { consulta } })
export const agendarSeguimiento = (data) => publico.post('/seguimiento', data)

// ── Equipos en línea (UC-1000) ────────────────────────────────────
export const getLecturasEquipo = (params) => client.get('/equipos/lecturas', { params })
export const aplicarLecturaEquipo = (id, identificacion) =>
  client.post(`/equipos/lecturas/${id}/aplicar`, identificacion ? { identificacion } : {})
export const rechazarLecturaEquipo = (id, motivo) => client.post(`/equipos/lecturas/${id}/rechazar`, { motivo })

// Página de carga del Vitros (subdominio propio): sesión propia (químicos), distinta de la del panel
const TOKEN_CARGA_VITROS = 'carga_vitros_token'
export const getTokenCargaVitros = () => sessionStorage.getItem(TOKEN_CARGA_VITROS)
export const salirCargaVitros = () => sessionStorage.removeItem(TOKEN_CARGA_VITROS)
const cargaVitros = axios.create({ baseURL: '/api/carga-vitros' })
cargaVitros.interceptors.request.use((config) => {
  const token = getTokenCargaVitros()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})
export const entrarCargaVitros = async (usuario, contrasena) => {
  const r = await cargaVitros.post('/entrar', { usuario, contrasena })
  sessionStorage.setItem(TOKEN_CARGA_VITROS, r.data.token)
  return r
}
export const getSesionCargaVitros = () => cargaVitros.get('/sesion')
export const getCargasVitros = () => cargaVitros.get('/cargas')
export const subirExcelVitros = (archivo, onUploadProgress) => {
  const datos = new FormData()
  datos.append('archivo', archivo)
  return cargaVitros.post('/subir', datos, { onUploadProgress })
}
