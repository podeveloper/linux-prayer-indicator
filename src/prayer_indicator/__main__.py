"""Allow ``python -m prayer_indicator`` to launch the indicator."""

from .app import main

if __name__ == "__main__":
    raise SystemExit(main())
