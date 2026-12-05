"""Entry point for the installed Windows app (built with PyInstaller)."""
import sys
from robotrader.tray import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
