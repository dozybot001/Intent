"""Idempotency-Key: a write sent again with the same key returns its first result instead of running twice."""

import hashlib
import json
import logging
import re
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from apps.inthub_api.common import APIError, now_utc
from apps.inthub_api.db import connect

LOGGER = logging.getLogger("inthub.api")
KEY = re.compile(r"[\x21-\x7e]{1,255}")
KEEP = timedelta(hours=24)
KEYS_PER_OWNER = 1000
RESULT_MAX_BYTES = 16 * 1024
_running = {}
_guard = threading.Lock()


def read_key(headers):
    """The key a request carries, or None. The header may be a quoted string, as the IETF draft writes it."""
    value = headers.get("Idempotency-Key")
    if value is None:
        return None
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1]
    if not KEY.fullmatch(value):
        raise APIError("INVALID_INPUT", "Idempotency-Key must be 1 to 255 visible ASCII characters.")
    return value


def fingerprint(path, body):
    return hashlib.sha256(path.encode("utf-8") + b"\0" + body).hexdigest()


@contextmanager
def _one_at_a_time(owner, key):
    """A repeat that arrives while the first request is still running waits for it."""
    with _guard:
        entry = _running.setdefault((owner, key), [threading.Lock(), 0])
        entry[1] += 1
    try:
        with entry[0]:
            yield
    finally:
        with _guard:
            entry[1] -= 1
            if not entry[1]:
                del _running[(owner, key)]


def once(db_target, account_id, key, request_sha256, run):
    """Run a write once per key and owner. Returns its result and whether it was a stored one.

    Only a write that succeeded is remembered: a refused one changed nothing, so it may run again.
    """
    owner = account_id or ""
    with _one_at_a_time(owner, key):
        with connect(db_target) as conn:
            row = conn.execute("""SELECT request_sha256, response_json FROM idempotency_keys
                WHERE owner = ? AND idempotency_key = ? AND expires_at > ?""", (owner, key, now_utc())).fetchone()
        if row is not None:
            if row["request_sha256"] != request_sha256:
                raise APIError("IDEMPOTENCY_KEY_REUSED", "This Idempotency-Key was already used for a different request.", 422)
            return json.loads(row["response_json"]), True
        result = run()
        try:
            _remember(db_target, owner, account_id, key, request_sha256, result)
        except Exception:
            # The write is done; failing here would report a success as an error.
            LOGGER.exception("Could not store an idempotent result")
        return result, False


def _remember(db_target, owner, account_id, key, request_sha256, result):
    stored = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    if len(stored.encode("utf-8")) > RESULT_MAX_BYTES:
        return
    expires_at = (datetime.now(timezone.utc) + KEEP).isoformat()
    with connect(db_target) as conn:
        conn.execute("DELETE FROM idempotency_keys WHERE expires_at <= ?", (now_utc(),))
        kept = conn.execute("SELECT COUNT(*) AS total FROM idempotency_keys WHERE owner = ?", (owner,)).fetchone()["total"]
        if kept >= KEYS_PER_OWNER:
            # The newest keys are the ones a client may still repeat.
            conn.execute("""DELETE FROM idempotency_keys WHERE owner = ? AND idempotency_key NOT IN (
                SELECT idempotency_key FROM idempotency_keys WHERE owner = ? ORDER BY expires_at DESC LIMIT ?)""",
                (owner, owner, KEYS_PER_OWNER - 1))
        conn.execute("""INSERT INTO idempotency_keys (owner, idempotency_key, request_sha256, response_json, expires_at, account_id)
            VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""", (owner, key, request_sha256, stored, expires_at, account_id))
