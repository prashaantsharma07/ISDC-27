"""ISDC 2027 ground station: pilot, mission, front-cam and down-cam laptops."""
import os as _os
import sys as _sys

# OS-specific parts (capture backend, radio port, who holds the port) come from the platform layer at
# the repo root, so the same code runs on Linux, Windows and macOS. Without it: the old behaviour.
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))))
try:
    import teammars_platform as tp
except ImportError:
    tp = None
