#!/usr/bin/env python3
"""Diff two OPKC knowledge-base CSVs and write a human-readable report.

The two files are compared as MULTISETS of rows, because an OPKC CSV legitimately holds
repeated rows (no column subset uniquely identifies a measurement). A row counted more
often in one file than the other is reported with its surplus count. This is robust to an
empty starting KB, reordering and duplicate rows.

Direction: --new is the KB produced by a run (e.g. KB/opkc/opkc.csv after the action agent),
--old is the authoritative baseline (e.g. KB/opkc-og/combined_cleaned_data_published.csv).

  added:   rows present in --new but not (or fewer times) in --old   -> what the run contributed
  removed: rows present in --old but not (or fewer times) in --new   -> baseline rows not reproduced

Usage:
  python scripts/kb_diff.py --new KB/opkc/opkc.csv \
      --old KB/opkc-og/combined_cleaned_data_published.csv \
      --output KB/opkc-og/<run_name>.diff
"""
import argparse
import collections
import json
import sys
from pathlib import Path

import pandas as pd

# Columns used only to group the report for readability (never to match rows).
GROUP_KEYS = ["StudyID", "DOI", "Pathogen"]
# Narrow, readable columns for the sample listing.
SAMPLE_COLUMNS = ["StudyID", "DOI", "GlobalIndivID", "InfectionID", "SampleID", "TimeDays",
                  "Biomarker", "BiomarkerQuantity", "Units", "AssayType", "SampleSource"]


def load(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise SystemExit(f"not a file: {path}")
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def row_multiset(df: pd.DataFrame, columns: list[str]) -> collections.Counter:
    """Count each full row (as a tuple over the shared column order)."""
    frame = df.reindex(columns=columns).fillna("")
    return collections.Counter(tuple(r) for r in frame.itertuples(index=False, name=None))


def surplus(a: collections.Counter, b: collections.Counter) -> collections.Counter:
    """How many of each row a has beyond b (a - b, never negative)."""
    out = collections.Counter()
    for row, count in a.items():
        extra = count - b.get(row, 0)
        if extra > 0:
            out[row] = extra
    return out


def group_of(row: dict) -> tuple:
    return tuple(row.get(k, "") for k in GROUP_KEYS)


def summarise_groups(rows: collections.Counter, columns: list[str]) -> list[dict]:
    """Per (StudyID, DOI, Pathogen) totals, most rows first."""
    index = {c: i for i, c in enumerate(columns)}
    totals: collections.Counter = collections.Counter()
    for row, count in rows.items():
        key = tuple(row[index[k]] if k in index else "" for k in GROUP_KEYS)
        totals[key] += count
    return [{**dict(zip(GROUP_KEYS, key)), "rows": n}
            for key, n in totals.most_common()]


def sample_rows(rows: collections.Counter, columns: list[str], limit: int) -> list[dict]:
    index = {c: i for i, c in enumerate(columns)}
    picked = []
    for row, count in list(rows.items())[:limit]:
        record = {c: row[index[c]] for c in SAMPLE_COLUMNS if c in index}
        if count > 1:
            record["_count"] = count
        picked.append(record)
    return picked


def md_table(rows: list[dict], columns: list[str]) -> list[str]:
    def cell(v):
        return " ".join(str(v if v is not None else "").split()).replace("|", "\\|")[:40]
    lines = ["| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]
    lines += ["| " + " | ".join(cell(r.get(c, "")) for c in columns) + " |" for r in rows]
    return lines


def render(run_name, new_path, old_path, new_df, old_df, added, removed, sample_limit):
    shared = list(new_df.columns)
    added_total = sum(added.values())
    removed_total = sum(removed.values())
    schema_changed = list(new_df.columns) != list(old_df.columns)

    lines = [f"# KB diff: {run_name}", "",
             f"- **New (run):** `{new_path}` — {len(new_df)} rows",
             f"- **Old (baseline):** `{old_path}` — {len(old_df)} rows",
             f"- **Added** (in new, not in old): **{added_total}** rows",
             f"- **Removed** (in old, not in new): **{removed_total}** rows",
             f"- **Net row change:** {len(new_df) - len(old_df):+d}"]
    if schema_changed:
        lines.append(f"- **WARNING:** column sets differ; compared on the new file's "
                     f"{len(shared)} columns.")
    lines.append("")

    added_groups = summarise_groups(added, shared)
    if added_groups:
        lines += ["## Added rows by study", ""] + md_table(
            [{**g} for g in added_groups], GROUP_KEYS + ["rows"]) + [""]
        lines += [f"### Sample added rows ({min(sample_limit, added_total)} of {added_total})", ""]
        lines += md_table(sample_rows(added, shared, sample_limit),
                          [c for c in SAMPLE_COLUMNS if c in shared]) + [""]

    removed_cols = list(old_df.columns)
    removed_groups = summarise_groups(removed, removed_cols)
    if removed_groups:
        lines += ["## Removed rows by study", ""] + md_table(
            [{**g} for g in removed_groups[:50]], GROUP_KEYS + ["rows"])
        if len(removed_groups) > 50:
            lines.append(f"\n…and {len(removed_groups) - 50} more studies.")
        lines += ["", f"### Sample removed rows ({min(sample_limit, removed_total)} of {removed_total})", ""]
        lines += md_table(sample_rows(removed, removed_cols, sample_limit),
                          [c for c in SAMPLE_COLUMNS if c in removed_cols]) + [""]

    if not added_groups and not removed_groups:
        lines += ["The two knowledge bases are identical (same rows, as multisets).", ""]
    return "\n".join(lines).rstrip() + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--new", required=True, type=Path, help="KB produced by the run")
    ap.add_argument("--old", required=True, type=Path, help="authoritative baseline KB")
    ap.add_argument("--output", required=True, type=Path, help="diff report path (e.g. KB/opkc-og/<run>.diff)")
    ap.add_argument("--run-name", default=None, help="label for the report (default: output stem)")
    ap.add_argument("--sample", type=int, default=25, help="rows shown per sample table (default: 25)")
    ap.add_argument("--json", action="store_true", help="also write <output>.json with the full row lists")
    args = ap.parse_args()

    new_df, old_df = load(args.new), load(args.old)
    columns = list(new_df.columns)
    new_rows = row_multiset(new_df, columns)
    old_rows = row_multiset(old_df, columns)
    added = surplus(new_rows, old_rows)
    # Compare removals on the baseline's own columns so no baseline data is dropped from the view.
    old_full = row_multiset(old_df, list(old_df.columns))
    new_on_old = row_multiset(new_df.reindex(columns=list(old_df.columns)).fillna(""), list(old_df.columns))
    removed = surplus(old_full, new_on_old)

    report = render(args.run_name or args.output.stem, args.new, args.old,
                    new_df, old_df, added, removed, args.sample)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8")
    print(f"Wrote diff report: {args.output}")
    print(f"  added {sum(added.values())} rows, removed {sum(removed.values())} rows "
          f"(new {len(new_df)} vs old {len(old_df)})")

    if args.json:
        payload = {
            "run_name": args.run_name or args.output.stem,
            "new_file": str(args.new), "old_file": str(args.old),
            "new_rows": len(new_df), "old_rows": len(old_df),
            "added_rows": sum(added.values()), "removed_rows": sum(removed.values()),
            "added": [dict(zip(columns, row)) for row, n in added.items() for _ in range(n)],
            "removed": [dict(zip(list(old_df.columns), row)) for row, n in removed.items() for _ in range(n)],
        }
        json_path = args.output.with_suffix(args.output.suffix + ".json")
        json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"  full row lists: {json_path}")


if __name__ == "__main__":
    main()
