"""P6XER MCP Server — Primavera P6 XER schedule analysis via Model Context Protocol."""
from importlib.metadata import PackageNotFoundError, version as _dist_version

try:
    __version__ = _dist_version("p6xer-mcp-server")
except PackageNotFoundError:  # running from a source tree that is not installed
    __version__ = "0.0.0+unknown"
