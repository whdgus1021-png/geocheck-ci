"""geocheck-ci - AI-search readiness regression tests for CI pipelines."""

from .model import TOOL_NAME, TOOL_VERSION

__all__ = ["TOOL_NAME", "TOOL_VERSION", "__version__"]
__version__ = TOOL_VERSION
