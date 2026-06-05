import Sidebar from "../components/Sidebar";

function ToleranceSettings() {

  return (
    <div className="operator-page">

      <Sidebar />

      <div className="main-content">

        <h1>Tolerance Settings</h1>

        <div className="dashboard-card">

          <h3>Defect Threshold</h3>

          <input
            type="range"
            min="0"
            max="100"
          />

          <p>Current Threshold: 85%</p>

        </div>

      </div>

    </div>
  );
}

export default ToleranceSettings;