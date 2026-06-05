import Sidebar from "../components/Sidebar";

function AdminDashboard() {

  return (
    <div className="operator-page">

      <Sidebar />

      <div className="main-content">

        <h1>Admin Dashboard</h1>

        <div className="dashboard-grid">

          <div className="dashboard-card">
            <h3>Users</h3>
            <p>15 Active Users</p>
          </div>

          <div className="dashboard-card">
            <h3>AI Models</h3>
            <p>3 Models Running</p>
          </div>

          <div className="dashboard-card">
            <h3>System Logs</h3>
            <p>120 Logs Stored</p>
          </div>

          <div className="dashboard-card">
            <h3>Database</h3>
            <p>Connected Successfully</p>
          </div>

        </div>

      </div>

    </div>
  );
}

export default AdminDashboard;