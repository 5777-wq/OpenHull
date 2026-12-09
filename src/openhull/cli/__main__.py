"""``python -m openhull.cli`` entry point (MCP shells out to it)."""

from . import main

if __name__ == "__main__":
    raise SystemExit(main())
