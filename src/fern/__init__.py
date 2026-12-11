"""Fern — Minecraft mod environment manager for the terminal."""

__version__ = "0.1.0"


def main() -> None:
    from fern.cli import main as cli_main

    cli_main()
