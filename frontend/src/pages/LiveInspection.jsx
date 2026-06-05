import { useEffect, useState, useRef } from "react";
import Sidebar from "../components/Sidebar";
import API from "../services/api";
import { Shield, ShieldAlert, Video, AlertTriangle, Image as ImageIcon, Play, Square, Box } from "lucide-react";
import "../styles/dashboard.css";

function LiveInspection() {
  const [status, setStatus] = useState("Normal");
  const [defects, setDefects] = useState([]);
  const [defectCount, setDefectCount] = useState(0);
  const [fps, setFps] = useState(0);
  const [snapshots, setSnapshots] = useState([]);
  const [alertSound, setAlertSound] = useState(true);
  const [alertThreshold, setAlertThreshold] = useState(0.70);
  const [tolerance, setTolerance] = useState(1.0);
  const [isAlertActive, setIsAlertActive] = useState(false);
  const [isStreamConnected, setIsStreamConnected] = useState(false);
  const [liveWidth, setLiveWidth] = useState(0);
  const [liveHeight, setLiveHeight] = useState(0);
  const [liveDepth, setLiveDepth] = useState(null);
  const [metrology, setMetrology] = useState(null);
  const [inspectionReport, setInspectionReport] = useState(null);
  const [calibrationStatus, setCalibrationStatus] = useState("");
  const [activeCad, setActiveCad] = useState({
    filename: "None",
    specs: [],
    features: [],
    featureCount: 0
  });
  const [activeModelName, setActiveModelName] = useState("No active model");

  const socketRef = useRef(null);
  const lastBeepTimeRef = useRef(0);

  // Fetch settings on mount
  useEffect(() => {
    const fetchSettings = async () => {
      try {
        const res = await API.get("/api/settings");
        setAlertSound(res.data.alert_sound);
        setAlertThreshold(res.data.alert_threshold);
        if (res.data.dimension_tolerance_mm !== undefined) {
          setTolerance(res.data.dimension_tolerance_mm);
        }
      } catch (err) {
        console.error("Failed to load settings: ", err);
      }
    };
    
    // Fetch last few defective detections as initial snapshots
    const fetchRecentSnapshots = async () => {
      try {
        const res = await API.get("/api/detections?status=Defective&limit=6");
        const list = res.data
          .filter(d => d.image_path)
          .map(d => ({
            id: d.id,
            image_path: d.image_path,
            timestamp: new Date(d.timestamp).toLocaleTimeString()
          }));
        setSnapshots(list);
      } catch (err) {
        console.error("Failed to load recent snapshots: ", err);
      }
    };

    const fetchLatestCad = async () => {
      try {
        const res = await API.get("/api/cad-files/active");
        if (res.data && !res.data.error) {
          const latest = res.data;
          const cadReference = latest.cad_reference || {};
          setActiveCad({
            filename: latest.filename || "None",
            specs: cadReference.specs || [],
            features: cadReference.features || [],
            featureCount: cadReference.feature_count || cadReference.features?.length || 0
          });
        }
      } catch (err) {
        console.error("Failed to load CAD files: ", err);
      }
    };

    const fetchActiveModel = async () => {
      try {
        const res = await API.get("/api/models");
        const active = res.data.find((model) => model.is_active);
        setActiveModelName(active ? active.name : "No active model");
      } catch (err) {
        console.error("Failed to load model files: ", err);
      }
    };

    fetchSettings();
    fetchRecentSnapshots();
    fetchLatestCad();
    fetchActiveModel();
  }, []);

  // Web Audio API beep synthesizer
  const triggerAudioBeep = () => {
    const now = Date.now();
    // Throttle beep sound to once every 1.5 seconds
    if (now - lastBeepTimeRef.current < 1500) return;
    lastBeepTimeRef.current = now;

    try {
      const audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();

      osc.type = "sawtooth";
      osc.frequency.setValueAtTime(660, audioCtx.currentTime); // Low warning pitch
      gain.gain.setValueAtTime(0.12, audioCtx.currentTime);

      osc.connect(gain);
      gain.connect(audioCtx.destination);

      osc.start();
      osc.stop(audioCtx.currentTime + 0.25); // Beep for 250ms
    } catch (e) {
      console.warn("Audio alarm blocked or unsupported by browser: ", e);
    }
  };

  const formatSpecValue = (spec) => {
    if (spec.value === null || spec.value === undefined || spec.value === "") return "---";
    const value = typeof spec.value === "number" ? spec.value.toFixed(Number.isInteger(spec.value) ? 0 : 2) : spec.value;
    return `${value}${spec.unit ? ` ${spec.unit}` : ""}`;
  };

  const referenceRows = activeCad.specs?.length
    ? activeCad.specs
    : (metrology?.expected_features || []).slice(0, 10).map((feature) => ({
        label: feature.name || feature.type,
        value: feature.diameter_mm ?? feature.radius_mm ?? feature.count ?? "---",
        unit: feature.diameter_mm || feature.radius_mm ? "mm" : ""
      }));

  const calibrateFromCad = async () => {
    setCalibrationStatus("Calibrating...");
    try {
      const res = await API.post("/api/live/calibrate-from-cad");
      const scale = res.data.mm_per_pixel ? res.data.mm_per_pixel.toFixed(4) : "saved";
      setCalibrationStatus(`Scale ${scale} mm/px`);
    } catch (err) {
      const message = err.response?.data?.error || "Calibration failed";
      setCalibrationStatus(message);
    }
  };

  // WebSocket connection for live telemetry
  useEffect(() => {
    if (!isStreamConnected) return;

    const wsUrl = `ws://${window.location.hostname}:8000/api/live/ws/live-metrics`;
    const socket = new WebSocket(wsUrl);
    socketRef.current = socket;

    socket.onopen = () => {
      console.log("Telemetry WebSocket connected");
    };

    socket.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        setStatus(data.status);
        setDefects(data.defects || []);
        setDefectCount(data.count || 0);
        setFps(data.fps || 0);
        setLiveWidth(data.width || 0);
        setLiveHeight(data.height || 0);
        setLiveDepth(data.depth ?? null);
        setMetrology(data.metrology || null);
        setInspectionReport(data.inspection_report || null);

        const isHighConfDefect = data.high_conf_alert;
        setIsAlertActive(isHighConfDefect);

        if (isHighConfDefect && alertSound) {
          triggerAudioBeep();
        }

        // Add to snapshot gallery if a new snapshot is generated
        if (data.snapshot) {
          const snapshotUrl = `http://${window.location.hostname}:8000/${data.snapshot}`;
          
          setSnapshots(prev => {
            // Avoid duplicate additions
            if (prev.some(s => s.image_path.includes(data.snapshot))) return prev;
            
            const newSnap = {
              id: Date.now(),
              image_path: data.snapshot,
              timestamp: new Date().toLocaleTimeString()
            };
            return [newSnap, ...prev].slice(0, 6);
          });
        }
      } catch (err) {
        console.error("Telemetry parsing error: ", err);
      }
    };

    socket.onerror = (err) => {
      console.error("Telemetry WebSocket error: ", err);
    };

    socket.onclose = () => {
      console.log("Telemetry WebSocket closed");
    };

    // Send keep-alive heartbeats to prevent websocket timeouts
    const pingInterval = setInterval(() => {
      if (socket.readyState === WebSocket.OPEN) {
        socket.send("ping");
      }
    }, 5000);

    return () => {
      clearInterval(pingInterval);
      if (socket) socket.close();
    };
  }, [alertSound, alertThreshold, isStreamConnected]);

  return (
    <div className="operator-page">
      <Sidebar />

      <div className="main-content">
        <h1>
          <Video size={28} color="#06b6d4" />
          <span>Real-Time AI Quality Inspection</span>
        </h1>

        {isAlertActive && (
          <div 
            className="glass-card" 
            style={{ 
              background: "rgba(244, 63, 94, 0.15)", 
              borderColor: "var(--color-danger)",
              marginBottom: "24px",
              display: "flex",
              alignItems: "center",
              gap: "16px"
            }}
          >
            <ShieldAlert size={36} color="var(--color-danger)" style={{ animation: "pulse 1.2s infinite" }} />
            <div>
              <h3 style={{ color: "var(--color-danger)", fontSize: "18px", fontWeight: "bold" }}>DEFECT DETECTED: ALERT TRIGGERED</h3>
              <p style={{ color: "var(--text-secondary)", fontSize: "14px" }}>
                Active component inspected contains defects exceeding confidence threshold. System logging initiated.
              </p>
            </div>
          </div>
        )}

        <div className="live-grid">
          {/* Left panel: Camera stream */}
          <div className="camera-box">
            {!isStreamConnected ? (
              <div className="glass-card" style={{ display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", minHeight: "360px", gap: "16px", background: "rgba(0,0,0,0.3)" }}>
                <Video size={48} color="var(--text-muted)" />
                <h3 style={{ color: "white" }}>Stream Disconnected</h3>
                <p style={{ color: "var(--text-muted)", fontSize: "14px", textAlign: "center", maxWidth: "300px" }}>
                  Connect to the camera stream to begin live AI inspection.
                </p>
                <button className="btn-primary" onClick={() => setIsStreamConnected(true)}>
                  <Play size={18} />
                  <span>Connect Stream</span>
                </button>
              </div>
            ) : (
              <div className={`camera-feed ${isAlertActive ? "alarm-active" : ""}`}>
                <img 
                  src={`http://${window.location.hostname}:8000/api/live/video-feed`} 
                  alt="Live AI Inspection Stream"
                  onError={(e) => {
                    e.target.style.display = "none";
                    e.target.nextSibling.style.display = "block";
                  }}
                />
                <div className="fallback-text" style={{ display: "none" }}>
                  <p>Establishing Camera Stream Connection...</p>
                  <span style={{ fontSize: "13px", color: "var(--text-muted)" }}>Running mock animated simulation if camera is unavailable.</span>
                </div>
                
                <div className="camera-status-tag online" style={{ right: "auto", left: "16px" }}>
                  <div className="dot"></div>
                  <span>LIVE FEED | {fps} FPS</span>
                </div>

                <div style={{
                  position: "absolute",
                  bottom: "72px",
                  right: "16px",
                  background: "rgba(15, 23, 42, 0.85)",
                  backdropFilter: "blur(8px)",
                  border: "1px solid rgba(255, 255, 255, 0.1)",
                  padding: "10px 14px",
                  borderRadius: "6px",
                  display: "flex",
                  flexDirection: "column",
                  gap: "6px",
                  fontSize: "13px",
                  color: "var(--text-secondary)",
                  fontFamily: "var(--font-mono)",
                  zIndex: 5,
                  minWidth: "140px"
                }}>
                  <div style={{ color: "var(--accent-cyan)", fontSize: "11px", textTransform: "uppercase", marginBottom: "4px", fontWeight: "bold", letterSpacing: "0.5px" }}>
                    Live Measurements
                  </div>
                  {(() => {
                    const odFeature = metrology?.features?.find(f => f.name === 'outer_diameter');
                    if (odFeature) {
                      return (
                        <div style={{ display: "flex", justifyContent: "space-between" }}>
                          <span>O.D.:</span> <span style={{ color: "white", fontWeight: "600" }}>{odFeature.measured !== null ? odFeature.measured.toFixed(2) + " mm" : "---"}</span>
                        </div>
                      );
                    } else {
                      return (
                        <>
                          <div style={{ display: "flex", justifyContent: "space-between" }}>
                            <span>Width:</span> <span style={{ color: "white", fontWeight: "600" }}>{liveWidth > 0 ? liveWidth.toFixed(2) + " mm" : "---"}</span>
                          </div>
                          <div style={{ display: "flex", justifyContent: "space-between" }}>
                            <span>Height:</span> <span style={{ color: "white", fontWeight: "600" }}>{liveHeight > 0 ? liveHeight.toFixed(2) + " mm" : "---"}</span>
                          </div>
                          <div style={{ display: "flex", justifyContent: "space-between" }}>
                            <span>Depth:</span> <span style={{ color: "white", fontWeight: "600" }}>{liveDepth !== null ? liveDepth.toFixed(2) + " mm CAD" : "---"}</span>
                          </div>
                        </>
                      );
                    }
                  })()}
                </div>

                <button 
                  onClick={() => setIsStreamConnected(false)}
                  style={{
                    position: "absolute",
                    bottom: "16px",
                    right: "16px",
                    background: "rgba(244, 63, 94, 0.9)",
                    border: "none",
                    color: "white",
                    padding: "8px 16px",
                    borderRadius: "6px",
                    cursor: "pointer",
                    display: "flex",
                    alignItems: "center",
                    gap: "8px",
                    fontSize: "13px",
                    fontWeight: "bold",
                    zIndex: 10,
                    boxShadow: "0 4px 12px rgba(0,0,0,0.5)"
                  }}
                  onMouseOver={(e) => e.currentTarget.style.background = "rgba(225, 29, 72, 1)"}
                  onMouseOut={(e) => e.currentTarget.style.background = "rgba(244, 63, 94, 0.9)"}
                >
                  <Square size={14} color="white" fill="white" />
                  <span>Disconnect Stream</span>
                </button>

                <button 
                  onClick={calibrateFromCad}
                  style={{
                    position: "absolute",
                    bottom: "16px",
                    left: "16px",
                    background: "rgba(6, 182, 212, 0.9)",
                    border: "none",
                    color: "white",
                    padding: "8px 14px",
                    borderRadius: "6px",
                    cursor: "pointer",
                    display: "flex",
                    alignItems: "center",
                    gap: "8px",
                    fontSize: "13px",
                    fontWeight: "bold",
                    zIndex: 10,
                    boxShadow: "0 4px 12px rgba(0,0,0,0.5)"
                  }}
                  onMouseOver={(e) => e.currentTarget.style.background = "rgba(8, 145, 178, 1)"}
                  onMouseOut={(e) => e.currentTarget.style.background = "rgba(6, 182, 212, 0.9)"}
                >
                  <Box size={14} color="white" />
                  <span>Calibrate CAD Scale</span>
                </button>

                {calibrationStatus && (
                  <div style={{
                    position: "absolute",
                    bottom: "56px",
                    left: "16px",
                    color: "white",
                    background: "rgba(15, 23, 42, 0.85)",
                    border: "1px solid rgba(255, 255, 255, 0.12)",
                    borderRadius: "6px",
                    padding: "6px 10px",
                    fontSize: "12px",
                    zIndex: 10,
                    maxWidth: "260px"
                  }}>
                    {calibrationStatus}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Right panel: Live statistics */}
          <div className="detection-box">
            <div className="glass-card">
              <h2 style={{ color: status.includes("FAIL") ? "var(--color-danger)" : "var(--color-success)" }}>
                {status.includes("FAIL") ? (
                  <ShieldAlert size={22} color="var(--color-danger)" />
                ) : (
                  <Shield size={22} color="var(--color-success)" />
                )}
                <span>Inspection Statistics</span>
              </h2>

              <div className="result-card" style={{ marginTop: "16px" }}>
                <div className="result-row">
                  <span className="result-label">Inspection Status</span>
                  <span className={`result-value ${status.includes("FAIL") ? "defective" : "normal"}`}>
                    {status.toUpperCase()}
                  </span>
                </div>
                
                <div className="result-row">
                  <span className="result-label">Detected Anomalies</span>
                  <span className="result-value" style={{ fontFamily: "var(--font-mono)", color: "white" }}>
                    {defectCount}
                  </span>
                </div>

                <div className="result-row">
                  <span className="result-label">CAD Feature Check</span>
                  <span className={`result-value ${inspectionReport?.cad_passed ? "normal" : "defective"}`}>
                    {inspectionReport ? (inspectionReport.cad_passed ? "PASS" : "FAIL") : "---"}
                  </span>
                </div>

                <div className="result-row">
                  <span className="result-label">AI Anomaly Check</span>
                  <span className={`result-value ${inspectionReport?.ai_passed ? "normal" : "defective"}`}>
                    {inspectionReport ? (inspectionReport.ai_passed ? "PASS" : "FAIL") : "---"}
                  </span>
                </div>

                <div className="result-row">
                  <span className="result-label">Active Model Weights</span>
                  <span className="result-value" style={{ color: "var(--accent-cyan)", fontSize: "14px" }}>
                    {activeModelName}
                  </span>
                </div>
              </div>
            </div>

            <div className="glass-card">
              <h2 style={{ color: "var(--accent-cyan)" }}>
                <Box size={22} color="var(--accent-cyan)" />
                <span>CAD Reference Specs</span>
              </h2>

              <div className="result-card" style={{ marginTop: "16px" }}>
                {referenceRows.length > 0 ? (
                  referenceRows.slice(0, 9).map((spec) => (
                    <div className="result-row" key={`${spec.label}-${spec.value}`}>
                      <span className="result-label">{spec.label}</span>
                      <span className="result-value" style={{ color: "white", fontFamily: "var(--font-mono)", textAlign: "right" }}>
                        {formatSpecValue(spec)}
                      </span>
                    </div>
                  ))
                ) : (
                  <div className="result-row">
                    <span className="result-label">Reference Features</span>
                    <span className="result-value" style={{ color: "white", fontFamily: "var(--font-mono)" }}>---</span>
                  </div>
                )}
                <div className="result-row">
                  <span className="result-label">CAD Features Checked</span>
                  <span className="result-value" style={{ color: "white", fontFamily: "var(--font-mono)" }}>
                    {metrology?.expected_features?.length ?? activeCad.featureCount ?? 0}
                  </span>
                </div>
                <div className="result-row">
                  <span className="result-label">Active CAD Model</span>
                  <span className="result-value" style={{ color: "var(--accent-cyan)", fontSize: "14px", textOverflow: "ellipsis", overflow: "hidden", whiteSpace: "nowrap", maxWidth: "140px" }} title={activeCad.filename}>
                    {activeCad.filename}
                  </span>
                </div>
              </div>
            </div>

            <div className="glass-card" style={{ flex: 1 }}>
              <h2>
                <AlertTriangle size={20} color="var(--color-warning)" />
                <span>Defects Classification</span>
              </h2>
              
              <div style={{ marginTop: "16px" }}>
                {defects.length === 0 && !(inspectionReport?.issues?.length) ? (
                  <p style={{ color: "var(--text-muted)", fontSize: "14px" }}>No active anomalies detected on this frame.</p>
                ) : (
                  <div className="defect-list">
                    {inspectionReport?.issues?.map((issue, index) => {
                      const isCadIssue = index < (inspectionReport?.cad_checks?.issues?.length || 0);
                      return (
                        <div key={`inspection-${index}`} className="defect-item">
                          <span className="name">{isCadIssue ? "CAD" : "AI"}: {issue}</span>
                          <span className="confidence">{isCadIssue ? "GEOMETRY" : "ANOMALY"}</span>
                        </div>
                      );
                    })}
                    {defects.map((d, index) => (
                      <div key={index} className="defect-item">
                        <span className="name">{d.class_name}</span>
                        <span className="confidence">CONF: {(d.confidence * 100).toFixed(1)}%</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* Snapshots System Section */}
        <div className="snapshots-container glass-card" style={{ marginTop: "24px" }}>
          <h3 style={{ display: "flex", alignItems: "center", gap: "8px", color: "white" }}>
            <ImageIcon size={18} color="var(--accent-cyan)" />
            <span>Anomaly Snapshot Auto-Captures</span>
          </h3>
          
          <div style={{ marginTop: "16px" }}>
            {snapshots.length === 0 ? (
              <p style={{ color: "var(--text-muted)", fontSize: "14px" }}>No snapshots captured yet. Defect frames will auto-populate here.</p>
            ) : (
              <div className="snapshots-grid">
                {snapshots.map((snap) => (
                  <div key={snap.id} className="snapshot-thumbnail">
                    <img 
                      src={`http://${window.location.hostname}:8000/${snap.image_path}`} 
                      alt={`Defect ${snap.id}`} 
                    />
                    <div className="time-tag">{snap.timestamp}</div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export default LiveInspection;
