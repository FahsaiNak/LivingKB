"""Turn OPKC's hand-curated literature list into retrieval fixtures.

  python scripts/import_opkc.py            # downloads main_lit_list.md from GitHub
  python scripts/import_opkc.py --md path/to/main_lit_list.md

Writes fixtures/opkc/:
  opkc_papers.csv   every DOI in the list with its label (DE, DE-NEA, DME, NA, MO, DAI,
                    DIGESTED, IDed), pathogen and tags: the labeled dataset for evaluate.py
  kb_index.csv      the same DOIs in the screener's KB index format (study_id, doi, title,
                    cohort, status) plus date, pathogen and tags, so the agent skips papers
                    OPKC curators have already scanned and can see what the KB covers
Titles and dates come from Europe PMC / OpenAlex (cached under .cache/http).
"""
import argparse
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.http import Http  # noqa: E402
from core.sources import doi_version, epmc_by_doi, normalize_doi, openalex_work  # noqa: E402

KB_COLUMNS = ["study_id", "doi", "title", "cohort", "status", "date", "pathogen", "tags"]


def kb_row(r):
    return [r["name"], r["doi"], r.get("title", ""), "", r["label"], r.get("date", ""),
            r.get("pathogen", ""), r.get("tags", "")]


URL = "https://raw.githubusercontent.com/OpenPKCommons/OPKC/main/literature/main_lit_list.md"


def parse(md):
    rows, seen = [], set()
    for line in md.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or not cells[0].startswith("10."):
            continue
        doi = normalize_doi(cells[0])
        label = cells[2].replace("`", "").replace(" ", "").upper().replace("SEPARATINGOUT", "MA")
        if doi in seen:   # the list itself has duplicate rows (e.g. Liu 2020, Kissler 2021)
            continue
        seen.add(doi)
        rows.append({
            "doi": doi,
            "doi_version": doi_version(cells[0]) or "",
            "name": cells[1],
            "label": label,
            "pathogen": " ".join(re.findall(r"`([^`]+)`", cells[3])) if len(cells) > 3 else "",
            "tags": " ".join(re.findall(r"`([^`]+)`", cells[4])) if len(cells) > 4 else "",
            "note": cells[-1] if len(cells) > 6 else "",
        })
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", help="local copy of main_lit_list.md")
    args = ap.parse_args()
    http = Http(ROOT / ".cache/http")
    md = Path(args.md).read_text() if args.md else http.get(URL)[2].decode()
    rows = parse(md)
    for r in rows:  # titles and dates, so the agent can read what the KB covers
        rec = epmc_by_doi(http, r["doi"]) or {}
        if not rec.get("title") or not rec.get("date"):
            oa, _ = openalex_work(http, r["doi"])
            rec = {"title": rec.get("title") or (oa or {}).get("title"),
                   "date": rec.get("date") or (oa or {}).get("date")}
        r["title"], r["date"] = rec.get("title") or "", rec.get("date") or ""
    out = ROOT / "fixtures/opkc"
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "opkc_papers.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with open(out / "kb_index.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(KB_COLUMNS)
        for r in rows:
            w.writerow(kb_row(r))
    labels = {}
    for r in rows:
        labels[r["label"]] = labels.get(r["label"], 0) + 1
    print(f"{len(rows)} unique DOIs -> {out}  {labels}")


if __name__ == "__main__":
    main()
