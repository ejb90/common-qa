"""Console launcher for the packaged Streamlit web application."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from collections.abc import Sequence
from importlib.resources import files


def launch_webapp(arguments: Sequence[str] = ()) -> int:
    """Start Streamlit with the packaged application and return its exit code."""
    if importlib.util.find_spec("streamlit") is None:
        raise RuntimeError('The dashboard requires Streamlit; install "common-qa[web]".')
    app_path = files("common_qa.webapp").joinpath("app.py")
    result = subprocess.run(
        [sys.executable, "-m", "streamlit", "run", str(app_path), *arguments], check=False
    )
    return result.returncode


def main() -> None:
    """Start Streamlit with common-qa's packaged application module."""
    raise SystemExit(launch_webapp(sys.argv[1:]))
