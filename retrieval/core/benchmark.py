"""Evaluator-only OPKC splits and matching; never expose held-out answers to agent tools."""
import csv
import hashlib
import zipfile
import io
from collections import Counter
from pathlib import Path


def split_corpus(rows, cutoff):
    kb, targets, missing = [], [], []
    for row in rows:
        if not row.get("date"):
            missing.append(row)
        elif row["date"] < cutoff:
            kb.append({"study_id": row.get("name", ""), "doi": row["doi"], "title": row.get("title", ""),
                       "cohort": "", "status": "KNOWN", "date": row["date"],
                       "pathogen": row.get("pathogen", ""), "tags": ""})
        else:
            targets.append(row)
    return kb, targets, missing


def discovery_metrics(targets, seen, read, attempted, delivered):
    groups = {"all": targets,
              "confirmed": [r for r in targets if r["label"] in ("DE", "DIGESTED")],
              "access_limited": [r for r in targets if r["label"] == "DE-NEA"],
              "uncertain": [r for r in targets if r["label"] == "DME"]}
    out = {}
    for name, rows in groups.items():
        dois = {r["doi"] for r in rows}
        out[name] = {"targets": len(dois)}
        for stage, found in (("seen", seen), ("read", read), ("attempted", attempted), ("delivered", delivered)):
            out[name][stage] = len(dois & found)
            out[name][stage + "_recall"] = len(dois & found) / len(dois) if dois else None
    out["unjudged_delivered"] = sorted(delivered - {r["doi"] for r in targets})
    return out


def compare_artifact(actual, expected, reference_root=None):
    actual = Path(actual)
    body = actual.read_bytes()
    if "archive_member_suffix" in expected and actual.suffix == ".zip":
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            suffix = expected["archive_member_suffix"]
            members = [i for i in archive.infolist() if i.filename == suffix or i.filename.endswith("/" + suffix)]
            if len(members) != 1:
                return {"matched": False, "reason": "archive_member_missing_or_ambiguous"}
            if members[0].file_size > 25_000_000:
                return {"matched": None, "reason": "archive_member_exceeds_budget"}
            body = archive.read(members[0])
    if expected["match"] == "sha256":
        matched = hashlib.sha256(body).hexdigest() == expected["sha256"]
        return {"matched": matched, "reason": "hash_match" if matched else "hash_mismatch"}
    if expected["match"] != "table_rows":
        raise ValueError("unknown artifact comparison mode")
    if reference_root is None:
        return {"matched": None, "reason": "reference_root_required"}
    root = Path(reference_root).resolve()
    reference = (root / expected["reference_file"]).resolve()
    if not reference.is_relative_to(root):
        raise ValueError("reference file must be inside the OPKC reference root")
    if not reference.exists():
        return {"matched": None, "reason": "reference_file_missing"}
    def rows(data, filename):
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")),
                                delimiter="\t" if filename.endswith(".tsv") else ",")
        columns = expected.get("columns") or reader.fieldnames
        if not columns or not set(columns) <= set(reader.fieldnames or []):
            return None
        return Counter(tuple((key, row[key]) for key in sorted(columns)) for row in reader)
    try:
        left = rows(body, expected.get("archive_member_suffix", actual.name))
        right = rows(reference.read_bytes(), reference.name)
    except (UnicodeError, csv.Error):
        return {"matched": False, "reason": "invalid_table"}
    matched = left is not None and right is not None and left == right
    return {"matched": matched, "reason": "table_match" if matched else "table_mismatch"}


def acquisition_metrics(cases):
    eligible=[r for r in cases if r['eligibility']=='confirmed_public']
    expected=[a for r in eligible for a in r['artifacts']]
    successful=sum(bool(r['artifacts']) and all(a.get('matched') is True for a in r['artifacts']) for r in eligible)
    return {'eligible_papers':len(eligible),'expected_artifacts':len(expected),
            'matched_artifacts':sum(a.get('matched') is True for a in expected),
            'artifact_recall':sum(a.get('matched') is True for a in expected)/len(expected) if expected else None,
            'paper_success_rate':successful/len(eligible) if eligible else None,
            'unresolved_papers':sum(r['eligibility']=='unresolved' for r in cases),
            'all_public_data_acquired':bool(eligible) and successful==len(eligible)
                and not any(r['eligibility']=='unresolved' for r in cases)}
