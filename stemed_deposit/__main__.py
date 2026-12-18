"""Preview what would be deposited, without sending anything:

    python -m stemed_deposit preview 10.1234/abc "Smith, J. (2020). A title. Journal." \
        --name "Ana Ruiz" --email ana@example.edu --kc-username ana

For each DOI or citation it prints the card, the import record, and what still needs fixing.
"""

import argparse
import json
import sys

from . import check, convert, lookup


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m stemed_deposit")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("preview", help="look up works and show the import records (sends nothing)")
    p.add_argument("items", nargs="+", help="DOIs or citations (quote each citation)")
    p.add_argument("--name", required=True, help="depositor's full name")
    p.add_argument("--email", required=True, help="depositor's email address")
    p.add_argument("--kc-username", default="", help="depositor's Knowledge Commons username")
    p.add_argument("--contact", default="", help="email address sent to Crossref with lookups, as it asks")
    args = ap.parse_args(argv)
    get = lookup.default_get(args.contact)
    owner = {"full_name": args.name, "email": args.email, "kc_username": args.kc_username}
    records = []
    for item in args.items:
        try:
            if lookup.clean_doi(item):
                card = lookup.from_doi(item, get)
            else:
                matches = lookup.search_citation(item, get)
                card = lookup.from_doi(matches[0]["doi"], get) if matches else lookup.rough_card(item)
                if matches:
                    print(f"# Best match for the citation: {matches[0]['label']}", file=sys.stderr)
        except lookup.LookupError_ as e:
            print(f"# {item}: {e}", file=sys.stderr)
            continue
        record = convert.to_import(card, owner, files=[])
        records.append(record)
        print(json.dumps({"card": card, "import": record, "to_fix": check.problems(record)}, indent=2, ensure_ascii=False))
    for msg in check.batch_problems(records):
        print(f"# {msg}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
