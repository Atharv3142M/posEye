from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone

from orchestrator.job_model import Job


class JobCancellation:
    # Engine tasks of deleted projects whose cancel did not reach the engine. Kept on disk so a restart retries them.
    def _pending_cancels(self) -> list[dict[str, str]]:
        try:
            return json.loads(self._pending_cancel_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _save_pending_cancels(self, items: list[dict[str, str]]) -> None:
        tmp = self._pending_cancel_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(items), encoding="utf-8")
        os.replace(tmp, self._pending_cancel_path)

    def _remember_cancel(self, url: str, uuid_task: str) -> None:
        with self._cancel_lock:
            items = self._pending_cancels()
            if not any(i["uuid"] == uuid_task for i in items):
                items.append({"url": url, "uuid": uuid_task})
                self._save_pending_cancels(items)

    def retry_pending_cancels(self) -> int:
        """Retry the engine cancels that were left behind. Returns how many are still pending."""
        items = self._pending_cancels()
        done = [i for i in items if self._try_cancel(i["url"], i["uuid"])]
        with self._cancel_lock:
            current = self._pending_cancels()
            left = [i for i in current if i not in done]
            if len(left) != len(current):
                self._save_pending_cancels(left)
        return len(left)

    def _start_cancel_retry(self) -> None:
        """Retry in the background with growing pauses, until every pending cancel has reached the engine."""
        with self.lock:
            if self._cancel_retry_running or not self._pending_cancels():
                return
            self._cancel_retry_running = True

        def run() -> None:
            delay = 30.0
            try:
                while self.retry_pending_cancels():
                    time.sleep(delay)
                    delay = min(delay * 2, 600.0)
            finally:
                with self.lock:
                    self._cancel_retry_running = False

        threading.Thread(target=run, name="engine-cancel-retry", daemon=True).start()

    def _finish_cancel(self, job: Job, start: float, message: str) -> None:
        job.duration_s = round(time.monotonic() - start, 2)
        job.duration_seconds = job.duration_s
        job.cancelled_at = datetime.now(timezone.utc).isoformat()
        self._emit(job, "cancelled", job.percent, message)
