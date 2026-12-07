"""Informed-retry feedback filter: only concrete deterministic blockers are shown to the model.

The 12-05 run regressed (H5N1 and jcm, previously passing, failed) because feeding verifier
interpretation opinions and policy-acceptable notes back into the retry prompt destabilised sound
proposals -- the model over-corrected, rewrote correct bindings, or flipped to no_action with
invented quotes. _actionable_prior_failures keeps only the deterministic, fixable blockers.
"""
from maintain_graph import _actionable_prior_failures


def test_keeps_deterministic_blockers():
    reasons = [
        "Duplicate or conflicting measurement identity; 36 conflicting keys",
        "Column 'csu_id' has a distinct value for every conflicting row; map it as SampleID",
        "fields.SampleSource.column: column 'Site' holds identifier-like codes, not SampleSource terms",
        "Bundle source does not match a verified screening source (columns screened=... vs selected=...)",
        "Extraction produced no complete observations from 144 source rows",
    ]
    kept = _actionable_prior_failures(reasons)
    assert len(kept) == len(reasons)   # every concrete blocker is kept


def test_drops_verifier_opinions_and_policy_notes():
    reasons = [
        "SampleSource: the quote does not explicitly state the value; interpretation note",
        "Time anchor: the reference event is unstated; this is a permissible LENIENT-REVIEW warning",
        "BelowLOD handling: Not Detected must be recorded with BelowLOD=true -- concrete scientific error",
        "Units: minor semantic-interpretation note that can be recorded as a warning",
    ]
    assert _actionable_prior_failures(reasons) == []   # none are deterministic blockers


def test_a_mixed_column_contradiction_is_kept_but_its_opinion_gloss_is_not():
    reasons = [
        "SampleSource constant 'milk' contradicts column 'Sample', which varies by row; bind the column",
        "This is a minor semantic-interpretation note and does not explicitly state the value",
    ]
    kept = _actionable_prior_failures(reasons)
    assert any('varies by row' in r for r in kept)
    assert all('interpretation note' not in r for r in kept)


def test_empty_and_none_are_safe():
    assert _actionable_prior_failures([]) == []
    assert _actionable_prior_failures(None) == []
