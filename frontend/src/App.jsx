import { Routes, Route } from "react-router-dom";

import Login from "./pages/Login";
import ModeSelection from "./pages/ModeSelection";

import OperatorDashboard from "./pages/OperatorDashboard";
import UploadDXF from "./pages/UploadDXF";
import LiveInspection from "./pages/LiveInspection";
import Analysis from "./pages/Analysis";
import DownloadLogs from "./pages/DownloadLogs";

import ManagerDashboard from "./pages/ManagerDashboard";

import AdminLogin from "./pages/AdminLogin";
import AdminDashboard from "./pages/AdminDashboard";

import LogManagement from "./pages/LogManagement";
import ToleranceSettings from "./pages/ToleranceSettings";
import FeatureEnhancement from "./pages/FeatureEnhancement";

import ModelManagement from "./pages/ModelManagement";
import SettingsPage from "./pages/SettingsPage";

function App() {
  return (
    <Routes>

      <Route path="/" element={<Login />} />

      <Route
        path="/mode-selection"
        element={<ModeSelection />}
      />

      <Route
        path="/operator"
        element={<OperatorDashboard />}
      />

      <Route
        path="/upload"
        element={<UploadDXF />}
      />

      <Route
        path="/live"
        element={<LiveInspection />}
      />

      <Route
        path="/analysis"
        element={<Analysis />}
      />

      <Route
        path="/logs"
        element={<DownloadLogs />}
      />

      <Route
        path="/manager"
        element={<ManagerDashboard />}
      />

      <Route
        path="/admin-login"
        element={<AdminLogin />}
      />

      <Route
        path="/admin-dashboard"
        element={<AdminDashboard />}
      />

      <Route
        path="/log-management"
        element={<LogManagement />}
      />

      <Route
        path="/tolerance-settings"
        element={<ToleranceSettings />}
      />

      <Route
        path="/feature-enhancement"
        element={<FeatureEnhancement />}
      />

      <Route
        path="/models"
        element={<ModelManagement />}
      />

      <Route
        path="/settings"
        element={<SettingsPage />}
      />

    </Routes>
  );
}

export default App;