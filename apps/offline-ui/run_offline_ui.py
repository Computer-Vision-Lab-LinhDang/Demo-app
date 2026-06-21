#!/usr/bin/env python3
import sys
from pathlib import Path


def main():
    app_root = Path(__file__).resolve().parent
    project_root = app_root.parents[1]
    sys.path.insert(0, str(app_root))
    sys.path.insert(0, str(project_root / "src"))

    try:
        from fingerprint_offline_ui.app import main as qt_main
    except ImportError as exc:
        raise SystemExit("PyQt5 offline UI dependencies are missing: {}".format(exc))

    return qt_main(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
