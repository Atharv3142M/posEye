from __future__ import annotations

import asyncio
import logging
import re

from orchestrator.job_model import (
    CANCELLATION_STAGES,
    TERMINAL_STAGES,
    VALID_TRANSITIONS,
    Job,
    JobEvent,
    Stage,
)
from orchestrator.nodeodm import NodeODMError

logger = logging.getLogger("orchestrator.jobs")


class JobEvents:
    def subscribe(self, job: Job) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        with self.lock:
            job.subscribers.append(q)
            recent_events = list(job.events[-40:])
        for event in recent_events:
            q.put_nowait(event)
        return q

    def unsubscribe(self, job: Job, q: asyncio.Queue) -> None:
        with self.lock:
            if q in job.subscribers:
                job.subscribers.remove(q)

    def _emit(self, job: Job, stage: Stage, percent: float, message: str) -> None:
        with self.lock:
            current_stage = job.stage

            # Rule 1: Terminal stages are immutable. Reject any transition out of a terminal stage.
            if current_stage in TERMINAL_STAGES:
                logger.warning(
                    "Rejected invalid state transition for job %s: cannot transition from terminal stage '%s' to '%s'",
                    job.id,
                    current_stage,
                    stage,
                )
                return

            # Rule 2: Validate state transitions
            if stage != current_stage:
                allowed = VALID_TRANSITIONS.get(current_stage, set())
                if stage not in allowed:
                    logger.warning(
                        "Rejected invalid state transition for job %s: '%s' -> '%s'",
                        job.id,
                        current_stage,
                        stage,
                    )
                    return

            # Rule 3: Enforce monotonic progress (percent never regresses)
            if stage not in TERMINAL_STAGES and stage not in CANCELLATION_STAGES:
                percent = max(job.percent, percent)

            # Rule 4: Duplicate suppression
            if job.events:
                last = job.events[-1]
                if last.stage == stage and abs(last.percent - percent) < 0.1 and last.message == message:
                    return

            event = JobEvent(stage, percent, message)
            if stage != current_stage:
                job.stage_history.append({"stage": stage, "at": event.ts})
            job.stage = stage
            job.percent = percent
            job.message = message
            job.updated_at = event.ts
            job.events.append(event)
            self.persist(job)

            subscribers = list(job.subscribers)
            loop = job.loop

        if loop and subscribers:
            for q in subscribers:
                loop.call_soon_threadsafe(q.put_nowait, event)

    @staticmethod
    def _enrich_error(exc: Exception, error_code: str | None) -> str:
        msg = str(exc)
        if error_code == "NOT_ENOUGH_FRAMES":
            msg += " Try lowering the blur threshold in Settings or use a longer video clip."
        elif isinstance(exc, NodeODMError):
            lower = msg.lower()
            if re.search(r"\b(memory|ram|oom|exit code 137)\b", lower):
                msg += " NodeODM ran out of memory. Try a lower quality preset."
            elif re.search(r"connection (refused|failed)|did not respond", lower):
                msg += " Check that Docker is running, then try again."
        return msg
