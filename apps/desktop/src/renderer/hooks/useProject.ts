import { useCallback, useEffect, useState } from "react";
import { errorText, fetchJson, type Job } from "../api";

export function useProjects() {
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const data = await fetchJson<Job[]>("/jobs");
      setJobs(data);
      setError(null);
    } catch (err) {
      setError(errorText(err));
    }
  }, []);

  useEffect(() => {
    void refresh();
    const id = setInterval(() => void refresh(), 4000);
    return () => clearInterval(id);
  }, [refresh]);

  return { jobs, error, refresh };
}

export function useProject(id: string | undefined) {
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const refresh = useCallback(async () => {
    if (!id) return;
    try {
      setJob(await fetchJson<Job>(`/jobs/${id}`));
      setError(null);
    } catch (err) {
      setError(errorText(err)); // keep the last known job: one missed request must not blank the page
    }
  }, [id]);
  useEffect(() => {
    void refresh();
  }, [refresh]);
  return { job, error, refresh };
}
