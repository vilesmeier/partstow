"""In-process worker for asynchronous AI jobs."""

from __future__ import annotations

import logging
import threading
import time

from app.core.config import Settings
from app.modules.ai.service import AiService

logger = logging.getLogger("partstow.ai")

CLEANUP_INTERVAL_SECONDS = 3600


class AiJobWorker:
    def __init__(
        self,
        service: AiService,
        settings: Settings,
        *,
        poll_interval: float = 0.5,
    ) -> None:
        self.service = service
        self.settings = settings
        self.poll_interval = poll_interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_cleanup = 0.0

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="partstow-ai-worker", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                now = time.monotonic()
                if now - self._last_cleanup >= CLEANUP_INTERVAL_SECONDS:
                    self._last_cleanup = now
                    self.service.cleanup_retention()
                self.service.recover_stale_jobs()
                for job_id in self.service.claim_queued_jobs():
                    self.service.execute_running_job(job_id)
            except Exception:  # pragma: no cover - defensive worker boundary
                logger.exception("ai_worker_iteration_failed")
            self._stop.wait(self.poll_interval)
