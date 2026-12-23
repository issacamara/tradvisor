"""Executable Cloud Run Job entrypoint for one analytical publication."""

import logging

from backend.observability import OPERATIONAL_EVENT, OPERATIONAL_LOGGER, configure_json_stdout
from backend.jobs.runtime import run_from_environment


LOGGER = logging.getLogger(f"{OPERATIONAL_LOGGER}.{__name__}")


if __name__ == "__main__":
    configure_json_stdout()
    try:
        run_from_environment()
    except Exception as error:
        LOGGER.error(
            OPERATIONAL_EVENT,
            extra={"tradvisor": {
                "event": "command.daily_publication",
                "outcome": "failed",
                "error_class": type(error).__name__,
            }},
        )
        raise
