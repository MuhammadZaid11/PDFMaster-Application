"""Basic logging configuration for PDFMaster API."""

import logging


def configure_logging(level: str = "INFO") -> None:
    """Configure root application logging with a consistent structured format."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
