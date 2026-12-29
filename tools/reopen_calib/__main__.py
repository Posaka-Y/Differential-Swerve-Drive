"""Entrypoint for `python3 -m tools.reopen_calib`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
