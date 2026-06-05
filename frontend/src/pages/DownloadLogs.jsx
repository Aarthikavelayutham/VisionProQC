import { useEffect, useState } from "react";
import Sidebar from "../components/Sidebar";
import API from "../services/api";
import { Terminal, Download, Search, FileSpreadsheet, FileText, AlertTriangle } from "lucide-react";
import "../styles/dashboard.css";

function DownloadLogs() {
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [levelFilter, setLevelFilter] = useState("ALL");

  const fetchLogs = async () => {
    try {
      setLoading(true);
      const res = await API.get("/api/logs?limit=150");
      setLogs(res.data);
    } catch (err) {
      console.error("Failed to load logs: ", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchLogs();
  }, []);

  const handleDownload = (endpoint, defaultFilename) => {
    const downloadUrl = `http://${window.location.hostname}:8000${endpoint}`;
    // Native browser download trigger
    const link = document.createElement("a");
    link.href = downloadUrl;
    link.setAttribute("download", defaultFilename);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  // Filter logs locally
  const filteredLogs = logs.filter((log) => {
    const matchesSearch = log.message.toLowerCase().includes(search.toLowerCase()) ||
                          (log.user_role && log.user_role.toLowerCase().includes(search.toLowerCase()));
    const matchesLevel = levelFilter === "ALL" || log.level === levelFilter;
    return matchesSearch && matchesLevel;
  });

  return (
    <div className="operator-page">
      <Sidebar />

      <div className="main-content">
        <h1>
          <Terminal size={28} color="#06b6d4" />
          <span>Compliance & Log Management</span>
        </h1>

        {/* Report Generation Section */}
        <div className="glass-card" style={{ marginBottom: "24px" }}>
          <h3 style={{ fontSize: "16px", color: "white", marginBottom: "16px", display: "flex", alignItems: "center", gap: "8px" }}>
            <Download size={18} color="var(--accent-cyan)" />
            <span>On-Demand Report Generators</span>
          </h3>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "16px" }}>
            
            <button 
              onClick={() => handleDownload("/api/reports/pdf", "quality_report.pdf")} 
              className="btn-primary"
              style={{ padding: "16px 20px" }}
            >
              <FileText size={18} />
              <span>Download PDF Inspection Summary</span>
            </button>

            <button 
              onClick={() => handleDownload("/api/reports/csv", "inspections.csv")} 
              className="btn-primary"
              style={{ padding: "16px 20px", background: "linear-gradient(135deg, #10b981 0%, #059669 100%)", boxShadow: "0 4px 15px rgba(16,185,129,0.2)" }}
            >
              <FileSpreadsheet size={18} />
              <span>Export Detections (CSV)</span>
            </button>

            <button 
              onClick={() => handleDownload("/api/logs/export", "system_events.csv")} 
              className="btn-secondary"
              style={{ padding: "16px 20px" }}
            >
              <Download size={18} />
              <span>Export Raw System Logs (CSV)</span>
            </button>

          </div>
        </div>

        {/* Live Logs Table Panel */}
        <div className="glass-card">
          <h3 style={{ fontSize: "16px", color: "white", marginBottom: "16px" }}>Compliance Activity Log</h3>

          {/* Filtering HUD */}
          <div className="search-bar-container">
            <div style={{ flex: 1, position: "relative" }}>
              <Search size={18} color="var(--text-muted)" style={{ position: "absolute", left: "12px", top: "50%", transform: "translateY(-50%)" }} />
              <input 
                type="text" 
                className="input-field" 
                placeholder="Search log messages..." 
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                style={{ paddingLeft: "40px" }}
              />
            </div>
            
            <select 
              className="input-field"
              value={levelFilter}
              onChange={(e) => setLevelFilter(e.target.value)}
              style={{ width: "160px", background: "#080c14", cursor: "pointer" }}
            >
              <option value="ALL">All Levels</option>
              <option value="INFO">INFO</option>
              <option value="WARNING">WARNING</option>
              <option value="ERROR">ERROR</option>
            </select>
          </div>

          {loading ? (
            <p style={{ color: "var(--text-muted)", textAlign: "center", padding: "20px" }}>Loading database entries...</p>
          ) : filteredLogs.length === 0 ? (
            <p style={{ color: "var(--text-muted)", textAlign: "center", padding: "20px" }}>No matching activity logs found.</p>
          ) : (
            <div className="data-table-container">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Timestamp</th>
                    <th>Severity</th>
                    <th>Logged Message</th>
                    <th>Clearance Role</th>
                  </tr>
                </thead>
                <tbody style={{ fontFamily: "var(--font-mono)", fontSize: "13px" }}>
                  {filteredLogs.map((log) => {
                    let badgeClass = "badge-success";
                    if (log.level === "WARNING") badgeClass = "badge-warning";
                    if (log.level === "ERROR") badgeClass = "badge-danger";

                    return (
                      <tr key={log.id}>
                        <td style={{ color: "var(--text-muted)", whiteSpace: "nowrap" }}>
                          {new Date(log.timestamp).toLocaleString()}
                        </td>
                        <td>
                          <span className={`badge ${badgeClass}`}>
                            {log.level === "WARNING" && <AlertTriangle size={10} />}
                            {log.level}
                          </span>
                        </td>
                        <td style={{ color: "var(--text-primary)" }}>{log.message}</td>
                        <td style={{ color: "var(--accent-cyan)", textTransform: "uppercase", fontSize: "12px", fontWeight: "bold" }}>
                          {log.user_role || "SYSTEM"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default DownloadLogs;