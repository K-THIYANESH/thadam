"""Optional standalone Redis queue worker for THADAM asynchronous investigations.

Run with:
    python -m app.worker
"""
import json
import logging
import signal
import time

from .core.config import get_settings
from .core.database import ensure_schema_columns, init_fts, engine
from .services.engine import _bg_worker_task

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [thadam-worker] %(message)s")
logger = logging.getLogger("thadam.worker")

_STOP = False


def _handle_signal(_sig, _frame):
    global _STOP
    _STOP = True


def main() -> None:
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)
    settings = get_settings()
    ensure_schema_columns(engine)
    init_fts(engine)

    if not settings.redis_url:
        logger.warning("THADAM_REDIS_URL is not set; worker idling cleanly.")
        while not _STOP:
            time.sleep(2)
        return

    import redis  # type: ignore

    client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
    logger.info("Listening on Redis queue 'thadam:investigations'")
    while not _STOP:
        try:
            item = client.blpop("thadam:investigations", timeout=2)
            if not item:
                continue
            _, raw_payload = item
            job = json.loads(raw_payload)
            logger.info("Processing queued investigation %s", job.get("inv_id"))
            _bg_worker_task(
                job["inv_id"],
                job.get("reason", "Queued Redis job"),
                job.get("only_agents"),
                job.get("actor_id"),
                bool(job.get("resume_from_checkpoint", False)),
            )
        except Exception as exc:
            logger.exception("Worker loop error: %s", exc)
            time.sleep(1)


if __name__ == "__main__":
    main()
