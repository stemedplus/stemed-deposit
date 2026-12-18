"""Turn a checked card into the metadata object KC Works' import API takes (one per work).

The shape follows the "Example import request" and metadata reference in KC Works' documentation
(https://mesh-research.github.io/knowledge-commons-works/reference/api.html#streamlined-import-api):

* `metadata`: resource_type, creators, title, publication_date (the four required fields), plus publisher,
  description, languages, rights, identifiers.
* `custom_fields`: journal:journal for articles, imprint:imprint for chapters and books, meeting:meeting for
  talks and posters, kcr:user_defined_tags for keywords.
* `pids.doi` with provider "external" when the work already has a DOI, so KC Works doesn't mint a second one.
* `parent.access.owned_by`: the member who deposits it (full name, email, KC username).
* `files.entries`: the files that go with it, matched by file name.
"""

import hashlib
import json
import re
from pathlib import Path

from .lookup import clean_doi, is_kcworks_doi

DATA = Path(__file__).resolve().parent / "data"
RESOURCE_TYPES = {t["id"]: t["title"] for t in json.loads((DATA / "resource_types.json").read_text())["types"]}
LICENCES = json.loads((DATA / "licenses.json").read_text())["licenses"]
LICENCE_IDS = {x["id"]: x["title"] for x in LICENCES}

#: Kinds of work the STEMEd+ form offers first, with the KC Works type each becomes and a keyword it adds.
#: KC Works has no "instrument" type, so instruments are deposited as documents tagged "instrument".
STEMED_KINDS = {
    "Journal article": ("textDocument-journalArticle", ""),
    "Preprint": ("textDocument-preprint", ""),
    "Data set": ("dataset", ""),
    "Instrument (survey, concept inventory, protocol, rubric)": ("textDocument-other", "instrument"),
    "Poster": ("presentation-conferencePoster", ""),
    "Slides or talk": ("presentation-slides", ""),
    "Teaching material": ("instructionalResource-other", ""),
    "Curriculum": ("instructionalResource-curriculum", ""),
    "Lesson plan": ("instructionalResource-lessonPlan", ""),
    "Report": ("textDocument-report", ""),
    "Book chapter": ("textDocument-bookSection", ""),
    "Software or code": ("software", ""),
}


def _norm_url(url: str) -> str:
    url = re.sub(r"^https?://(www\.)?", "", (url or "").strip().lower())
    url = re.sub(r"(legalcode|deed\.[a-z-]+)(\.[a-z]+)?$", "", url)
    return url.rstrip("/")


_BY_URL = {_norm_url(x["url"]): x["id"] for x in LICENCES if x["url"]}


def licence_id(urls_or_id) -> str:
    """The KC Works licence id for a licence URL (or list of them) or an id; '' when none is known."""
    items = urls_or_id if isinstance(urls_or_id, list) else [urls_or_id]
    for item in items:
        item = (item or "").strip()
        if item.lower() in LICENCE_IDS:
            return item.lower()
        found = _BY_URL.get(_norm_url(item))
        if found:
            return found
    return ""


def import_id(card: dict, owner: dict) -> str:
    """The work's import identifier: its DOI if it has one, otherwise one made from who deposits it and the work's
    title and date, so the same card sent twice is recognized as the same work."""
    doi = clean_doi(card.get("doi", ""))
    if doi:
        return doi
    basis = "|".join([(owner.get("kc_username") or owner.get("email") or "").lower(),
                      re.sub(r"\W+", " ", card.get("title", "")).strip().lower(), card.get("date", "")])
    return "stemedplus-" + hashlib.sha256(basis.encode()).hexdigest()[:16]


def _person(p: dict) -> dict:
    if p.get("type") == "organizational" or (p.get("name") and not p.get("family")):
        out = {"type": "organizational", "name": p.get("name", "").strip()}
    else:
        family, given = p.get("family", "").strip(), p.get("given", "").strip()
        out = {"type": "personal", "name": f"{family}, {given}".strip(", "), "family_name": family}
        if given:
            out["given_name"] = given
    ids = []
    if p.get("orcid"):
        ids.append({"identifier": p["orcid"].strip(), "scheme": "orcid"})
    if p.get("kc_username"):
        ids.append({"identifier": p["kc_username"].strip(), "scheme": "kc_username"})
    if ids:
        out["identifiers"] = ids
    entry = {"person_or_org": out, "role": {"id": p.get("role") or "author"}}
    if p.get("affiliation"):
        entry["affiliations"] = [{"name": p["affiliation"].strip()}]
    return entry


