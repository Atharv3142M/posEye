import { useEffect, useState } from "react";
import { fetchJson, type Job } from "../api";
import { activeJobs } from "../utils/active-jobs";

/** Running and queued projects, checked every few seconds. Empty when the engine is not reachable. */
export function useRunningJobs(intervalMs = 4000): Job[] {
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
