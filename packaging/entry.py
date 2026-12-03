"""Frozen-bundle entrypoint for PyInstaller / Nuitka builds."""
import sys

from vibepet.cli import main

if __name__ == "__main__":
    sys.exit(main())
