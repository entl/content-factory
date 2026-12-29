"""A render command: `python line_render.py <clip> <episode folder> <name>`."""

import shutil
import sys
from pathlib import Path

if __name__ == "__main__":
    clip, episode, name = sys.argv[1:]
    shutil.copy(clip, Path(episode) / "out" / f"{name}.mp4")
