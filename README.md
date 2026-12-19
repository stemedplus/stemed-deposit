# STEMEd+ Deposit

Bulk upload to the [STEMEd+ Library](https://works.hcommons.org/collections/stemedplus) on Knowledge Commons Works
(KC Works). A member pastes DOIs or citations (or starts a blank card), checks and edits a card for each work,
attaches files, and submits. STEMEd+ then imports the works into the Library as review requests, owned by the member.

This repository is built in three steps:

1. **Lookup and converter** (this step): DOI or citation in, KC Works import record out, with checks. It sends
   nothing to KC Works.
2. **The form**: paste, review and edit cards, attach files or mark a work "link only", submit.
3. **The import workflow**: confirm who is depositing, import into the STEMEd+ Library as review requests in batches
   of 100 or fewer, and report back with links.

## How a work is described

| Step | Module | What it does |
| --- | --- | --- |
| DOI → card | `lookup.from_doi` | Reads the DOI from doi.org as CSL-JSON (Crossref and DataCite DOIs alike). |
| Citation → matches | `lookup.search_citation` | Searches Crossref; returns up to three matches for the member to choose. A DOI inside the citation wins. |
| Citation, no match → card | `lookup.rough_card` | Splits "Authors (Year). Title. …" into fields for the member to finish. |
| Card → import record | `convert.to_import` | Builds the metadata object KC Works' import API takes. |
| What to fix | `check.problems`, `check.batch_problems` | Messages for the member before anything is sent. |
| Batches | `check.batches` | Works with very large files go alone; the rest in groups of 100. |

### The card

A card is the plain description a member sees and edits:

```json
{
  "doi": "10.5555/icecream.2025.001",
  "resource_type": "textDocument-journalArticle",
  "title": "Measuring love for ice cream: A concept inventory",
  "creators": [{"type": "personal", "family": "Ruiz", "given": "Ana", "orcid": "0000-0002-1825-0097", "kc_username": "aruiz"}],
  "date": "2025-03-10",
  "publisher": "…",
  "description": "…",
  "language": "eng",
  "licence_urls": ["http://creativecommons.org/licenses/by/4.0/"],
  "licence": "",
  "keywords": ["…"],
  "journal": {"title": "…", "volume": "148", "issue": "3-4", "pages": "345-361", "issn": "0165-0009"},
  "book": {"title": "…", "pages": "…", "isbn": "…", "place": "…"},
  "meeting": {"title": "…", "place": "…"},
  "files": [{"name": "ruiz-2025.pdf", "size": 2048}]
}
```

`licence` (a KC Works licence id the member picks) wins over `licence_urls` (found by the lookup).

### What goes to KC Works

Following KC Works' [import API documentation](https://mesh-research.github.io/knowledge-commons-works/reference/api.html#streamlined-import-api)
and [metadata reference](https://mesh-research.github.io/knowledge-commons-works/reference/metadata.html):

* **Required fields**: title, resource type, publication date (EDTF: year, year-month or year-month-day) and at least
  one creator; journal articles also need the journal's name.
* **Existing DOIs** go in `pids.doi` with `"provider": "external"`, so KC Works doesn't mint a second DOI, and in
  `identifiers` with scheme `doi`.
* **Import ID** (`import-recid`): the DOI when there is one; otherwise `stemedplus-` plus a hash of the depositor and
  the work's title and date, so a card sent twice is recognized as the same work. KC Works answers `409 Conflict`
  with a link when a work is already there.
* **DOIs starting 10.17613/** are already KC Works records: they are not deposited again; the member is asked to
  have the existing record added to the Library.
* **Owner**: `parent.access.owned_by` is the member (full name, email, KC username).
* **Kinds of work**: KC Works' own list (`stemed_deposit/data/resource_types.json`). The form offers STEMEd+'s
  common kinds first (`convert.STEMED_KINDS`). KC Works has no "instrument" type, so instruments are deposited as
  `other` with the keyword "instrument".
* **Licences**: KC Works' list (`stemed_deposit/data/licenses.json`), matched from licence URLs. Text-mining
  licences are ignored. A publisher licence that isn't open isn't matched, and the member chooses.

The two lists in `stemed_deposit/data/` are copied from KC Works' repository; each file names the copy it came from.

## The form (step 2)

`site/` holds the page members use; `site/deposit.js` does the same lookups and checks as the Python (tests compare
the two on the same records). The page:

1. **About you**: name, email (the one on their Knowledge Commons account), KC username, ORCID.
2. **Your files**: the link to a Google Drive folder shared as "Anyone with the link". The page lists its files
   (Google Docs, Sheets and Slides are left out: members download them as PDF, Word or Excel first).
3. **Your works**: paste DOIs or citations, one per line, or add blank cards. A DOI fills in its card; a citation
   shows up to three Crossref matches to choose from, or starts a card from the citation. Each card shows what still
   needs fixing. A file whose name contains the end of the work's DOI is attached automatically.
4. **Submit**: shows what's left to fix across all works. Until submitting opens (step 3), members can download a
   copy of what they would send (`stemed-deposit/1` JSON: owner, Drive folder, works).

The page also tells members:

* A folder must be set to "anyone with the link," which some members may not want even briefly. Those members could
  use a Google Form with file upload instead, which keeps files private but needs a Google sign-in. That could be a
  later addition.
* Very large files, such as big data sets, still go one at a time on KC Works' side. That's handled already.

### Publishing it

`Publish the form` (`.github/workflows/pages.yml`) builds the page on every change to `main` and publishes it to
https://stemedplus.github.io/stemed-deposit/. It needs:

* **GitHub Pages** on, with Source set to "GitHub Actions" (Settings › Pages).
* **Actions variables** (Settings › Secrets and variables › Actions › Variables):
  * `DRIVE_API_KEY`: a Google API key with only the Google Drive API allowed, restricted to the website
    `https://stemedplus.github.io/*`. It can read only folders shared with "anyone with the link". It is written into
    the published page (a browser key has to be), never into this repository.
  * `SUBMIT_OPEN`: leave unset (or `false`) until the import workflow is ready; `true` turns the Submit button on.

The page has `noindex` while it's a preview.

## Try it

Python 3.11 or later, no other packages.

```bash
python -m unittest discover -s tests
python -m stemed_deposit preview 10.1234/example "Ruiz, A. (2022). A title. A journal." \
    --name "Ana Ruiz" --email ana@example.edu --kc-username aruiz
```

`preview` looks works up (doi.org and Crossref only) and prints each card, its import record and what still needs
fixing. It never contacts KC Works.

## Still to confirm with KC Works

* That `pids.doi` with `"provider": "external"` is accepted by the import API (the metadata reference says so for
  the REST API).
* Whether a "link only" work (no files) can go through the import API, which lists `files` as required.
