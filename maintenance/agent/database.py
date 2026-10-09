from pathlib import Path

import pandas as pd


KB_PATH = Path(
    "data/kb/opkc.csv"
)


def load_kb() -> pd.DataFrame:

    if not KB_PATH.exists():

        raise FileNotFoundError(
            f"KB not found: {KB_PATH}"
        )

    return pd.read_csv(
        KB_PATH,
        dtype=str,
        keep_default_na=False,
    )


def save_kb(
    df: pd.DataFrame
):

    df.to_csv(
        KB_PATH,
        index=False,
    )


def search_kb(
    query: str,
) -> list[dict]:

    df = load_kb()

    query = query.lower()

    mask = df.apply(
        lambda row:
            row.astype(str)
            .str.lower()
            .str.contains(
                query,
                regex=False,
            )
            .any(),
        axis=1,
    )

    return (
        df[mask]
        .head(20)
        .to_dict(orient="records")
    )


def get_record(
    patient_id: str | None = None,
    doi: str | None = None,
    study_id: str | None = None,
    time: str | None = None,
) -> list[dict]:

    df = load_kb()

    mask = pd.Series(
        True,
        index=df.index,
    )

    if patient_id is not None:

        mask &= (
            df["Patient Identifier"]
            == str(patient_id)
        )

    if doi is not None:

        mask &= (
            df["DOI"]
            == str(doi)
        )

    if study_id is not None:

        mask &= (
            df["StudyID"]
            == str(study_id)
        )

    if time is not None:

        mask &= (
            df["Time"]
            == str(time)
        )

    return (
        df[mask]
        .to_dict(orient="records")
    )


def rows_matching(
    match: dict[str, str],
) -> list[dict]:
    """Rows whose columns equal every key/value in `match` (any column)."""

    if not match:

        raise ValueError(
            "Empty row match would select every row."
        )

    df = load_kb()

    mask = pd.Series(
        True,
        index=df.index,
    )

    for field, value in match.items():

        if field not in df.columns:

            raise ValueError(
                f"Unknown column: {field}"
            )

        mask &= (
            df[field].astype(str)
            == str(value)
        )

    return (
        df[mask]
        .to_dict(orient="records")
    )


def find_duplicates(
    doi: str | None = None,
    study_id: str | None = None,
    patient_id: str | None = None,
) -> list[dict]:

    df = load_kb()

    mask = pd.Series(
        False,
        index=df.index,
    )

    if doi is not None:

        mask |= (
            df["DOI"]
            == str(doi)
        )

    if study_id is not None:

        mask |= (
            df["StudyID"]
            == str(study_id)
        )

    if patient_id is not None:

        mask |= (
            df["Patient Identifier"]
            == str(patient_id)
        )

    return (
        df[mask]
        .to_dict(orient="records")
    )


def apply_proposal(
    proposal,
):

    df = load_kb()

    # --------------------------------------------------
    # NO ACTION
    # --------------------------------------------------

    if proposal.action == "no_action":

        return

    # --------------------------------------------------
    # SCHEMA GAP
    # --------------------------------------------------

    if proposal.action == "schema_gap":

        raise ValueError(
            "SCHEMA_GAP proposals cannot be "
            "automatically applied."
        )

    # --------------------------------------------------
    # RETIRE
    # --------------------------------------------------

    if proposal.action == "retire":

        raise ValueError(
            "RETIRE requires a dedicated "
            "retirement policy before applying."
        )

    # --------------------------------------------------
    # RECRUIT
    # --------------------------------------------------

    if proposal.action == "recruit":

        raise ValueError(
            "Automatic RECRUIT is disabled in "
            "this first implementation. "
            "Review the proposed records manually."
        )

    # --------------------------------------------------
    # REVISE
    # --------------------------------------------------

    if proposal.action == "revise":

        if not proposal.target_rows:

            raise ValueError(
                "REVISE requires target rows."
            )

        if not proposal.changes:

            raise ValueError(
                "REVISE requires changes."
            )

        for target in proposal.target_rows:

            if not target.match:

                raise ValueError(
                    "Target row match is empty."
                )

            mask = pd.Series(
                True,
                index=df.index,
            )

            for field, value in (
                target.match.items()
            ):

                if field not in df.columns:

                    raise ValueError(
                        f"Unknown target field: {field}"
                    )

                mask &= (
                    df[field].astype(str)
                    == str(value)
                )

            indices = df[mask].index

            if len(indices) == 0:

                raise ValueError(
                    "Target row no longer exists."
                )

            for change in proposal.changes:

                if change.field not in df.columns:

                    raise ValueError(
                        f"Unknown field: "
                        f"{change.field}"
                    )

                for index in indices:

                    current_value = str(
                        df.loc[
                            index,
                            change.field,
                        ]
                    )

                    expected_value = (
                        ""
                        if change.old_value is None
                        else str(
                            change.old_value
                        )
                    )

                    # Prevent overwriting a concurrent
                    # modification.
                    if (
                        current_value
                        != expected_value
                    ):

                        raise ValueError(
                            "Concurrent change detected "
                            f"for field "
                            f"{change.field}. "
                            f"Expected "
                            f"{expected_value!r}, "
                            f"found "
                            f"{current_value!r}."
                        )

                    df.loc[
                        index,
                        change.field,
                    ] = str(
                        change.new_value
                    )

    save_kb(df)
