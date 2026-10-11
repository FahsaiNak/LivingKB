"""Turn OPKC's hand-curated literature list into retrieval fixtures.

  python scripts/import_opkc.py            # downloads main_lit_list.md from GitHub
  python scripts/import_opkc.py --md path/to/main_lit_list.md

Writes fixtures/opkc/:
  opkc_papers.csv   every DOI in the list with its label (DE, DE-NEA, DME, NA, MO, DAI,
                    DIGESTED, IDed), pathogen and tags: the labeled dataset for evaluate.py
  kb_index.csv      the same DOIs in the screener's KB index format, so the agent
                    skips papers OPKC curators have already scanned
"""
import argparse
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.http import Http  # noqa: E402
from core.sources import doi_version, normalize_doi  # noqa: E402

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
    md = Path(args.md).read_text() if args.md else Http(ROOT / ".cache/http").get(URL)[2].decode()
    rows = parse(md)
    out = ROOT / "fixtures/opkc"
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "opkc_papers.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with open(out / "kb_index.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["study_id", "doi", "title", "cohort", "status"])
        for r in rows:
            w.writerow([r["name"], r["doi"], "", "", r["label"]])
    labels = {}
    for r in rows:
        labels[r["label"]] = labels.get(r["label"], 0) + 1
    print(f"{len(rows)} unique DOIs -> {out}  {labels}")


if __name__ == "__main__":
    main()
