# conftest.py
# Ensure project package path is available so tests importing `project_root.*` work when pytest
import sys
import os
ROOT = os.path.abspath(os.path.dirname(__file__))
PARENT = os.path.abspath(os.path.join(ROOT, '..'))
# Insert parent dir so `import project_root...` resolves to the package directory next to the test runner
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)
