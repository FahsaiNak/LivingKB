import json

from langchain.tools import tool

from agent.database import (
    search_kb,
    get_record,
    find_duplicates,
)


SCHEMA_PATH = (
    "schemas/opkc_schema.json"
)


@tool
def search_opkc(
    query: str,
) -> str:
    """
    Search the OPKC database.

    Use this to find potentially matching records
    using a DOI, patient identifier, study ID,
    pathogen, biomarker, or other keyword.
    """

    results = search_kb(query)

    return json.dumps(
        results,
        indent=2,
    )


@tool
def get_opkc_record(
    patient_id: str | None = None,
    doi: str | None = None,
    study_id: str | None = None,
    time: str | None = None,
) -> str:
    """
    Retrieve specific OPKC records.
    """

    results = get_record(
        patient_id=patient_id,
        doi=doi,
        study_id=study_id,
        time=time,
    )

    return json.dumps(
        results,
        indent=2,
    )


@tool
def find_opkc_duplicates(
    doi: str | None = None,
    study_id: str | None = None,
    patient_id: str | None = None,
) -> str:
    """
    Find potentially duplicate or matching OPKC
    records.
    """

    results = find_duplicates(
        doi=doi,
        study_id=study_id,
        patient_id=patient_id,
    )

    return json.dumps(
        results,
        indent=2,
    )


@tool
def get_opkc_schema() -> str:
    """
    Return the OPKC data standard schema.
    """

    with open(
        SCHEMA_PATH,
        "r",
    ) as f:

        return f.read()


TOOLS = [
    search_opkc,
    get_opkc_record,
    find_opkc_duplicates,
    get_opkc_schema,
]
