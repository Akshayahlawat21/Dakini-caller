"""Background worker cycle for pending call transcripts and CRM webhook deliveries."""

import argparse
import logging
import time

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.crm.service import CrmOutboxDispatcher
from app.database.session import create_connection_manager
from app.transcripts.service import process_pending_transcripts


logger = logging.getLogger("dakini.worker")


def run_worker_cycle(
    settings: Settings,
    *,
    transcript_batch_size: int = 10,
    crm_batch_size: int = 25,
) -> dict[str, int]:
    """Execute one non-blocking cycle of pending transcription + CRM outbox processing."""
    db_manager = create_connection_manager(settings)
    db_manager.initialize()
    try:
        with db_manager.session_scope() as session:
            transcripts_processed = process_pending_transcripts(
                session, settings, limit=transcript_batch_size
            )
        with db_manager.session_scope() as session:
            crm_processed = CrmOutboxDispatcher(settings).process_pending(
                session, limit=crm_batch_size
            )
        return {
            "transcripts_processed": transcripts_processed,
            "crm_events_processed": crm_processed,
        }
    finally:
        db_manager.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Dakini Caller background worker")
    parser.add_argument("--once", action="store_true", help="Run a single worker cycle and exit.")
    parser.add_argument(
        "--interval", type=int, default=10, help="Polling interval in seconds when looping."
    )
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.dakini_log_level)
    logger.info("Dakini worker started (once=%s, interval=%ss)", args.once, args.interval)

    while True:
        try:
            summary = run_worker_cycle(settings)
            if summary["transcripts_processed"] or summary["crm_events_processed"]:
                logger.info("Worker cycle completed: %s", summary)
        except Exception:
            logger.exception("Worker cycle failed")
        if args.once:
            break
        time.sleep(max(1, args.interval))


if __name__ == "__main__":
    main()
