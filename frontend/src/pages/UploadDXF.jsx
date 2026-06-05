import { useState, useEffect } from "react";
import Sidebar from "../components/Sidebar";
import API from "../services/api";
import { UploadCloud, File, Check, ShieldAlert, History, Trash2 } from "lucide-react";
import "../styles/dashboard.css";

function UploadDXF() {
  const [file, setFile] = useState(null);
  const [result, setResult] = useState("");
  const [error, setError] = useState("");
  const [uploading, setUploading] = useState(false);
  const [history, setHistory] = useState([]);
  const [models, setModels] = useState([]);
  const [loadingHistory, setLoadingHistory] = useState(true);

  const fetchHistory = async () => {
    try {
      setLoadingHistory(true);
      const res = await API.get("/api/cad-files/");
      setHistory(res.data);
    } catch (err) {
      console.error("Failed to load CAD history:", err);
    } finally {
      setLoadingHistory(false);
    }
  };

  const fetchModels = async () => {
    try {
      const res = await API.get("/api/models");
      setModels(res.data);
    } catch (err) {
      console.error("Failed to load model library:", err);
    }
  };

  useEffect(() => {
    fetchHistory();
    fetchModels();
  }, []);

  const handleUpload = async () => {
    if (!file) {
      setError("Please select a CAD file first.");
      setResult("");
      return;
    }
    setError("");
    setResult("");
    setUploading(true);

    const formData = new FormData();
    formData.append("file", file);

    try {
      const response = await API.post("/api/upload-cad/", formData, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      console.log(response.data);
      setResult(response.data.message || "CAD uploaded successfully. Live metrology reference updated.");
      fetchHistory(); // Refresh history table
    } catch (error) {
      console.log(error);
      setError("Upload Failed. Please check the backend connection.");
    } finally {
      setUploading(false);
    }
  };

  const handleActivate = async (cadId) => {
    setError("");
    setResult("");
    try {
      const response = await API.put(`/api/cad-files/${cadId}/activate`);
      setResult(response.data.message || "Active CAD reference updated.");
      fetchHistory();
      fetchModels();
    } catch (error) {
      console.log(error);
      setError("Could not activate this CAD reference.");
    }
  };

  const handleModelPairing = async (cadId, modelId) => {
    setError("");
    setResult("");
    try {
      const response = modelId
        ? await API.put(`/api/cad-files/${cadId}/model/${modelId}`)
        : await API.delete(`/api/cad-files/${cadId}/model`);
      setResult(response.data.message || "Product model pairing updated.");
      fetchHistory();
      fetchModels();
    } catch (error) {
      console.log(error);
      setError("Could not pair this CAD file with the selected AI model.");
    }
  };

  const handleDelete = async (cadId) => {
    if (!window.confirm("Are you sure you want to delete this CAD file?")) return;
    setError("");
    setResult("");
    try {
      const response = await API.delete(`/api/cad-files/${cadId}`);
      setResult(response.data.message || "CAD file deleted successfully.");
      fetchHistory();
      fetchModels();
    } catch (error) {
      console.log(error);
      setError("Could not delete this CAD file.");
    }
  };

  return (
    <div className="operator-page">
      <Sidebar />
      <div className="main-content">
        <h1>
          <UploadCloud size={28} color="#06b6d4" />
          <span>Upload CAD File</span>
        </h1>

        <div className="glass-card" style={{ maxWidth: "800px", marginTop: "24px", marginBottom: "32px" }}>
          <h3 style={{ fontSize: "16px", color: "white", marginBottom: "16px", borderBottom: "1px solid rgba(255,255,255,0.05)", paddingBottom: "12px" }}>
            Select CAD File to Upload (.dxf, .step, .iges, .stl)
          </h3>
          
          <div className="upload-box" style={{ 
            display: "flex", 
            flexDirection: "column", 
            gap: "16px",
            border: "2px dashed rgba(255, 255, 255, 0.1)",
            padding: "32px",
            borderRadius: "12px",
            alignItems: "center",
            justifyContent: "center",
            backgroundColor: "rgba(0, 0, 0, 0.2)"
          }}>
            <File size={48} color="var(--text-muted)" />
            <input
              type="file"
              onChange={(e) => {
                setFile(e.target.files[0]);
                setError("");
                setResult("");
              }}
              style={{ color: "var(--text-muted)", width: "100%", maxWidth: "300px" }}
              accept=".dxf,.step,.stp,.iges,.igs,.stl"
            />
          </div>

          {error && (
            <div style={{ marginTop: "16px", padding: "12px", background: "rgba(244, 63, 94, 0.15)", border: "1px solid var(--color-danger)", borderRadius: "8px", display: "flex", alignItems: "center", gap: "8px" }}>
              <ShieldAlert size={18} color="var(--color-danger)" />
              <span style={{ color: "var(--color-danger)", fontSize: "14px" }}>{error}</span>
            </div>
          )}

          {result && (
            <div style={{ marginTop: "16px", padding: "12px", background: "rgba(16, 185, 129, 0.15)", border: "1px solid var(--color-success)", borderRadius: "8px", display: "flex", alignItems: "center", gap: "8px" }}>
              <Check size={18} color="var(--color-success)" />
              <span style={{ color: "var(--color-success)", fontSize: "14px" }}>{result}</span>
            </div>
          )}

          <div style={{ display: "flex", justifyContent: "flex-end", marginTop: "24px" }}>
            <button 
              className="btn-primary" 
              onClick={handleUpload}
              disabled={uploading}
            >
              <UploadCloud size={18} />
              <span>{uploading ? "Uploading & Processing..." : "Upload CAD"}</span>
            </button>
          </div>
        </div>

        {/* CAD History Section */}
        <div className="glass-card" style={{ maxWidth: "980px" }}>
          <h3 style={{ fontSize: "16px", color: "white", marginBottom: "16px", display: "flex", alignItems: "center", gap: "8px" }}>
            <History size={18} color="var(--accent-cyan)" />
            <span>Upload History</span>
          </h3>

          {loadingHistory ? (
            <p style={{ color: "var(--text-muted)", fontSize: "14px", textAlign: "center", padding: "20px" }}>Loading past uploads...</p>
          ) : history.length === 0 ? (
            <p style={{ color: "var(--text-muted)", fontSize: "14px", textAlign: "center", padding: "20px" }}>No CAD files have been uploaded yet.</p>
          ) : (
            <div className="data-table-container">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Filename</th>
                    <th>CAD Model Name</th>
                    <th>Format</th>
                    <th>Training</th>
                    <th>Uploaded At</th>
                    <th>Paired AI Model</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody style={{ fontSize: "13px" }}>
                  {history.map((item) => (
                    <tr key={item.id}>
                      <td style={{ color: "var(--text-primary)", fontWeight: "500" }}>{item.filename}</td>
                      <td style={{ color: "var(--text-secondary)", fontFamily: "var(--font-mono)", fontSize: "12px" }}>
                        {item.product_model_name || `cad_upload_${item.id}`}
                      </td>
                      <td style={{ color: "var(--accent-cyan)", textTransform: "uppercase" }}>{item.file_type}</td>
                      <td>
                        <span
                          className={
                            item.training_status === "ready"
                              ? "badge badge-success"
                              : item.training_status === "failed"
                                ? "badge badge-danger"
                                : "badge"
                          }
                          title={item.training_message || ""}
                        >
                          {item.training_status || "not_started"}
                        </span>
                      </td>
                      <td style={{ color: "var(--text-muted)" }}>{new Date(item.created_at).toLocaleString()}</td>
                      <td>
                        <select
                          value={item.model_id || ""}
                          onChange={(e) => handleModelPairing(item.id, e.target.value)}
                          style={{
                            width: "180px",
                            background: "rgba(15, 23, 42, 0.9)",
                            color: "var(--text-primary)",
                            border: "1px solid rgba(255,255,255,0.1)",
                            borderRadius: "6px",
                            padding: "6px 8px",
                            fontSize: "12px"
                          }}
                        >
                          <option value="">No model paired</option>
                          {models.map((model) => (
                            <option key={model.id} value={model.id}>
                              {model.name}{model.is_active ? " (active)" : ""}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td>
                        <span className={item.is_active ? "badge badge-success" : "badge"}>
                          {item.is_active ? "Active" : "Stored"}
                        </span>
                      </td>
                      <td>
                        <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
                          <button
                            className="btn-secondary"
                            onClick={() => handleActivate(item.id)}
                            disabled={item.is_active}
                            style={{ padding: "6px 10px", fontSize: "12px" }}
                          >
                            {item.is_active ? "In Use" : "Use for Inspection"}
                          </button>
                          <button
                            onClick={() => handleDelete(item.id)}
                            style={{
                              background: "transparent",
                              border: "none",
                              color: "var(--color-danger)",
                              cursor: "pointer",
                              padding: "4px",
                              display: "flex",
                              alignItems: "center",
                              justifyContent: "center",
                              borderRadius: "4px"
                            }}
                            title="Delete CAD File"
                          >
                            <Trash2 size={16} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default UploadDXF;
