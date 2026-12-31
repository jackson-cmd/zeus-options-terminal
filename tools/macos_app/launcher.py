"""What ZEUS Terminal.app runs first (the PyInstaller entry script).

The app holds the zeus/ folder as plain files, the same ones the wheel holds, and the packages
from requirements.txt frozen next to them. This puts zeus/ on the path and hands over to
zeus/zeus_desktop.py, which opens the window or, when the app is called like a Python
interpreter by one of ZEUS's own helper processes, runs that script.
"""
import os
import sys

sys.path.insert(0, os.path.join(sys._MEIPASS, "zeus"))

import zeus_desktop  # noqa: E402

sys.exit(zeus_desktop.main())
