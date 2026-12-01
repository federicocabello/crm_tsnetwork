import React from "react";
import ReactDOM from "react-dom/client";
import "./index.css";

import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { AuthProvider } from "./auth/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";

import Login from "./components/Login";
import Inicio from "./pages/Inicio";
import Configuracion from "./pages/Configuracion";
import NuevoRegistro from "./pages/NuevoRegistro";
import Inventario from "./pages/Inventario";
import Reclutamiento from "./pages/Reclutamiento";
import PerfilTecnico from "./pages/PerfilTecnico";

import ProtectedRoute from "./auth/ProtectedRoute";
import RoleRoute from "./auth/RoleRoute";
import Layout from "./components/Layout";
import Cliente from "./pages/Cliente";
import Pagos from "./pages/PagosFacturacion";
import Registros from "./pages/Registros";
import MisTareasTecnico from "./pages/MisTareasTecnico";
import TareasResumen from "./pages/TareasResumen";
import Tareas from "./pages/Tareas";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ThemeProvider>
      <AuthProvider>
        <BrowserRouter>
        <Routes>
          {/* Login */}
          <Route path="/login" element={<Login />} />

          {/* Reclutamiento (Publico) */}
          <Route path="/reclutamiento" element={<Reclutamiento />} />

          {/* Perfil Tecnico */}
          <Route
            path="/perfil-tecnico"
            element={
              <RoleRoute allow={["tecnico", "administrador", "superadmin"]}>
                <Layout>
                  <PerfilTecnico />
                </Layout>
              </RoleRoute>
            }
          />

          <Route
            path="/inicio"
            element={
              <ProtectedRoute>
                <Layout>
                  <Inicio />
                </Layout>
              </ProtectedRoute>
            }
          />

          <Route
            path="/configuracion"
            element={
              <RoleRoute allow={["administrador", "superadmin"]}>
                <Layout>
                  <Configuracion />
                </Layout>
              </RoleRoute>
            }
          />

          <Route
            path="/nuevo-registro"
            element={
              <RoleRoute allow={["administrador", "superadmin", "moderador", "usuario"]}>
                <Layout>
                  <NuevoRegistro />
                </Layout>
              </RoleRoute>
            }
          />

          <Route
            path="/inventario"
            element={
              <RoleRoute allow={["administrador", "superadmin"]}>
                <Layout>
                  <Inventario />
                </Layout>
              </RoleRoute>
            }
          />

          <Route
            path="/clientes/:idCliente"
            element={
              <ProtectedRoute>
                <Layout>
                  <Cliente />
                </Layout>
              </ProtectedRoute>
            }
          />

          <Route
            path="/pagos"
            element={
              <RoleRoute allow={["administrador", "superadmin", "moderador", "usuario"]}>
                <Layout>
                  <Pagos />
                </Layout>
              </RoleRoute>
            }
          />

          <Route
            path="/registros"
            element={
              <ProtectedRoute>
                <Layout>
                  <Registros />
                </Layout>
              </ProtectedRoute>
            }
          />
          <Route
            path="/tareas"
            element={
              <ProtectedRoute>
                <Layout>
                  <Tareas />
                </Layout>
              </ProtectedRoute>
            }
          />
          <Route
            path="/tareas-programadas"
            element={
              <RoleRoute allow={["usuario", "moderador", "administrador", "superadmin"]}>
                <Layout>
                  <TareasResumen />
                </Layout>
              </RoleRoute>
            }
          />
          <Route
            path="/mis-tareas"
            element={
              <ProtectedRoute>
                <Layout>
                  <MisTareasTecnico />
                </Layout>
              </ProtectedRoute>
            }
          />
          {/* Default */}
          <Route path="/" element={<Navigate to="/inicio" replace />} />
          <Route path="*" element={<Navigate to="/inicio" replace />} />
        </Routes>
        </BrowserRouter>
      </AuthProvider>
    </ThemeProvider>
  </React.StrictMode>,
);
