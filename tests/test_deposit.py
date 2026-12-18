import json
import unittest
from pathlib import Path

from stemed_deposit import check, convert, lookup
from stemed_deposit.__main__ import main

FIX = Path(__file__).resolve().parent / "fixtures"
OWNER = {"full_name": "Ana Ruiz", "email": "ana@example.edu", "kc_username": "aruiz"}


def fixture(name):
    return (FIX / name).read_text()


def fake_get(routes):
    calls = []

    def get(url, accept="application/json"):
        calls.append((url, accept))
        for start, (status, body) in routes.items():
            if url.startswith(start):
                return status, body
        return 404, ""
    get.calls = calls
    return get


ARTICLE = lookup.card_from_csl(json.loads(fixture("crossref_article.json")))


class Dois(unittest.TestCase):
    def test_finds_the_doi_in_any_common_form(self):
        for text in ("10.5555/ABC.1", "doi:10.5555/abc.1", "https://doi.org/10.5555/abc.1", "http://dx.doi.org/10.5555/abc.1.",
                     "Ruiz (2025). Title. https://doi.org/10.5555/abc.1"):
            self.assertEqual(lookup.clean_doi(text), "10.5555/abc.1", text)
        self.assertEqual(lookup.clean_doi("no doi here"), "")

    def test_kc_works_dois_are_recognized(self):
        self.assertTrue(lookup.is_kcworks_doi("https://doi.org/10.17613/abcd-1234"))
        self.assertFalse(lookup.is_kcworks_doi("10.5555/abc"))

    def test_lookup_asks_doi_org_for_csl_json(self):
        get = fake_get({"https://doi.org/10.5555/icecream.2025.001": (200, fixture("crossref_article.json"))})
        card = lookup.from_doi("https://doi.org/10.5555/ICECREAM.2025.001", get)
        self.assertEqual(get.calls[0][1], lookup.CSL)
        self.assertEqual(card["doi"], "10.5555/icecream.2025.001")

    def test_member_facing_errors(self):
        with self.assertRaisesRegex(lookup.LookupError_, "No record was found"):
            lookup.from_doi("10.5555/missing", fake_get({}))
        with self.assertRaisesRegex(lookup.LookupError_, "didn't answer"):
            lookup.from_doi("10.5555/x", fake_get({"https://doi.org/": (503, "")}))
        with self.assertRaisesRegex(lookup.LookupError_, "doesn't look like a DOI"):
            lookup.from_doi("hello", fake_get({}))


class Cards(unittest.TestCase):
    def test_journal_article(self):
        c = ARTICLE
        self.assertEqual(c["resource_type"], "textDocument-journalArticle")
        self.assertEqual(c["title"], "Measuring love for ice cream: A concept inventory")
        self.assertEqual(c["date"], "2025-03-10")
        self.assertEqual(c["creators"][0], {"type": "personal", "family": "Ruiz", "given": "Ana", "orcid": "0000-0002-1825-0097"})
        self.assertEqual(c["creators"][2], {"type": "organizational", "name": "Ice Cream Research Group", "orcid": ""})
        self.assertEqual(c["description"], "We measured love for ice cream in 412 undergraduates & found it rose with temperature.")
        self.assertEqual(c["language"], "eng")
        self.assertEqual(c["licence_urls"], ["http://creativecommons.org/licenses/by/4.0/"])  # the text-mining licence is left out
        self.assertEqual(c["journal"], {"title": "Journal of Frozen Desserts Education", "volume": "148", "issue": "3-4",
                                        "pages": "345-361", "issn": "0165-0009"})

    def test_datacite_dataset(self):
        c = lookup.card_from_csl(json.loads(fixture("datacite_dataset.json")))
        self.assertEqual((c["resource_type"], c["date"], c["publisher"]), ("dataset", "2024", "Zenodo"))
        self.assertNotIn("journal", c)
        self.assertEqual(convert.licence_id(c["licence_urls"]), "cc0-1.0")

    def test_chapter_keeps_the_book(self):
        c = lookup.card_from_csl(json.loads(fixture("crossref_chapter.json")))
        self.assertEqual(c["resource_type"], "textDocument-bookSection")
        self.assertEqual(c["book"], {"title": "Frozen Desserts in the Classroom", "pages": "41-60", "isbn": "9780000000002",
                                     "place": "East Lansing"})
        self.assertEqual(c["date"], "2023-06")
        self.assertEqual([p["family"] for p in c["creators"]], ["Dee"])  # authors, not the editor

    def test_editors_stand_in_when_there_are_no_authors(self):
        c = lookup.card_from_csl({"type": "book", "title": "T", "editor": [{"family": "Ng", "given": "Eve"}]})
        self.assertEqual(c["creators"][0]["role"], "editor")

    def test_poster(self):
        c = lookup.card_from_csl({"type": "speech", "genre": "Poster", "title": "T", "event-title": "NARST 2026"})
        self.assertEqual(c["resource_type"], "presentation-conferencePoster")
        self.assertEqual(c["meeting"]["title"], "NARST 2026")


