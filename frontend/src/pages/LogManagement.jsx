import Sidebar from "../components/Sidebar";

function LogManagement() {

  return (
    <div className="operator-page">

      <Sidebar />

      <div className="main-content">

        <h1>Log Management</h1>

        <div className="dashboard-card">

          <h3>Recent Logs</h3>

          <p>System started successfully.</p>
          <p>YOLO model loaded.</p>
          <p>Camera connected.</p>
          <p>Inspection completed.</p>

        </div>

      </div>

    </div>
  );
}

export default LogManagement;