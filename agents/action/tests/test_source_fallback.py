"""run_maintenance._is_source_level_failure: which failures should try another verified table.

A wrong measurement column or a conflicting identity is a source problem (try an alternative table).
A pure time/date-conversion drop is NOT -- every table of the paper shares the time column, so the
fix is a date-alignment origin on the selected source, not a different table.
"""
import run_maintenance as rm


def _failed(*messages):
    return {"status": "failed", "failure": list(messages)}


def test_wrong_measurement_column_is_a_source_level_failure():
    result = _failed("Extraction produced no complete observations from 144 source rows. "
                     "99 had a missing/blank value in the selected measurement column 'ct_pcr'. "
                     "the selected measurement column is likely wrong or the table reports the measurement elsewhere")
    assert rm._is_source_level_failure(result) is True


def test_conflicting_identity_is_a_source_level_failure():
    assert rm._is_source_level_failure(_failed(
        "Duplicate or conflicting measurement identity; 36 conflicting keys")) is True


def test_time_only_drop_is_not_a_source_level_failure():
    result = _failed("Extraction produced no complete observations from 144 source rows. "
                     "144 had a time/date label the selected time column 'sample_date' could not be "
                     "read as a day number (e.g. time label 'Pre-challenge'). "
                     "Every row was dropped because the selected time column could not be converted to a "
                     "day number -- the measurement column 'ct_pcr' is fine.")
    assert rm._is_source_level_failure(result) is False


def test_a_verification_rejection_is_not_a_source_level_failure():
    assert rm._is_source_level_failure(_failed("Verifier rejected the specimen binding")) is False
