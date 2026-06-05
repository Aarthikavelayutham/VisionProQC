import Sidebar from "../components/Sidebar";

function ManagerDashboard() {

  return (
    <div className="operator-page">

      <Sidebar />

      <div className="main-content">

        <h1>Manager Dashboard</h1>

        <div className="dashboard-grid">

          <div className="dashboard-card">
            <h3>Total Production</h3>
            <p>12,540 Units</p>
          </div>

          <div className="dashboard-card">
            <h3>Total Defects</h3>
            <p>124 Defects</p>
          </div>

          <div className="dashboard-card">
            <h3>AI Accuracy</h3>
            <p>98.6%</p>
          </div>

          <div className="dashboard-card">
            <h3>System Status</h3>
            <p>Running Normally</p>
          </div>

        </div>

      </div>

    </div>
  );
}

export default ManagerDashboard;