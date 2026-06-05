import { useEffect, useState, useRef } from "react";
import Sidebar from "../components/Sidebar";
import API from "../services/api";
import { Cpu, Upload, Check, Trash2, ShieldAlert } from "lucide-react";
import "../styles/dashboard.css";

function ModelManagement() {
  const [models, setModels] = useState([]);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  
  const fileInputRef = useRef(null);

  const fetchModels = async () => {
    try {
      setLoading(true);
      const res = await API.get("/api/models");
      setModels(res.data);
    } catch (err) {
      console.error("Failed to load models:", err);
      setError("Failed to fetch YOLO weights library from the server.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchModels();
  }, []);

  const handleUploadClick = () => {
    fileInputRef.current.click();
  };

  const handleFileChange = async (e) => {
    const file = e.target.files[0];
    if (!file) return;

    if (!file.name.endsWith(".pt")) {
      setError("Invalid format. Please select a PyTorch weights file ending with .pt");
      return;
    }

    setError("");
    setSuccess("");
    setUploading(true);

    const formData = new FormData();
    formData.append("file", file);

    try {
      await API.post("/api/models/upload", formData, {
        headers: {
          "Content-Type": "multipart/form-data",
        },
      });
      setSuccess(`Model "${file.name}" uploaded successfully.`);
      fetchModels();
    } catch (err) {
      setError(err.response?.data?.detail || "Model upload failed.");
    } finally {
      setUploading(false);
      e.target.value = null; // Reset file input
    }
  };

  const handleActivate = async (id, name) => {
    setError("");
    setSuccess("");
    try {
      await API.put(`/api/models/${id}/activate`);
      setSuccess(`Model weights "${name}" activated successfully.`);
      fetchModels();
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to activate model weights.");
    }
  };

  const handleDelete = async (id, name) => {
    if (!window.confirm(`Are you sure you want to delete model weights "${name}"?`)) return;
    
    setError("");
    setSuccess("");
    try {
      await API.delete(`/api/models/${id}`);
      setSuccess(`Model "${name}" deleted from disk.`);
      fetchModels();
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to delete model weights.");
    }
  };

  return (
    <div className="operator-page">
      <Sidebar />

      <div className="main-content">
        <h1>
          <Cpu size={28} color="#06b6d4" />
          <span>YOLO Models Library</span>
        </h1>

        {/* Alerts Banner */}
        {error && (
          <div className="glass-card" style={{ background: "rgba(244, 63, 94, 0.15)", borderColor: "var(--color-danger)", marginBottom: "24px", display: "flex", alignItems: "center", gap: "12px" }}>
            <ShieldAlert size={20} color="var(--color-danger)" />
            <span style={{ color: "var(--color-danger)", fontSize: "14px", fontWeight: "500" }}>{error}</span>
          </div>
        )}
        {success && (
          <div className="glass-card" style={{ background: "rgba(16, 185, 129, 0.15)", borderColor: "var(--color-success)", marginBottom: "24px", display: "flex", alignItems: "center", gap: "12px" }}>
            <Check size={20} color="var(--color-success)" />
            <span style={{ color: "var(--color-success)", fontSize: "14px", fontWeight: "500" }}>{success}</span>
          </div>
        )}

        {/* Upload Weights Card */}
        <div className="glass-card" style={{ marginBottom: "32px" }}>
          <h3 style={{ fontSize: "16px", color: "white", marginBottom: "12px" }}>Deploy Weights</h3>
          <p style={{ color: "var(--text-secondary)", fontSize: "14px", marginBottom: "20px" }}>
            Upload custom-trained Ultralytics YOLO weights (.pt files) to execute real-time component inspection.
          </p>

          <input 
            type="file" 
            ref={fileInputRef} 
            onChange={handleFileChange} 
            style={{ display: "none" }}
            accept=".pt"
          />
          
          <button 
            onClick={handleUploadClick} 
            className="btn-primary"
            disabled={uploading}
            style={{ width: "fit-content" }}
          >
            <Upload size={18} />
            <span>{uploading ? "Uploading Weights File..." : "Upload YOLO Weights (.pt)"}</span>
          </button>
        </div>

        {/* Models Grid */}
        <h3 style={{ fontSize: "16px", color: "white", marginBottom: "16px" }}>Available YOLO Models</h3>
        
        {loading ? (
          <p style={{ color: "var(--text-muted)", fontSize: "14px" }}>Scanning models directory...</p>
        ) : models.length === 0 ? (
          <p style={{ color: "var(--text-muted)", fontSize: "14px" }}>No model weights stored on the server.</p>
        ) : (
          <div className="models-grid">
            {models.map((model) => (
              <div 
                key={model.id} 
                className="glass-card model-card"
                style={{ 
                  borderColor: model.is_active ? "var(--accent-cyan)" : "var(--border-glow)",
                  boxShadow: model.is_active ? "0 0 15px var(--accent-cyan-glow)" : "none"
                }}
              >
                <div className="model-card-header">
                  <div>
                    <h4 className="model-name">{model.name}</h4>
                    <span className="model-meta">Path: {model.path}</span>
                  </div>
                  {model.is_active ? (
                    <span className="badge badge-success">
                      <Check size={10} />
                      ACTIVE
                    </span>
                  ) : (
                    <span className="badge badge-warning" style={{ background: "rgba(255,255,255,0.03)", borderColor: "rgba(255,255,255,0.06)", color: "var(--text-muted)" }}>
                      INACTIVE
                    </span>
                  )}
                </div>

                <div style={{ fontSize: "12px", color: "var(--text-muted)", marginTop: "8px" }}>
                  Uploaded: {new Date(model.uploaded_at).toLocaleString()}
                </div>

                <div className="model-actions">
                  {!model.is_active && (
                    <>
                      <button 
                        onClick={() => handleActivate(model.id, model.name)}
                        className="btn-primary" 
                        style={{ flex: 1, padding: "8px 12px", fontSize: "13px" }}
                      >
                        Activate Model
                      </button>
                      
                      <button 
                        onClick={() => handleDelete(model.id, model.name)}
                        className="btn-secondary"
                        style={{ padding: "8px 12px", color: "var(--color-danger)", borderColor: "rgba(244,63,94,0.15)" }}
                        title="Delete weights from server"
                      >
                        <Trash2 size={15} />
                      </button>
                    </>
                  )}
                  {model.is_active && (
                    <button 
                      className="btn-secondary" 
                      style={{ flex: 1, padding: "8px 12px", fontSize: "13px", cursor: "default", color: "var(--text-muted)" }}
                      disabled
                    >
                      Currently Engaged
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export default ModelManagement;
