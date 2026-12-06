"""unsaid: find the context a message relies on but doesn't say."""

from .analyze import Report, analyze
from .detectors import Gap, detect

__all__ = ["analyze", "detect", "Report", "Gap"]
__version__ = "0.1.0"
