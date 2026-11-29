"""WSGI entrypoint for production servers.

    gunicorn --config gunicorn.conf.py compulab.web.wsgi:app

Configuration comes from the environment (see ``compulab.web.config``).
"""

from __future__ import annotations

import logging

from compulab import __version__
from compulab.web.app import create_app
from compulab.web.config import Settings
from compulab.web.logging_config import configure_logging

settings = Settings.from_env()
configure_logging(settings.log_level, settings.log_format)
logging.getLogger("compulab.web").info(
    "Starting CompuLab %s", __version__, extra={"config": settings.describe()}
)

app = create_app(settings=settings)
