from __future__ import annotations

import os
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parent
else:
    ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DEBUG_DIR = DATA_DIR / "debug"
PROFILE_DIR = ROOT / ".profile"

SUMMARY_JSON = DATA_DIR / "summary.json"
DASHBOARD_HTML = DATA_DIR / "dashboard.html"
TIMETABLE_HTML = DATA_DIR / "课表.html"

V8_URL = "https://v8.chaoxing.com/"
SPACE_URL = "https://i.chaoxing.com/base"
COURSE_PAGE_HINT = "https://i.chaoxing.com/base"

DEFAULT_PORT = int(os.environ.get("XXT_PORT", "8765"))
LOGIN_TIMEOUT = int(os.environ.get("XXT_LOGIN_TIMEOUT", "600"))
HEADLESS = os.environ.get("XXT_HEADLESS", "1") not in ("0", "false", "False")

for _d in (DATA_DIR, DEBUG_DIR, PROFILE_DIR):
    _d.mkdir(parents=True, exist_ok=True)
