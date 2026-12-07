"""unsaid: find the context a message relies on but doesn't say."""

__version__ = "0.2.0"

from .analyze import Report, analyze  # noqa: E402
from .detectors import Gap, detect  # noqa: E402

__all__ = ["analyze", "detect", "Report", "Gap", "__version__"]
