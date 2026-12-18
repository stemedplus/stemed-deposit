"""Build the form's site: the pages in site/ plus the lists the page reads (kinds of work, KC Works' resource types
and licences), all from this package so the page and the converter can't drift apart.

    python -m stemed_deposit.site OUT_DIR
"""

import json
import shutil
import sys
from pathlib import Path

from .check import LARGE_FILE, MAX_BATCH, MAX_TITLE
from .convert import LICENCES, RESOURCE_TYPES, STEMED_KINDS
from .lookup import CSL_TYPES, KCWORKS_PREFIX, LANGUAGES, MIN_SCORE

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"


def page_data() -> dict:
    return {
        "kinds": [{"label": k, "resource_type": t, "keyword": w} for k, (t, w) in STEMED_KINDS.items()],
        "resource_types": [{"id": i, "title": t} for i, t in RESOURCE_TYPES.items()],
        "licences": [{"id": x["id"], "title": x["title"], "url": x["url"]} for x in LICENCES],
        "csl_types": CSL_TYPES,
        "languages": LANGUAGES,
        "kcworks_prefix": KCWORKS_PREFIX,
        "min_score": MIN_SCORE,
        "max_title": MAX_TITLE,
        "max_batch": MAX_BATCH,
        "large_file": LARGE_FILE,
    }


def build(out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(SITE, out)
    (out / "deposit-data.json").write_text(json.dumps(page_data(), ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else "_site"))
