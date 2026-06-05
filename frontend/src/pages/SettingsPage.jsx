import { useEffect, useState } from "react";
import Sidebar from "../components/Sidebar";
import API from "../services/api";
import { Sliders, Check, ShieldAlert, Save, RefreshCw } from "lucide-react";
import "../styles/dashboard.css";

function SettingsPage() {
  const [confidenceThreshold, setConfidenceThreshold] = useState(0.25);
  const [cameraIndex, setCameraIndex] = useState(0);
  const [availableCameras, setAvailableCameras] = useState([]);
  const [loadingCameras, setLoadingCameras] = useState(false);
  const [enableAlerts, setEnableAlerts] = useState(true);
  const [alertSound, setAlertSound] = useState(true);
  const [alertThreshold, setAlertThreshold] = useState(0.70);
  const [theme, setTheme] = useState("dark");

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [success, setSuccess] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    const fetchSettings = async () => {
      try {
        const res = await API.get("/api/settings");
        const s = res.data;
        setConfidenceThreshold(s.confidence_threshold);
        setCameraIndex(s.camera_index);
        setEnableAlerts(s.enable_alerts);
        setAlertSound(s.alert_sound);
        setAlertThreshold(s.alert_threshold);
        setTheme(s.theme);
      } catch (err) {
        console.error("Failed to load settings:", err);
        setError("Could not load configuration parameters from server.");
      } finally {
        setLoading(false);
      }
    };
    fetchSettings();
  }, []);

  useEffect(() => {
    const fetchCameras = async () => {
      setLoadingCameras(true);
      try {
        const res = await API.get("/api/live/cameras");
        setAvailableCameras(Array.isArray(res.data) ? res.data : []);
      } catch (err) {
        console.error("Failed to load camera list:", err);
        setAvailableCameras([]);
      } finally {
        setLoadingCameras(false);
      }
    };
    fetchCameras();
  }, []);

  const refreshCameras = async () => {
    setLoadingCameras(true);
    try {
      const res = await API.get("/api/live/cameras");
      setAvailableCameras(Array.isArray(res.data) ? res.data : []);
    } catch (err) {
      console.error("Failed to refresh camera list:", err);
      setError("Could not refresh available camera devices.");
    } finally {
      setLoadingCameras(false);
    }
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setError("");
    setSuccess("");
    setSaving(true);

    try {
      await API.put("/api/settings", {
        confidence_threshold: confidenceThreshold,
        camera_index: cameraIndex,
        enable_alerts: enableAlerts,
        alert_sound: alertSound,
        alert_threshold: alertThreshold,
        theme: theme
      });
      setSuccess("Configuration settings saved successfully.");
      
      // Update global body attribute for theme if necessary
      document.body.className = `theme-${theme}`;
      
    } catch (err) {
      console.error("Failed to save settings:", err);
      setError("Failed to save settings changes to the database.");
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="operator-page">
        <Sidebar />
        <div className="main-content" style={{ display: "flex", justifyContent: "center", alignItems: "center" }}>
          <h2>Loading Configuration Parameters...</h2>
        </div>
      </div>
    );
  }

  return (
    <div className="operator-page">
      <Sidebar />

      <div className="main-content">
        <h1>
          <Sliders size={28} color="#06b6d4" />
          <span>System Settings</span>
        </h1>

        {success && (
          <div className="glass-card" style={{ background: "rgba(16, 185, 129, 0.15)", borderColor: "var(--color-success)", marginBottom: "24px", display: "flex", alignItems: "center", gap: "12px" }}>
            <Check size={20} color="var(--color-success)" />
            <span style={{ color: "var(--color-success)", fontSize: "14px", fontWeight: "500" }}>{success}</span>
          </div>
        )}
        {error && (
          <div className="glass-card" style={{ background: "rgba(244, 63, 94, 0.15)", borderColor: "var(--color-danger)", marginBottom: "24px", display: "flex", alignItems: "center", gap: "12px" }}>
            <ShieldAlert size={20} color="var(--color-danger)" />
            <span style={{ color: "var(--color-danger)", fontSize: "14px", fontWeight: "500" }}>{error}</span>
          </div>
        )}

        <form onSubmit={handleSave} className="glass-card settings-group">
          <h3 style={{ fontSize: "16px", color: "white", marginBottom: "16px", borderBottom: "1px solid rgba(255,255,255,0.05)", paddingBottom: "12px" }}>
            AI Inference Tuning
          </h3>

          {/* Confidence Slider */}
          <div className="settings-item">
            <label>YOLO Detection Confidence Threshold</label>
            <div className="slider-container">
              <input 
                type="range" 
                min="0.05" 
                max="1.0" 
                step="0.05" 
                value={confidenceThreshold} 
                onChange={(e) => setConfidenceThreshold(parseFloat(e.target.value))}
              />
              <span className="slider-val">{(confidenceThreshold * 100).toFixed(0)}%</span>
            </div>
            <span style={{ fontSize: "12px", color: "var(--text-muted)" }}>
              Minimum confidence percentage required to highlight a defect on-screen.
            </span>
          </div>

          <h3 style={{ fontSize: "16px", color: "white", marginBottom: "8px", borderBottom: "1px solid rgba(255,255,255,0.05)", paddingBottom: "12px", marginTop: "16px" }}>
            Hardware Integration
          </h3>

          {/* Camera Selection */}
          <div className="settings-item">
            <label>Detected Camera Device Index</label>
            <select 
              className="input-field"
              value={cameraIndex}
              onChange={(e) => setCameraIndex(parseInt(e.target.value))}
              style={{ width: "100%", background: "#080c14", cursor: "pointer" }}
            >
              {availableCameras.length > 0 ? (
                availableCameras.map((cam) => (
                  <option key={cam.index} value={cam.index}>
                    Camera {cam.index} {cam.opened ? (cam.has_frame ? "- available" : "- open, no frame") : "- unavailable"}
                  </option>
                ))
              ) : (
                <option value="0">Camera 0 - default device</option>
              )}
            </select>
            <div style={{ display: "flex", justifyContent: "space-between", gap: "12px", alignItems: "center", marginTop: "8px" }}>
              <span style={{ fontSize: "12px", color: "var(--text-muted)" }}>
                {loadingCameras
                  ? "Refreshing detected camera devices..."
                  : "Pick the camera the OS actually exposes. Use Refresh if you plug in an external camera after this page is open."}
              </span>
              <button
                type="button"
                onClick={refreshCameras}
                className="btn-secondary"
                style={{ padding: "8px 12px", minWidth: "fit-content" }}
              >
                <RefreshCw size={16} />
                <span>Refresh</span>
              </button>
            </div>
          </div>

          <h3 style={{ fontSize: "16px", color: "white", marginBottom: "8px", borderBottom: "1px solid rgba(255,255,255,0.05)", paddingBottom: "12px", marginTop: "16px" }}>
            Alarms & Compliance Toggles
          </h3>

          {/* Enable Alerts */}
          <div className="settings-row">
            <label>
              <span>Enable Warning Overlay Alerts</span>
              <span>Display red alerts and blink screen when defects occur.</span>
            </label>
            <label className="switch">
              <input 
                type="checkbox" 
                checked={enableAlerts}
                onChange={(e) => setEnableAlerts(e.target.checked)}
              />
              <span className="slider-switch"></span>
            </label>
          </div>

          {/* Enable Sounds */}
          <div className="settings-row">
            <label>
              <span>Enable Warning Alarm Sound Beeps</span>
              <span>Play warning audio alert on defect frames using Web Audio.</span>
            </label>
            <label className="switch">
              <input 
                type="checkbox" 
                checked={alertSound}
                onChange={(e) => setAlertSound(e.target.checked)}
              />
              <span className="slider-switch"></span>
            </label>
          </div>

          {/* Alarm Trigger Threshold Slider */}
          <div className="settings-item" style={{ marginTop: "12px" }}>
            <label>Alarm Trigger Threshold Confidence</label>
            <div className="slider-container">
              <input 
                type="range" 
                min="0.30" 
                max="1.0" 
                step="0.05" 
                value={alertThreshold} 
                onChange={(e) => setAlertThreshold(parseFloat(e.target.value))}
              />
              <span className="slider-val">{(alertThreshold * 100).toFixed(0)}%</span>
            </div>
            <span style={{ fontSize: "12px", color: "var(--text-muted)" }}>
              Alarms will trigger and audio will sound if a defect is found exceeding this specific confidence rating.
            </span>
          </div>

          <h3 style={{ fontSize: "16px", color: "white", marginBottom: "8px", borderBottom: "1px solid rgba(255,255,255,0.05)", paddingBottom: "12px", marginTop: "16px" }}>
            Visual Branding
          </h3>

          {/* Theme Settings */}
          <div className="settings-item">
            <label>Interface Theme Selection</label>
            <select 
              className="input-field"
              value={theme}
              onChange={(e) => setTheme(e.target.value)}
              style={{ width: "100%", background: "#080c14", cursor: "pointer" }}
            >
              <option value="dark">Dark Industrial (Cyber Slate Theme)</option>
              <option value="cyberpunk">Cybernetic Neon (Vibrant Glow Accent)</option>
              <option value="light">Light Industrial (Clean Lab Room)</option>
            </select>
          </div>

          <button 
            type="submit" 
            className="btn-primary" 
            style={{ width: "fit-content", alignSelf: "flex-end", marginTop: "24px" }}
            disabled={saving}
          >
            <Save size={18} />
            <span>{saving ? "Saving Changes..." : "Save Settings"}</span>
          </button>
        </form>
      </div>
    </div>
  );
}

export default SettingsPage;
