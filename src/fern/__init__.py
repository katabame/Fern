"""Fern — Minecraft mod environment manager for the terminal."""

__version__ = "0.4.0"


def main() -> None:
    import sys

    # On Windows, redirected stdout/stderr default to the ANSI code page
    # (e.g. cp1252), which cannot encode the Japanese messages.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    from fern.cli import main as cli_main

    cli_main()