def _compact(d: dict) -> dict:
    return {k: v for k, v in d.items() if v not in ("", None, [], {})}


def to_import(card: dict, owner: dict, files: list[dict] | None = None) -> dict:
    """The import API metadata object for one card.

    owner: {"full_name", "email", "kc_username"(optional), "orcid"(optional)}: the member depositing it.
    files: [{"name", "size"}] for the files sent with this work (card["files"] is used when this is None)."""
    files = card.get("files", []) if files is None else files
    doi = clean_doi(card.get("doi", ""))
    keywords = list(dict.fromkeys(k.strip() for k in card.get("keywords", []) if k and k.strip()))
    identifiers = [{"identifier": import_id(card, owner), "scheme": "import-recid"}]
    if doi:
        identifiers.append({"identifier": doi, "scheme": "doi"})
    journal = card.get("journal") or {}
    book = card.get("book") or {}
    if journal.get("issn"):
        identifiers.append({"identifier": journal["issn"], "scheme": "issn"})
    if book.get("isbn") and card.get("resource_type") in ("textDocument-book", "textDocument-monograph"):
        identifiers.append({"identifier": book["isbn"], "scheme": "isbn"})
    if card.get("url") and not doi:
        identifiers.append({"identifier": card["url"], "scheme": "url"})
    lic = licence_id(card.get("licence") or card.get("licence_urls") or [])
    metadata = _compact({
        "resource_type": {"id": card.get("resource_type", "")} if card.get("resource_type") else None,
        "creators": [_person(p) for p in card.get("creators", [])],
        "title": card.get("title", "").strip(),
        "publication_date": card.get("date", "").strip(),
        "publisher": card.get("publisher", "").strip(),
        "description": card.get("description", "").strip(),
        "languages": [{"id": card["language"]}] if card.get("language") else None,
        "rights": [{"id": lic}] if lic else None,
        "identifiers": identifiers,
    })
    custom = {}
    if card.get("resource_type") == "textDocument-journalArticle" or journal.get("title"):
        custom["journal:journal"] = _compact({k: journal.get(k, "") for k in ("title", "volume", "issue", "pages", "issn")})
    if book and any(book.values()):
        custom["imprint:imprint"] = _compact({k: book.get(k, "") for k in ("title", "pages", "isbn", "place")})
    if card.get("meeting") and any(card["meeting"].values()):
        custom["meeting:meeting"] = _compact(card["meeting"])
    if keywords:
        custom["kcr:user_defined_tags"] = keywords
    record = {"metadata": metadata}
    custom = {k: v for k, v in custom.items() if v}
    if custom:
        record["custom_fields"] = custom
    if doi and not is_kcworks_doi(doi):
        record["pids"] = {"doi": {"identifier": doi, "provider": "external"}}
    owner_ids = [{"identifier": owner["kc_username"], "scheme": "kc_username"}] if owner.get("kc_username") else []
    if owner.get("orcid"):
        owner_ids.append({"identifier": owner["orcid"], "scheme": "orcid"})
    record["parent"] = {"access": {"owned_by": [_compact({"full_name": owner.get("full_name", "").strip(),
                                                          "email": owner.get("email", "").strip(),
                                                          "identifiers": owner_ids})]}}
    record["files"] = {"enabled": bool(files),
                       **({"entries": {f["name"]: {"key": f["name"], "size": int(f["size"])} for f in files}} if files else {})}
    return record


def apply_kind(card: dict, kind: str) -> dict:
    """The card with a STEMEd+ kind of work chosen (sets the KC Works type and adds its keyword)."""
    rtype, keyword = STEMED_KINDS[kind]
    card = dict(card, resource_type=rtype)
    if keyword and keyword not in card.get("keywords", []):
        card["keywords"] = [*card.get("keywords", []), keyword]
    return card
