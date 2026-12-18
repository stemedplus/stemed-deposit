"""Turn a DOI or a pasted citation into a card: the plain description of one work that a member checks and edits.

* A DOI is read once from doi.org as CSL-JSON, which answers for Crossref DOIs (articles, chapters, proceedings)
  and DataCite DOIs (data sets, software, preprints, KC Works records) alike.
* A citation is searched in Crossref's public API (query.bibliographic). The best matches come back for the member
  to choose from; nothing is filled in until they choose. With no match, rough_card() splits the citation into
  authors, year and title for the member to finish.

Every network read goes through `get(url, accept) -> (status, text)`, so tests (and the form's workflow) can pass
their own. Nothing here sends anything to KC Works.
"""

import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request

DOI_ORG = "https://doi.org/"
CROSSREF_WORKS = "https://api.crossref.org/works"
CSL = "application/vnd.citationstyles.csl+json"
AGENT = "STEMEd-deposit/0.1 (https://github.com/stemedplus/stemed-deposit; mailto:{email})"
#: KC Works' own DataCite prefix: a DOI with it is already a KC Works record.
KCWORKS_PREFIX = "10.17613/"
#: Below this Crossref relevance score a citation match is not offered at all.
MIN_SCORE = 40.0

#: CSL type (and, for "speech", genre) -> KC Works resource type.
CSL_TYPES = {
    "article-journal": "textDocument-journalArticle",
    "journal-article": "textDocument-journalArticle",
    "article-magazine": "textDocument-magazineArticle",
    "article-newspaper": "textDocument-newspaperArticle",
    "chapter": "textDocument-bookSection",
    "book": "textDocument-book",
    "monograph": "textDocument-monograph",
    "paper-conference": "textDocument-proceedingsPaper",
    "proceedings-article": "textDocument-proceedingsPaper",
    "report": "textDocument-report",
    "thesis": "textDocument-thesis",
    "dissertation": "textDocument-thesis",
    "posted-content": "textDocument-preprint",
    "preprint": "textDocument-preprint",
    "article": "textDocument-preprint",
    "dataset": "dataset",
    "software": "software",
    "graphic": "image",
    "figure": "image-figure",
    "speech": "presentation",
    "post-weblog": "textDocument-blogPost",
    "review": "textDocument-review",
    "standard": "textDocument-technicalStandard",
    "entry": "textDocument-other",
    "document": "textDocument-other",
}

#: ISO 639-1 codes CSL gives -> the ISO 639-3 ids KC Works uses. Others are left for the member to pick.
LANGUAGES = {"en": "eng", "es": "spa", "fr": "fra", "de": "deu", "pt": "por", "it": "ita", "nl": "nld",
             "zh": "zho", "ja": "jpn", "ko": "kor", "ar": "ara", "ru": "rus", "tr": "tur", "sv": "swe",
             "no": "nor", "da": "dan", "fi": "fin", "pl": "pol", "el": "ell", "he": "heb", "hi": "hin"}


class LookupError_(ValueError):
    """A DOI or citation that couldn't be read. The message is written for the member."""


