import { useEffect, useState } from "react";
import { Link, NavLink } from "react-router-dom";
import { fetchJson, type Job } from "../api";
import { activeJobs, progressText } from "../utils/active-jobs";
import { STAGES } from "../utils/stages";
import logoUrl from "../assets/posEye.png";
import { useEngine } from "../hooks/useEngine";

const NAV_LINKS = [
  { to: "/projects", label: "Projects", icon: <path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3zM4 7.5l8 4.5 8-4.5M12 12v9" /> },
  { to: "/logs", label: "Logs", icon: <path d="M6 3h9l4 4v14H6zM9 12h7M9 16h5" /> },
  { to: "/settings", label: "Settings", icon: <path d="M4 7h9M19 7h1M4 17h1M11 17h9M13 7a3 3 0 1 0 6 0 3 3 0 1 0-6 0M5 17a3 3 0 1 0 6 0 3 3 0 1 0-6 0" /> },
];

/** Running and queued projects, checked every few seconds. Stops quietly when the engine is not reachable. */
function useRunningJobs(intervalMs = 4000): Job[] {
  const [jobs, setJobs] = useState<Job[]>([]);
  useEffect(() => {
    let alive = true;
    const check = () => {
      fetchJson<Job[]>("/jobs").then((all) => { if (alive) setJobs(activeJobs(all)); }).catch(() => { if (alive) setJobs([]); });
    };
    check();
    const timer = window.setInterval(check, intervalMs);
    return () => { alive = false; window.clearInterval(timer); };
  }, [intervalMs]);
  return jobs;
}

export default function Sidebar() {
  const engine = useEngine();
  const running = useRunningJobs();
  return (
    <div className="sidebar">
      <div className="brand"><img src={logoUrl} alt="" />posEye</div>
      <nav aria-label="Main">
        {NAV_LINKS.map(({ to, label, icon }) => (
          <NavLink key={to} to={to} className="nav-link">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinejoin="round" strokeLinecap="round" aria-hidden="true">{icon}</svg>
            {label}
          </NavLink>
        ))}
      </nav>
      {running.length > 0 && (
        <nav aria-label="Running projects" className="running-jobs">
          {running.map((job) => (
            <Link key={job.id} to={`/processing/${job.id}`} className="running-job">
              <strong title={job.name}>{job.name}</strong>
              <span>{STAGES.find((s) => s.id === job.stage)?.label ?? job.stage}{progressText(job.percent) && ` ${progressText(job.percent)}`}</span>
            </Link>
          ))}
        </nav>
      )}
      <Link className="engine-line" to={engine.state === "ready" ? "/settings" : "/projects"}>
        <i className={`dot ${{ ready: "ok", working: "active", failed: "danger" }[engine.state]}`} aria-hidden="true" />
        <span>{engine.title}{engine.progress != null && engine.state === "working" && ` ${engine.progress}%`}</span>
      </Link>
    </div>
  );
}
