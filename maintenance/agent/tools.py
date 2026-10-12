import json

from langchain.tools import tool

from agent.columns import annotate_schema, load_schema
from agent.database import duplicate_summary, get_record, load_kb, search_kb


@tool
def search_opkc(query: str) -> str:
    """Search every column of the OPKC database for a text (a DOI, StudyID,
    pathogen, species, cohort name...). Returns the number of matching rows,
    a per-study breakdown, and a few sample rows. It never returns all rows."""
    return json.dumps(search_kb(query), indent=1)


@tool
def get_opkc_record(
    patient_id: str | None = None,
    doi: str | None = None,
    study_id: str | None = None,
    time: str | None = None,
) -> str:
    """Retrieve specific OPKC rows (at most 20, with the total count).
    patient_id is a GlobalIndivID such as 'Study2024_12' (a study-local IndivID
    also works); time is in days (TimeDays). Give at least one argument."""
    return json.dumps(get_record(patient_id=patient_id, doi=doi, study_id=study_id, time=time), indent=1)


@tool
def find_opkc_duplicates(
    doi: str | None = None,
    study_id: str | None = None,
    patient_id: str | None = None,
) -> str:
    """Count and summarise OPKC rows that share a DOI, StudyID or individual
    with a paper. Use it before proposing to add (recruit) a study."""
    return json.dumps(duplicate_summary(doi=doi, study_id=study_id, patient_id=patient_id), indent=1)


@tool
def get_opkc_schema() -> str:
    """Return the OPKC data standard. Each field lists the real CSV column(s)
    behind it ('csv_columns') and the values already in use ('observed_values').
    Propose changes with the csv_columns names and match existing values exactly."""
    return json.dumps(annotate_schema(load_schema(), load_kb()))


TOOLS = [
    search_opkc,
    get_opkc_record,
    find_opkc_duplicates,
    get_opkc_schema,
]
