import { useNavigate } from "react-router-dom";

function AdminLogin() {

  const navigate = useNavigate();

  const handleAdminLogin = () => {
    navigate("/admin-dashboard");
  };

  return (
    <div className="login-page">

      <div className="login-container">

        <div className="login-left">

          <h1>Admin Login</h1>

          <p>Industrial AI Administration Panel</p>

        </div>

        <div className="login-right">

          <h2>Administrator Access</h2>

          <input type="text" placeholder="Admin Username" />

          <input type="password" placeholder="Admin Password" />

          <button onClick={handleAdminLogin}>
            Login
          </button>

        </div>

      </div>

    </div>
  );
}

export default AdminLogin;