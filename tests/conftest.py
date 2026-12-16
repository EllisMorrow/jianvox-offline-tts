import sys
from pathlib import Path

_app = str(Path(__file__).resolve().parent.parent / "app")
if _app not in sys.path:
    sys.path.insert(0, _app)
