import { HashRouter, Navigate, Route, Routes } from "react-router-dom";
import Sidebar from "./components/Sidebar";
import ToastHost from "./components/Toast";
import Logs from "./pages/Logs";
import NewProject from "./pages/NewProject";
import Processing from "./pages/Processing";
import ProjectsList from "./pages/ProjectsList";
import Settings from "./pages/Settings";
import Compare from "./pages/Compare";
import Series from "./pages/Series";
import Viewer from "./pages/Viewer";

export default function App() {
  return (
    <HashRouter>
      <ToastHost />
      <div className="app-shell">
        <Routes>
          <Route path="/viewer/:id" element={<Viewer />} />
          <Route path="/compare/:id" element={<Compare />} />
          <Route
            path="*"
            element={
              <>
                <Sidebar />
                <div className="app-main">
                  <Routes>
                    <Route path="/" element={<Navigate to="/projects" replace />} />
                    <Route path="/projects" element={<ProjectsList />} />
                    <Route path="/projects/new" element={<NewProject />} />
                    <Route path="/series" element={<Series />} />
                    <Route path="/processing/:id" element={<Processing />} />
                    <Route path="/logs/:id?" element={<Logs />} />
                    <Route path="/settings" element={<Settings />} />
                    <Route path="*" element={<Navigate to="/projects" replace />} />
                  </Routes>
                </div>
              </>
            }
          />
        </Routes>
      </div>
    </HashRouter>
  );
}
