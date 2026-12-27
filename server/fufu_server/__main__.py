"""Allow ``python -m fufu_server`` from the server directory."""

from .app import main

if __name__ == "__main__":
    raise SystemExit(main())
