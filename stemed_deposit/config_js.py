"""Write the form's config.js from the deploy workflow's settings (environment variables), so the Drive key never
sits in the repository.

    DRIVE_API_KEY=... SUBMIT_OPEN=false python -m stemed_deposit.config_js OUT_DIR/config.js
"""

import json
import os
import sys
from pathlib import Path

HEAD = ("/* Written by the deploy workflow from the repository's Actions variables. The Drive key is restricted to the\n"
        " * Google Drive API and to stemedplus.github.io, and reads only folders shared with \"anyone with the link\". */\n")


def text(key: str, submit_open: bool) -> str:
    return HEAD + "window.STEMED_DEPOSIT = " + json.dumps({"driveApiKey": key, "submitOpen": submit_open}) + ";\n"


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(text(os.environ.get("DRIVE_API_KEY", "").strip(),
                                      os.environ.get("SUBMIT_OPEN", "").strip().lower() == "true"))
