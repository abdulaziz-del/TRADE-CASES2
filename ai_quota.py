"""Atomic shared request limits for a single deployment with a persistent disk."""
import sqlite3
from contextlib import closing
from time import time


def reserve_request(database, per_minute, per_day):
    """Return seconds until retry, or zero after reserving one provider call."""
    now = int(time())
    minute_start, day_start = now // 60 * 60, now // 86400 * 86400
    with closing(sqlite3.connect(database, timeout=3)) as connection, connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS quota (period TEXT, start INTEGER, count INTEGER,"
            " PRIMARY KEY (period, start))"
        )
        connection.execute("BEGIN IMMEDIATE")
        for period, start, length, maximum in (
            ("day", day_start, 86400, per_day),
            ("minute", minute_start, 60, per_minute),
        ):
            row = connection.execute(
                "SELECT count FROM quota WHERE period = ? AND start = ?", (period, start)
            ).fetchone()
            if row and row[0] >= maximum:
                return start + length - now
        connection.execute("DELETE FROM quota WHERE period = 'minute' AND start < ?", (minute_start,))
        connection.execute("DELETE FROM quota WHERE period = 'day' AND start < ?", (day_start,))
        connection.executemany(
            "INSERT INTO quota VALUES (?, ?, 1)"
            " ON CONFLICT(period, start) DO UPDATE SET count = count + 1",
            [("minute", minute_start), ("day", day_start)],
        )
        return 0