def default_get(email: str = ""):
    """A `get` that reads https URLs with a polite User-Agent. Returns (status, text); never raises for HTTP."""
    def get(url: str, accept: str = "application/json"):
        if not url.startswith("https://"):
            raise ValueError("https only")
        req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": AGENT.format(email=email or "none")})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310 - https only
                return r.status, r.read(5_000_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, ""
    return get


def clean_doi(text: str) -> str:
    """The bare DOI in text (a bare DOI, doi:..., or a doi.org link), lower-cased; '' if there is none."""
    text = urllib.parse.unquote((text or "").strip())
    text = re.sub(r"^(https?://)?(dx\.)?doi\.org/|^doi:\s*", "", text, flags=re.I)
    m = re.search(r"10\.\d{4,9}/[^\s\"<>]+", text)
    return m.group(0).rstrip(".,;)]").lower() if m else ""


def is_kcworks_doi(doi: str) -> bool:
    return clean_doi(doi).startswith(KCWORKS_PREFIX)


def _text(value) -> str:
    if isinstance(value, list):
        value = value[0] if value else ""
    value = re.sub(r"<jats:title>.*?</jats:title>", " ", str(value or ""), flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", value))).strip()


def _date(csl: dict) -> str:
    """EDTF date (YYYY, YYYY-MM or YYYY-MM-DD) from the first CSL date that has one."""
    for key in ("issued", "published-print", "published-online", "published", "created"):
        parts = ((csl.get(key) or {}).get("date-parts") or [[]])[0]
        parts = [p for p in parts if p not in (None, "")]
        if parts:
            try:
                nums = [int(p) for p in parts[:3]]
            except (TypeError, ValueError):
                continue
            return "-".join([f"{nums[0]:04d}", *(f"{n:02d}" for n in nums[1:])])
    return ""


def _people(entries) -> list[dict]:
    out = []
    for a in entries or []:
        orcid = re.sub(r"^https?://orcid\.org/", "", str(a.get("ORCID") or a.get("orcid") or "")).strip()
        if a.get("family"):
            out.append({"type": "personal", "family": _text(a["family"]), "given": _text(a.get("given", "")),
                        "orcid": orcid})
        elif a.get("literal") or a.get("name"):
            out.append({"type": "organizational", "name": _text(a.get("literal") or a.get("name")), "orcid": ""})
    return out


def _licence_urls(csl: dict) -> list[str]:
    """Licence URLs for the version of record or accepted manuscript (not text-mining licences)."""
    found = []
    for x in csl.get("license") or []:
        if isinstance(x, dict):
            if (x.get("content-version") or "").lower() == "tdm":
                continue
            url = x.get("URL") or x.get("url") or ""
        else:
            url = str(x)
        if url and url not in found:
            found.append(url)
    return found


def resource_type_for(csl: dict) -> str:
    kind = (csl.get("type") or "").lower()
    genre = (csl.get("genre") or "").lower()
    if kind == "speech":
        return "presentation-conferencePoster" if "poster" in genre else "presentation"
    return CSL_TYPES.get(kind, "")


def card_from_csl(csl: dict, doi: str = "") -> dict:
    """A card (see README) from one CSL-JSON record."""
    doi = clean_doi(doi or csl.get("DOI", ""))
    authors = _people(csl.get("author"))
    editors = _people(csl.get("editor"))
    title = _text(csl.get("title"))
    subtitle = _text(csl.get("subtitle"))
    if subtitle and subtitle.lower() not in title.lower():
        title = f"{title}: {subtitle}"
    kind = resource_type_for(csl)
    container = _text(csl.get("container-title"))
    issn = [s for s in (csl.get("ISSN") if isinstance(csl.get("ISSN"), list) else [csl.get("ISSN")]) if s]
    isbn = [s for s in (csl.get("ISBN") if isinstance(csl.get("ISBN"), list) else [csl.get("ISBN")]) if s]
    card = {
        "doi": doi,
        "resource_type": kind,
        "title": title,
        "creators": authors or [dict(e, role="editor") for e in editors],
        "date": _date(csl),
        "publisher": _text(csl.get("publisher")),
        "description": _text(csl.get("abstract")),
        "language": LANGUAGES.get(str(csl.get("language") or "").lower()[:2], ""),
        "licence_urls": _licence_urls(csl),
        "keywords": [k for k in (_text(s) for s in (csl.get("subject") or [])) if k][:12],
        "url": csl.get("URL", "") or (DOI_ORG + doi if doi else ""),
        "source": "doi",
    }
    if kind == "textDocument-journalArticle":
        card["journal"] = {"title": container, "volume": str(csl.get("volume") or ""),
                           "issue": str(csl.get("issue") or ""), "pages": str(csl.get("page") or ""),
                           "issn": issn[0] if issn else ""}
    elif kind in ("textDocument-bookSection", "textDocument-proceedingsPaper"):
        card["book"] = {"title": container, "pages": str(csl.get("page") or ""), "isbn": isbn[0] if isbn else "",
                        "place": _text(csl.get("publisher-place"))}
    elif kind in ("textDocument-book", "textDocument-monograph") and isbn:
        card["book"] = {"title": "", "pages": str(csl.get("number-of-pages") or ""), "isbn": isbn[0],
                        "place": _text(csl.get("publisher-place"))}
    if kind in ("presentation", "presentation-conferencePoster") and (csl.get("event") or csl.get("event-title")):
        card["meeting"] = {"title": _text(csl.get("event-title") or csl.get("event")),
                           "place": _text(csl.get("event-place"))}
    return card


def from_doi(doi: str, get=None) -> dict:
    """The card for a DOI. Raises LookupError_ with a member-facing message when it can't be read."""
    get = get or default_get()
    bare = clean_doi(doi)
    if not bare:
        raise LookupError_("That doesn't look like a DOI. DOIs start with 10. (for example 10.1000/xyz123).")
    status, body = get(DOI_ORG + urllib.parse.quote(bare, safe="/"), CSL)
    if status == 404:
        raise LookupError_(f"No record was found for DOI {bare}. Check it for typos.")
    if status != 200 or not body.strip():
        raise LookupError_(f"The DOI service didn't answer for {bare} (status {status}). Try again later.")
    try:
        csl = json.loads(body)
    except json.JSONDecodeError as e:
        raise LookupError_(f"The record for {bare} couldn't be read.") from e
    return card_from_csl(csl, bare)


def search_citation(citation: str, get=None, rows: int = 3) -> list[dict]:
    """Up to `rows` Crossref matches for a pasted citation, best first: [{doi, label, score}].

    A DOI inside the citation wins outright (score None). Matches below MIN_SCORE are dropped."""
    get = get or default_get()
    inside = clean_doi(citation)
    if inside:
        return [{"doi": inside, "label": citation.strip(), "score": None}]
    text = re.sub(r"\s+", " ", citation or "").strip()
    if len(text) < 15:
        raise LookupError_("Paste a fuller citation (authors, year and title) or a DOI.")
    query = urllib.parse.urlencode({"query.bibliographic": text[:1000], "rows": rows,
                                    "select": "DOI,title,author,issued,container-title,type,score"})
    status, body = get(f"{CROSSREF_WORKS}?{query}", "application/json")
    if status != 200:
        raise LookupError_(f"Crossref didn't answer (status {status}). Try again later, or fill in the card by hand.")
    out = []
    for item in (json.loads(body).get("message") or {}).get("items") or []:
        score = float(item.get("score") or 0)
        if score < MIN_SCORE or not item.get("DOI"):
            continue
        out.append({"doi": clean_doi(item["DOI"]), "label": label(item), "score": round(score, 1)})
    return out


def label(item: dict) -> str:
    """'Family et al. (2018). Title. Journal.' for showing a match to the member."""
    names = [a.get("family") or a.get("name") or "" for a in item.get("author") or []]
    names = [n for n in names if n]
    who = names[0] if len(names) == 1 else f"{names[0]} & {names[1]}" if len(names) == 2 else \
        f"{names[0]} et al." if names else ""
    year = _date(item)[:4]
    bits = [f"{who} ({year})." if who or year else "", _text(item.get("title")) + ".", _text(item.get("container-title"))]
    return " ".join(b for b in bits if b.strip(". ")).strip()


def rough_card(citation: str) -> dict:
    """A card started from a citation that matched nothing: authors, year and title where they can be told apart.

    Handles the common 'Authors (Year). Title. Rest' shape; anything else goes into the title for the member."""
    text = re.sub(r"\s+", " ", citation or "").strip()
    card = {"doi": "", "resource_type": "", "title": text, "creators": [], "date": "", "publisher": "",
            "description": "", "language": "", "licence_urls": [], "keywords": [], "url": "", "source": "citation"}
    m = re.match(r"^(?P<who>.+?)\s*\((?P<year>(19|20)\d{2})[a-z]?\)\.?\s*(?P<title>[^.?!]+[.?!]?)\s*(?P<rest>.*)$", text)
    if not m:
        y = re.search(r"\b(19|20)\d{2}\b", text)
        card["date"] = y.group(0) if y else ""
        return card
    card["date"] = m.group("year")
    card["title"] = m.group("title").rstrip(". ")
    who = re.sub(r"\bet al\.?", "", m.group("who")).replace("&", ",").replace(" and ", ",")
    # "Family, G. H., Family2, G." -> pairs
    parts = [p.strip() for p in who.split(",") if p.strip()]
    i = 0
    while i < len(parts):
        family = parts[i]
        given = parts[i + 1] if i + 1 < len(parts) and re.fullmatch(r"([A-Z]\.?\s?-?)+|[A-Z][a-z]+( [A-Z]\.)*", parts[i + 1]) else ""
        card["creators"].append({"type": "personal", "family": family, "given": given, "orcid": ""})
        i += 2 if given else 1
    return card
