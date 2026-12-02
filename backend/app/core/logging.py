import logging


def configure_logging(level: str = "INFO") -> None:
    """Configure application logging once, keeping uvicorn's handlers intact."""
    normalized = level.upper()
    numeric_level = getattr(logging, normalized, logging.INFO)
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=numeric_level,
            format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        )
    logging.getLogger("app").setLevel(numeric_level)
