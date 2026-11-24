"""Rebuild a course map with right-wall scan corrections."""

from drive_map import cli

if __name__ == "__main__":
    cli(description=__doc__, rebuild=True, wall_aligned=True)
