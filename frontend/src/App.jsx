import { Routes, Route, Navigate } from 'react-router'
import ProtectedRoute from './components/ProtectedRoute.jsx'
import LoginPage from './pages/LoginPage.jsx'
import DashboardPage from './pages/DashboardPage.jsx'
import UploadPage from './pages/UploadPage.jsx'
import ResultadosPage from './pages/ResultadosPage.jsx'
import EnviosPage from './pages/EnviosPage.jsx'
import CatalogoPage from './pages/CatalogoPage.jsx'
import PerfilesPage from './pages/PerfilesPage.jsx'
import PerfilIndividualPage from './pages/PerfilIndividualPage.jsx'
import NuevoPacientePage from './pages/NuevoPacientePage.jsx'
import QuimicosPage from './pages/QuimicosPage.jsx'
import UsuariosPage from './pages/UsuariosPage.jsx'
import ReportesExcelPage from './pages/ReportesExcelPage.jsx'
import CampanasPage from './pages/CampanasPage.jsx'
import EgoPage from './pages/EgoPage.jsx'
import CitasPage from './pages/CitasPage.jsx'
import MuestrasPage from './pages/MuestrasPage.jsx'
import EquipoUc1000Page from './pages/EquipoUc1000Page.jsx'
import RegistroPublicoPage from './pages/RegistroPublicoPage.jsx'
import SeguimientoPublicoPage from './pages/SeguimientoPublicoPage.jsx'
import CargaVitrosPage from './pages/CargaVitrosPage.jsx'

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/registro" element={<RegistroPublicoPage />} />
      <Route path="/seguimiento" element={<SeguimientoPublicoPage />} />
      <Route path="/carga-vitros" element={<CargaVitrosPage />} />
      <Route
        path="/"
        element={
          <ProtectedRoute>
            <DashboardPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/upload"
        element={
          <ProtectedRoute>
            <UploadPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/resultados"
        element={
          <ProtectedRoute>
            <ResultadosPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/envios"
        element={
          <ProtectedRoute>
            <EnviosPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/catalogo"
        element={
          <ProtectedRoute>
            <CatalogoPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/citas"
        element={
          <ProtectedRoute>
            <CitasPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/equipo-uc1000"
        element={
          <ProtectedRoute>
            <EquipoUc1000Page />
          </ProtectedRoute>
        }
      />
      <Route
        path="/muestras"
        element={
          <ProtectedRoute>
            <MuestrasPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/ego"
        element={
          <ProtectedRoute>
            <EgoPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/campanas"
        element={
          <ProtectedRoute>
            <CampanasPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/perfiles"
        element={
          <ProtectedRoute>
            <PerfilesPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/perfiles/nuevo"
        element={
          <ProtectedRoute>
            <NuevoPacientePage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/perfiles/:id"
        element={
          <ProtectedRoute>
            <PerfilIndividualPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/quimicos"
        element={
          <ProtectedRoute>
            <QuimicosPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/usuarios"
        element={
          <ProtectedRoute>
            <UsuariosPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/reportes-excel"
        element={
          <ProtectedRoute>
            <ReportesExcelPage />
          </ProtectedRoute>
        }
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
