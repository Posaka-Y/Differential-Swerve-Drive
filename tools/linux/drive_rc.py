#!/usr/bin/env python3
"""Run the mini PC drive controller over Central V2 USB."""
from canable_rc import run_cli


if __name__ == "__main__":
    run_cli(central_v2_default=True)
