"""The working folder of the wake-word tools. Set WAKE_WORK to an empty folder with about 15 GB of space."""

import os
from pathlib import Path

WORK = Path(os.environ.get("WAKE_WORK", "wake-work"))
