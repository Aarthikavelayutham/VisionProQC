import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Eye, BarChart3, Sliders, ShieldAlert } from "lucide-react";
import "../styles/login.css";

function ModeSelection() {
  const navigate = useNavigate();
  const [error, setError] = useState("");
  
  const role = localStorage.getItem("userRole") || "Operator";
  const username = localStorage.getItem("userName") || "Operator User";

  const handleSelection = (targetPath, allowedRoles) => {
    if (allowedRoles.includes(role)) {
      navigate(targetPath);
    } else {
      setError(`Access Denied: ${role} role does not have authorization for this panel.`);
    }
  };

  const handleAdminSelect = () => {
    if (role === "Admin") {
      navigate("/settings");
    } else {
      navigate("/admin-login");
    }
  };

  return (
    <div className="login-page">
      <div className="login-container" style={{ width: "950px", height: "auto", minHeight: "550px", flexDirection: "column" }}>
        <div className="login-left" style={{ flex: "none", width: "100%", padding: "32px", alignItems: "center" }}>
          <h1 style={{ fontSize: "36px" }}>Terminal Mode Selection</h1>
          <p style={{ textAlign: "center", marginTop: "8px" }}>Logged in as: <strong>{username}</strong> ({role})</p>
        </div>
        
        <div style={{ flex: 1, padding: "40px", background: "rgba(10, 15, 30, 0.95)", display: "flex", flexDirection: "column", gap: "24px" }}>
          {error && (
            <div className="login-error" style={{ display: "flex", alignItems: "center", gap: "10px", margin: 0 }}>
              <ShieldAlert size={18} />
              <span>{error}</span>
            </div>
          )}
          
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: "24px" }}>
            {/* Operator Card */}
            <div 
              className="glass-card" 
              onClick={() => handleSelection("/live", ["Operator", "Admin", "Manager"])}
              style={{ cursor: "pointer", display: "flex", flexDirection: "column", gap: "12px", border: "1px solid rgba(255,255,255,0.06)" }}
            >
              <div style={{ background: "rgba(16, 185, 129, 0.1)", border: "1px solid rgba(16,185,129,0.2)", width: "48px", height: "48px", borderRadius: "10px", display: "flex", alignItems: "center", justifycenter: "center", justifyContent: "center", color: "#10b981" }}>
                <Eye size={24} />
              </div>
              <h3 style={{ fontSize: "18px", color: "white" }}>Operator Terminal</h3>
              <p style={{ fontSize: "14px", color: "var(--text-secondary)" }}>
                Start live cameras, run real-time defect analysis on products, and save inspection snapshots.
              </p>
            </div>

            {/* Manager Card */}
            <div 
              className="glass-card" 
              onClick={() => handleSelection("/analysis", ["Manager", "Admin"])}
              style={{ cursor: "pointer", display: "flex", flexDirection: "column", gap: "12px", border: "1px solid rgba(255,255,255,0.06)" }}
            >
              <div style={{ background: "rgba(59, 130, 246, 0.1)", border: "1px solid rgba(59,130,246,0.2)", width: "48px", height: "48px", borderRadius: "10px", display: "flex", alignItems: "center", justifyContent: "center", color: "#3b82f6" }}>
                <BarChart3 size={24} />
              </div>
              <h3 style={{ fontSize: "18px", color: "white" }}>Manager Room</h3>
              <p style={{ fontSize: "14px", color: "var(--text-secondary)" }}>
                View complete charts, inspect accuracy line, pass/fail ratios, and retrieve daily summary reports.
              </p>
            </div>

            {/* Admin Card */}
            <div 
              className="glass-card" 
              onClick={handleAdminSelect}
              style={{ cursor: "pointer", display: "flex", flexDirection: "column", gap: "12px", border: "1px solid rgba(255,255,255,0.06)" }}
            >
              <div style={{ background: "rgba(6, 182, 212, 0.1)", border: "1px solid rgba(6,182,212,0.2)", width: "48px", height: "48px", borderRadius: "10px", display: "flex", alignItems: "center", justifyContent: "center", color: "#06b6d4" }}>
                <Sliders size={24} />
              </div>
              <h3 style={{ fontSize: "18px", color: "white" }}>Admin Control</h3>
              <p style={{ fontSize: "14px", color: "var(--text-secondary)" }}>
                Manage YOLO models (upload, select active model), change thresholds, and review logs.
              </p>
            </div>
          </div>
          
          <button 
            onClick={() => {
              localStorage.clear();
              navigate("/");
            }}
            className="btn-secondary"
            style={{ width: "fit-content", alignSelf: "center", marginTop: "12px" }}
          >
            Log Out
          </button>
        </div>
      </div>
    </div>
  );
}

export default ModeSelection;