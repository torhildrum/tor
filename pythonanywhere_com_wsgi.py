"""WSGI entrypoint for PythonAnywhere.

Source code location:
    /home/torhildrum/tor

This project is currently a Streamlit app (`app.py`), which is not a native WSGI
framework app. The file below still exposes a valid `application` callable so
PythonAnywhere can load the web app config safely.

If you later add a Flask/Django/FastAPI-WSGI app, this loader will auto-detect
it from `app.py` (attributes: `application` or `app`).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable, Iterable

PROJECT_HOME = Path("/home/torhildrum/tor")
VENV_SITE_PACKAGES = Path("/home/torhildrum/.virtualenvs/tor/lib/python3.10/site-packages")

# Ensure project and virtualenv are importable when PythonAnywhere boots WSGI.
if str(PROJECT_HOME) not in sys.path:
    sys.path.insert(0, str(PROJECT_HOME))

if VENV_SITE_PACKAGES.exists() and str(VENV_SITE_PACKAGES) not in sys.path:
    sys.path.insert(0, str(VENV_SITE_PACKAGES))

os.chdir(PROJECT_HOME)


def _fallback_wsgi_app(environ: dict, start_response: Callable) -> Iterable[bytes]:
    body = (
        "WSGI loaded, but no native WSGI app was found in /home/torhildrum/tor/app.py.\n"
        "\n"
        "This repository currently exposes a Streamlit UI.\n"
        "Run it separately with:\n"
        "  streamlit run /home/torhildrum/tor/app.py --server.address 0.0.0.0 --server.port $PORT\n"
    ).encode("utf-8")

    start_response(
        "200 OK",
        [
            ("Content-Type", "text/plain; charset=utf-8"),
            ("Content-Length", str(len(body))),
        ],
    )
    return [body]


application = _fallback_wsgi_app

try:
    import app as app_module

    if hasattr(app_module, "application"):
        application = app_module.application
    elif hasattr(app_module, "app"):
        application = app_module.app
except Exception:
    # Keep the fallback application active so WSGI boot does not fail hard.
    pass
