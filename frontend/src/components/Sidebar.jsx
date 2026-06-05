import { Link, useLocation, useNavigate } from "react-router-dom";
import { 
  Eye, 
  UploadCloud, 
  BarChart3, 
  Database, 
  Sliders, 
  Cpu, 
  LogOut, 
  Terminal 
} from "lucide-react";

function Sidebar() {
  const location = useLocation();
  const navigate = useNavigate();
  
  const role = localStorage.getItem("userRole") || "Operator";
  const username = localStorage.getItem("userName") || "Operator User";

  const handleLogout = () => {
    localStorage.clear();
    navigate("/");
  };

  // Define navigation items dynamically based on role
  const getNavItems = () => {
    const items = [
      { path: "/live", label: "Live AI Inspection", icon: Eye, roles: ["Admin", "Manager", "Operator"] },
      { path: "/upload", label: "Upload CAD", icon: UploadCloud, roles: ["Admin", "Operator"] },
      { path: "/analysis", label: "Analytics", icon: BarChart3, roles: ["Admin", "Manager"] },
      { path: "/logs", label: "System Logs", icon: Terminal, roles: ["Admin", "Manager", "Operator"] },
      { path: "/models", label: "Models", icon: Cpu, roles: ["Admin"] },
      { path: "/settings", label: "System Settings", icon: Sliders, roles: ["Admin"] },
    ];

    return items.filter(item => item.roles.includes(role));
  };

  const navItems = getNavItems();

  return (
    <div className="sidebar">
      <div className="logo">
        <Cpu size={24} color="#06b6d4" />
        <h2>VisionInspect AI</h2>
      </div>

      <ul>
        {navItems.map((item) => {
          const Icon = item.icon;
          const isActive = location.pathname === item.path;
          return (
            <li key={item.path} className={isActive ? "active" : ""}>
              <Link to={item.path}>
                <Icon size={18} />
                <span>{item.label}</span>
              </Link>
            </li>
          );
        })}
      </ul>

      <div className="sidebar-user">
        <div className="username">{username}</div>
        <div className="role">{role}</div>
        <button onClick={handleLogout} className="logout-btn">
          <LogOut size={14} />
          <span>Sign Out</span>
        </button>
      </div>
    </div>
  );
}

export default Sidebar;