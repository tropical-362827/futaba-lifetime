import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd


DATABASE_PATH = Path(__file__).resolve().parents[1] / "data" / "collector.sqlite3"
TIMEZONE = "Asia/Tokyo"


def _connect(database_path: Path) -> sqlite3.Connection:
    if not database_path.exists():
        raise FileNotFoundError(
            f"{database_path} does not exist. Run scripts/fetch.py first."
        )
    return sqlite3.connect(database_path)


def _to_local_datetime(values: pd.Series) -> pd.Series:
    return (
        pd.to_datetime(values, unit="s", utc=True)
        .dt.tz_convert(TIMEZONE)
        .dt.tz_localize(None)
    )


def load_catalog_snapshots(
    database_path: Path = DATABASE_PATH,
) -> pd.DataFrame:
    with closing(_connect(database_path)) as connection:
        frame = pd.read_sql_query(
            """
            SELECT fetched_at, catalog_length
            FROM catalog_snapshots
            ORDER BY fetched_at
            """,
            connection,
        )

    frame["fetched_at"] = _to_local_datetime(frame["fetched_at"])
    return frame


def load_thread_snapshots(
    database_path: Path = DATABASE_PATH,
    *,
    completed_only: bool = True,
) -> pd.DataFrame:
    completed_filter = "WHERE tracked.is_closed = 1" if completed_only else ""
    query = f"""
        SELECT
            snapshots.thread_id AS thread,
            snapshots.fetched_at,
            snapshots.dielong,
            snapshots.is_old
        FROM thread_snapshots AS snapshots
        JOIN tracked_threads AS tracked
            ON tracked.thread_id = snapshots.thread_id
        {completed_filter}
        ORDER BY snapshots.thread_id, snapshots.fetched_at
    """

    with closing(_connect(database_path)) as connection:
        frame = pd.read_sql_query(query, connection)

    frame["fetched_at"] = _to_local_datetime(frame["fetched_at"])
    frame["dielong"] = _to_local_datetime(frame["dielong"])
    return frame
