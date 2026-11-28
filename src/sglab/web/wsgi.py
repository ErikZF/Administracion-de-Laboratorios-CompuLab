"""WSGI entrypoint for production servers.

    gunicorn --config gunicorn.conf.py sglab.web.wsgi:app

Configuration comes from the environment (see ``sglab.web.config``).
"""

from __future__ import annotations

import logging

from sglab import __version__
from sglab.web.app import create_app
from sglab.web.config import Settings
from sglab.web.logging_config import configure_logging

settings = Settings.from_env()
configure_logging(settings.log_level, settings.log_format)
logging.getLogger("sglab.web").info(
    "Starting SGLab %s", __version__, extra={"config": settings.describe()}
)

app = create_app(settings=settings)
