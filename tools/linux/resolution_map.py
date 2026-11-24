"""Rebuild a surveyed course map at a selected resolution."""

from drive_map import cli

if __name__ == "__main__":
    cli(description=__doc__, rebuild=True)
