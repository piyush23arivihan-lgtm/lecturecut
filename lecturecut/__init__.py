"""lecturecut - automated first-pass review for raw lecture footage.."""
__version__ = "1.2.0"

# Must happen before torch / faster-whisper / ultralytics are imported anywhere,
# so that every model lands inside the app folder and stays portable.
from . import paths as _paths

_paths.configure()
