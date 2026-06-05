import { useState } from "react";
import { useNavigate } from "react-router-dom";
import API from "../services/api";
import "../styles/login.css";

function Login() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  
  const navigate = useNavigate();

  const handleLogin = async (e) => {
    e.preventDefault();
    if (!username || !password) {
      setError("Please fill in all fields.");
      return;
    }

    setError("");
    setLoading(true);

    try {
      const response = await API.post("/api/auth/login", {
        username: username,
        password: password,
      });

      if (response.data.status === "success") {
        localStorage.setItem("userRole", response.data.role);
        localStorage.setItem("userName", response.data.username);
        navigate("/mode-selection");
      }
    } catch (err) {
      setError(
        err.response?.data?.detail || 
        "Failed to connect to the backend server."
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="login-page">
      <div className="login-container">
        <div className="login-left">
          <h1>VisionInspect <span>AI</span></h1>
          <p>Next-generation automated anomaly detection and quality assurance system.</p>
        </div>
        <div className="login-right">
          <h2>Authentication</h2>
          <p className="subtitle">Enter your credentials to access the inspection system</p>
          
          {error && <div className="login-error">{error}</div>}
          
          <form onSubmit={handleLogin} className="login-form-group">
            <input
              type="text"
              placeholder="Username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              disabled={loading}
              required
            />
            <input
              type="password"
              placeholder="Password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={loading}
              required
            />
            <button 
              type="submit" 
              className="btn-primary"
              disabled={loading}
            >
              {loading ? "Authenticating..." : "Login"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}

export default Login;