class Citations(unittest.TestCase):
    def test_best_matches_first_and_weak_ones_dropped(self):
        get = fake_get({lookup.CROSSREF_WORKS: (200, fixture("crossref_search.json"))})
        found = lookup.search_citation("Ruiz, A., & Kowalski, B. (2025). Measuring love for ice cream. J Frozen Desserts Ed.", get)
        self.assertEqual([f["doi"] for f in found], ["10.5555/icecream.2025.001", "10.5555/icecream.2019.007"])
        self.assertEqual(found[0]["label"], "Ruiz & Kowalski (2025). Measuring love for ice cream. Journal of Frozen Desserts Education")
        self.assertIn("query.bibliographic=", get.calls[0][0])

    def test_a_doi_in_the_citation_wins(self):
        get = fake_get({})
        found = lookup.search_citation("Ruiz (2025). Title. doi:10.5555/abc", get)
        self.assertEqual(found, [{"doi": "10.5555/abc", "label": "Ruiz (2025). Title. doi:10.5555/abc", "score": None}])
        self.assertEqual(get.calls, [])

    def test_too_short(self):
        with self.assertRaises(lookup.LookupError_):
            lookup.search_citation("Ruiz 2025", fake_get({}))

    def test_rough_card_for_a_citation_with_no_match(self):
        c = lookup.rough_card("Ruiz, A., & Kowalski, B. (2022). Love for ice cream across seasons. Poster, NARST.")
        self.assertEqual((c["date"], c["title"]), ("2022", "Love for ice cream across seasons"))
        self.assertEqual([(p["family"], p["given"]) for p in c["creators"]], [("Ruiz", "A."), ("Kowalski", "B.")])

    def test_rough_card_keeps_anything_else_as_the_title(self):
        c = lookup.rough_card("Ice cream lesson plans for grade 5, shared at our 2021 workshop")
        self.assertEqual((c["date"], c["creators"]), ("2021", []))
        self.assertTrue(c["title"].startswith("Ice cream lesson plans"))


class Import(unittest.TestCase):
    def test_article_becomes_an_import_record(self):
        r = convert.to_import(ARTICLE, OWNER, files=[{"name": "ruiz-2025.pdf", "size": 2048}])
        m = r["metadata"]
        self.assertEqual(m["resource_type"], {"id": "textDocument-journalArticle"})
        self.assertEqual(m["creators"][0], {"person_or_org": {"type": "personal", "name": "Ruiz, Ana", "family_name": "Ruiz",
                                                              "given_name": "Ana", "identifiers": [
                                                                  {"identifier": "0000-0002-1825-0097", "scheme": "orcid"}]},
                                            "role": {"id": "author"}})
        self.assertEqual(m["creators"][2]["person_or_org"], {"type": "organizational", "name": "Ice Cream Research Group"})
        self.assertEqual(m["publication_date"], "2025-03-10")
        self.assertEqual(m["rights"], [{"id": "cc-by-4.0"}])
        self.assertEqual(m["languages"], [{"id": "eng"}])
        self.assertEqual(m["identifiers"][:2], [{"identifier": "10.5555/icecream.2025.001", "scheme": "import-recid"},
                                                {"identifier": "10.5555/icecream.2025.001", "scheme": "doi"}])
        self.assertIn({"identifier": "0165-0009", "scheme": "issn"}, m["identifiers"])
        self.assertEqual(r["pids"], {"doi": {"identifier": "10.5555/icecream.2025.001", "provider": "external"}})
        self.assertEqual(r["custom_fields"]["journal:journal"]["title"], "Journal of Frozen Desserts Education")
        self.assertEqual(r["custom_fields"]["kcr:user_defined_tags"], ["General Education", "Frozen desserts"])
        self.assertEqual(r["parent"], {"access": {"owned_by": [{"full_name": "Ana Ruiz", "email": "ana@example.edu",
                                                                "identifiers": [{"identifier": "aruiz", "scheme": "kc_username"}]}]}})
        self.assertEqual(r["files"], {"enabled": True, "entries": {"ruiz-2025.pdf": {"key": "ruiz-2025.pdf", "size": 2048}}})
        self.assertEqual(check.problems(r), [])

    def test_kc_works_doi_is_not_sent_as_an_external_doi(self):
        r = convert.to_import(dict(ARTICLE, doi="10.17613/abcd-1234"), OWNER, files=[{"name": "a.pdf", "size": 1}])
        self.assertNotIn("pids", r)
        self.assertIn("already a KC Works record", " ".join(check.problems(r)))

    def test_works_without_a_doi_get_a_stable_import_id(self):
        card = lookup.rough_card("Ruiz, A. (2022). Love for ice cream across seasons. Poster.")
        a = convert.import_id(card, OWNER)
        self.assertTrue(a.startswith("stemedplus-"))
        self.assertEqual(a, convert.import_id(dict(card, title="Love for Ice Cream across seasons!"), OWNER))
        self.assertNotEqual(a, convert.import_id(card, dict(OWNER, kc_username="someone")))
        r = convert.to_import(card, OWNER, files=[{"name": "poster.pdf", "size": 9}])
        self.assertNotIn("pids", r)

    def test_stemed_kinds(self):
        card = convert.apply_kind(lookup.rough_card("Ruiz, A. (2022). Love for Ice Cream Inventory. Instrument."),
                                  "Instrument (survey, concept inventory, protocol, rubric)")
        self.assertEqual(card["resource_type"], "textDocument-other")
        self.assertIn("instrument", card["keywords"])
        for rtype, _ in convert.STEMED_KINDS.values():
            self.assertIn(rtype, convert.RESOURCE_TYPES)

    def test_licences_by_url_or_id(self):
        self.assertEqual(convert.licence_id("https://creativecommons.org/licenses/by-nc/4.0/deed.en"), "cc-by-nc-4.0")
        self.assertEqual(convert.licence_id("CC-BY-4.0"), "cc-by-4.0")
        self.assertEqual(convert.licence_id(["https://www.elsevier.com/tdm/userlicense/1.0/"]), "")

    def test_link_only_record(self):
        r = convert.to_import(dict(ARTICLE, files=[]), OWNER)
        self.assertEqual(r["files"], {"enabled": False})


