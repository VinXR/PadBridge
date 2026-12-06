"""Launcher without console window (used by the exe build and by "Start with Windows" when run from source)."""
import sys

from padbridge.app import main

sys.exit(main())
