import logging
from pathlib import Path
from datetime import datetime

def get_logger(name: str = "automation", level=logging.INFO):
    """
    Returns a logger that logs to a daily file.
    """
    logger = logging.getLogger(name)
    logger.setLevel(level)

    if not logger.handlers:
        # Get the src directory (parent of utils)
        src_dir = Path(__file__).parent.parent
        log_dir = src_dir / "logs"
        log_dir.mkdir(exist_ok=True)

        # Daily log file
        log_file = log_dir / f"automation_{datetime.now().strftime('%Y%m%d')}.log"
        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setLevel(level)

        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        file_handler.setFormatter(formatter)

        # Add only file handler (no console)
        logger.addHandler(file_handler)

    return logger

# Alias for backward compatibility
setup_logger = get_logger 