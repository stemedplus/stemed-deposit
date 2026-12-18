"""Check import records before anything is sent, and split them into batches.

KC Works' import API has no dry run, so everything that can be caught here is: the four required fields, the
journal title articles need, ids that must come from KC Works' own lists, DOIs that are already KC Works records,
missing or repeated files. Messages are written for the member.
"""

import re

from .convert import LICENCE_IDS, RESOURCE_TYPES
from .lookup import is_kcworks_doi

MAX_TITLE = 380
#: Ian Scott's advice until asynchronous uploads arrive: at most 100 works per request, very large files alone.
MAX_BATCH = 100
LARGE_FILE = 2 * 1024 ** 3
MAX_FILE = 500 * 1024 ** 3
EDTF = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?(/\d{4}(-\d{2}(-\d{2})?)?)?$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def problems(record: dict) -> list[str]:
    """What must be fixed in one import record before it can be sent ([] when it's ready)."""
    m = record.get("metadata", {})
    out = []
    title = m.get("title", "")
    if not title:
        out.append("Add a title.")
    elif len(title) > MAX_TITLE:
        out.append(f"Shorten the title to {MAX_TITLE} characters or fewer (it has {len(title)}).")
    rtype = (m.get("resource_type") or {}).get("id", "")
    if not rtype:
        out.append("Choose what kind of work this is.")
    elif rtype not in RESOURCE_TYPES:
        out.append(f"'{rtype}' isn't one of KC Works' kinds of work.")
    if not m.get("creators"):
        out.append("Add at least one author or creator.")
    for i, c in enumerate(m.get("creators", []), 1):
        p = c.get("person_or_org", {})
        if not (p.get("family_name") if p.get("type") == "personal" else p.get("name")):
            out.append(f"Author {i} needs a family name (or an organization's name).")
    date = m.get("publication_date", "")
    if not date:
        out.append("Add the date it was published or shared (a year is enough).")
    elif not EDTF.match(date):
        out.append(f"Write the date as a year, year-month or year-month-day (for example 2024-05), not '{date}'.")
    if rtype == "textDocument-journalArticle" and not (record.get("custom_fields", {}).get("journal:journal") or {}).get("title"):
        out.append("Add the journal's name.")
    for r in m.get("rights", []):
        if r.get("id") not in LICENCE_IDS:
            out.append(f"'{r.get('id')}' isn't one of KC Works' licences.")
    doi = (record.get("pids", {}).get("doi") or {}).get("identifier", "")
    dois = [i["identifier"] for i in m.get("identifiers", []) if i.get("scheme") == "doi"]
    if any(is_kcworks_doi(d) for d in dois) and not doi:
        out.append("This DOI is already a KC Works record. Ask for it to be added to the STEMEd+ Library instead "
                   "of depositing it again.")
    owners = record.get("parent", {}).get("access", {}).get("owned_by", [])
    if not owners or not owners[0].get("full_name") or not EMAIL.match(owners[0].get("email", "")):
        out.append("The depositor's name and email address are needed.")
    files = record.get("files", {})
    if files.get("enabled") and not files.get("entries"):
        out.append("Attach the file, or mark this work as a link only.")
    for name, f in (files.get("entries") or {}).items():
        if int(f.get("size") or 0) <= 0:
            out.append(f"The file {name} is empty.")
        elif int(f["size"]) > MAX_FILE:
            out.append(f"The file {name} is larger than KC Works' 500 GB limit.")
    return out


def batch_problems(records: list[dict]) -> list[str]:
    """Problems that only show across a batch: two works with the same import id, or the same file name."""
    out, ids, names = [], {}, {}
    for n, r in enumerate(records, 1):
        rid = next((i["identifier"] for i in r.get("metadata", {}).get("identifiers", []) if i.get("scheme") == "import-recid"), "")
        if rid in ids:
            out.append(f"Works {ids[rid]} and {n} are the same work.")
        ids.setdefault(rid, n)
        for name in (r.get("files", {}).get("entries") or {}):
            if name in names:
                out.append(f"Works {names[name]} and {n} both have a file named {name}; file names must differ.")
            names.setdefault(name, n)
    return out


def batches(records: list[dict]) -> list[list[dict]]:
    """Records split as KC Works advises: any work with a very large file goes alone; the rest in groups of 100."""
    alone, rest = [], []
    for r in records:
        sizes = [int(f.get("size") or 0) for f in (r.get("files", {}).get("entries") or {}).values()]
        (alone if any(s >= LARGE_FILE for s in sizes) else rest).append(r)
    return [[r] for r in alone] + [rest[i:i + MAX_BATCH] for i in range(0, len(rest), MAX_BATCH)]