class Checks(unittest.TestCase):
    def test_what_to_fix(self):
        card = {"title": "", "resource_type": "textDocument-journalArticle", "creators": [], "date": "May 2024"}
        msgs = check.problems(convert.to_import(card, {"full_name": "", "email": "nope"}, files=[]))
        for expected in ("Add a title.", "Add at least one author", "Write the date as a year", "Add the journal's name.",
                         "The depositor's name and email"):
            self.assertTrue(any(m.startswith(expected) for m in msgs), (expected, msgs))

    def test_unknown_type_and_licence(self):
        r = convert.to_import(dict(ARTICLE, resource_type="publication-article"), OWNER, files=[{"name": "a", "size": 1}])
        r["metadata"]["rights"] = [{"id": "made-up"}]
        msgs = " ".join(check.problems(r))
        self.assertIn("isn't one of KC Works' kinds of work", msgs)
        self.assertIn("isn't one of KC Works' licences", msgs)

    def test_same_work_or_file_twice(self):
        a = convert.to_import(ARTICLE, OWNER, files=[{"name": "x.pdf", "size": 1}])
        b = convert.to_import(ARTICLE, OWNER, files=[{"name": "x.pdf", "size": 1}])
        msgs = check.batch_problems([a, b])
        self.assertEqual(msgs, ["Works 1 and 2 are the same work.", "Works 1 and 2 both have a file named x.pdf; file names must differ."])

    def test_batches_of_100_and_big_files_alone(self):
        def rec(i, size=10):
            return convert.to_import(dict(ARTICLE, doi=f"10.5555/{i}"), OWNER, files=[{"name": f"{i}.pdf", "size": size}])
        records = [rec(i) for i in range(205)] + [rec("big", check.LARGE_FILE)]
        sizes = [len(b) for b in check.batches(records)]
        self.assertEqual(sizes, [1, 100, 100, 5])


class Preview(unittest.TestCase):
    def test_preview_sends_nothing_to_kc_works(self):
        import io
        from contextlib import redirect_stdout
        from unittest import mock
        get = fake_get({"https://doi.org/10.5555/icecream.2025.001": (200, fixture("crossref_article.json"))})
        out = io.StringIO()
        with mock.patch.object(lookup, "default_get", return_value=get), redirect_stdout(out):
            main(["preview", "10.5555/icecream.2025.001", "--name", "Ana Ruiz", "--email", "ana@example.edu"])
        self.assertTrue(all("hcommons.org" not in url for url, _ in get.calls))
        shown = json.loads(out.getvalue())
        self.assertEqual(shown["import"]["metadata"]["title"], "Measuring love for ice cream: A concept inventory")
        self.assertEqual(shown["to_fix"], [])


if __name__ == "__main__":
    unittest.main()
