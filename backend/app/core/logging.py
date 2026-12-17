"""Process-wide logging setup."""

import logging


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        force=True,
    )
    # Would log the address of every call to the payment provider.
    logging.getLogger("httpx").setLevel(logging.WARNING)
