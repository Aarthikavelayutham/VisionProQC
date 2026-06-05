import Sidebar from "../components/Sidebar";

function OperatorDashboard() {
  return (
    <div className="operator-page">

      <Sidebar />

      <div className="main-content">

        <h1>Operator Dashboard</h1>

        <div className="dashboard-grid">

          <div className="dashboard-card">
            <h3>Total Inspections</h3>
            <p>1250</p>
          </div>

          <div className="dashboard-card">
            <h3>Defects Found</h3>
            <p>38</p>
          </div>

          <div className="dashboard-card">
            <h3>AI Accuracy</h3>
            <p>98%</p>
          </div>

        </div>

      </div>

    </div>
  );
}

export default OperatorDashboard;