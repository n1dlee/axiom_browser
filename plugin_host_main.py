"""Frozen entrypoint for the isolated ONCA plugin worker."""

from plugins.runner import main


if __name__ == "__main__":
    raise SystemExit(main())
