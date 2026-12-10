import logging
import sqlite3
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests


DATABASE_PATH = Path("data/collector.sqlite3")
CATALOG_URL = "https://may.2chan.net/b/futaba.php?mode=json"
THREAD_URL = "https://may.2chan.net/b/futaba.php?mode=json&res={}"
REQUEST_TIMEOUT_SECONDS = 30
REQUEST_MAX_ATTEMPTS = 5
REQUEST_RETRY_BACKOFF_SECONDS = 1
RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}
NEW_THREAD_COUNT = 5

logger = logging.getLogger("futaba-crawler")


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )


def connect_database(path: Path = DATABASE_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS catalog_snapshots (
            fetched_at INTEGER PRIMARY KEY,
            catalog_length INTEGER NOT NULL CHECK (catalog_length >= 0)
        );

        CREATE TABLE IF NOT EXISTS tracked_threads (
            thread_id INTEGER PRIMARY KEY,
            first_seen_at INTEGER NOT NULL,
            last_fetched_at INTEGER,
            is_closed INTEGER NOT NULL DEFAULT 0 CHECK (is_closed IN (0, 1))
        );

        CREATE TABLE IF NOT EXISTS thread_snapshots (
            thread_id INTEGER NOT NULL,
            fetched_at INTEGER NOT NULL,
            dielong INTEGER NOT NULL,
            is_old INTEGER NOT NULL CHECK (is_old IN (0, 1)),
            PRIMARY KEY (thread_id, fetched_at),
            FOREIGN KEY (thread_id) REFERENCES tracked_threads(thread_id)
        );

        CREATE INDEX IF NOT EXISTS thread_snapshots_fetched_at_idx
        ON thread_snapshots(fetched_at);
        """
    )
    return connection


def to_unix_timestamp(value: str) -> int:
    parsed = parsedate_to_datetime(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return int(parsed.timestamp())


def fetch_json(session: requests.Session, url: str) -> dict:
    for attempt in range(1, REQUEST_MAX_ATTEMPTS + 1):
        try:
            response = session.get(url, timeout=REQUEST_TIMEOUT_SECONDS)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as error:
            status_code = (
                error.response.status_code
                if isinstance(error, requests.HTTPError)
                and error.response is not None
                else None
            )
            is_retryable = (
                not isinstance(error, requests.HTTPError)
                or status_code in RETRYABLE_STATUS_CODES
            )
            if not is_retryable or attempt == REQUEST_MAX_ATTEMPTS:
                raise

            retry_delay = REQUEST_RETRY_BACKOFF_SECONDS * 2 ** (attempt - 1)
            logger.warning(
                "Request failed (%d/%d): %s; retrying in %d second(s)",
                attempt,
                REQUEST_MAX_ATTEMPTS,
                error,
                retry_delay,
            )
            time.sleep(retry_delay)

    raise RuntimeError("Request retry loop exited unexpectedly")


def save_catalog(
    connection: sqlite3.Connection, catalog: dict, fetched_at: int
) -> list[int]:
    catalog_threads = sorted(int(thread_id) for thread_id in catalog["res"])
    new_threads = catalog_threads[-NEW_THREAD_COUNT:]

    with connection:
        connection.execute(
            """
            INSERT INTO catalog_snapshots (fetched_at, catalog_length)
            VALUES (?, ?)
            ON CONFLICT (fetched_at) DO UPDATE SET
                catalog_length = excluded.catalog_length
            """,
            (fetched_at, len(catalog_threads)),
        )
        connection.executemany(
            """
            INSERT INTO tracked_threads (thread_id, first_seen_at)
            VALUES (?, ?)
            ON CONFLICT (thread_id) DO NOTHING
            """,
            ((thread_id, fetched_at) for thread_id in new_threads),
        )

    return new_threads


def active_thread_ids(connection: sqlite3.Connection) -> list[int]:
    rows = connection.execute(
        """
        SELECT thread_id
        FROM tracked_threads
        WHERE is_closed = 0
        ORDER BY thread_id
        """
    )
    return [row[0] for row in rows]


def save_thread(
    connection: sqlite3.Connection,
    thread_id: int,
    thread: dict,
    fetched_at: int,
) -> int:
    is_old = int(thread["old"])
    if is_old not in (0, 1):
        raise ValueError(f"Unexpected old flag: {is_old}")
    dielong = to_unix_timestamp(thread["dielong"])

    with connection:
        connection.execute(
            """
            INSERT INTO thread_snapshots
                (thread_id, fetched_at, dielong, is_old)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (thread_id, fetched_at) DO UPDATE SET
                dielong = excluded.dielong,
                is_old = excluded.is_old
            """,
            (thread_id, fetched_at, dielong, is_old),
        )
        connection.execute(
            """
            UPDATE tracked_threads
            SET last_fetched_at = ?, is_closed = ?
            WHERE thread_id = ?
            """,
            (fetched_at, is_old, thread_id),
        )

    return is_old


def main() -> None:
    configure_logging()
    logger.info("Started")
    fetched_at = int(datetime.now(UTC).timestamp())

    connection = connect_database()
    try:
        with requests.Session() as session:
            catalog = fetch_json(session, CATALOG_URL)
            new_threads = save_catalog(connection, catalog, fetched_at)
            thread_ids = active_thread_ids(connection)

            logger.info("Catalog threads: %d", len(catalog["res"]))
            logger.info("Newest threads: %s", new_threads)
            logger.info("Tracking %d threads", len(thread_ids))

            thread_count = len(thread_ids)
            for position, thread_id in enumerate(thread_ids, start=1):
                logger.info(
                    "Fetching thread [%d/%d]: %d",
                    position,
                    thread_count,
                    thread_id,
                )
                thread = fetch_json(session, THREAD_URL.format(thread_id))
                is_old = save_thread(connection, thread_id, thread, fetched_at)

                if is_old:
                    logger.info("Thread closed: %d", thread_id)

                time.sleep(1)
    finally:
        connection.close()

    logger.info("Finished")


if __name__ == "__main__":
    main()
