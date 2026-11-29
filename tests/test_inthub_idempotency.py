import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from apps.inthub_api import db, idempotency
from apps.inthub_api.common import APIError
from apps.inthub_api.db import connect
from apps.inthub_api.repository import read_refs, upload_blobs
from tests.protocol_support import _base, _blobs, _local_commit, hub, pushed  # noqa: F401
from tests.test_inthub_teams import Hub, Person


@pytest.fixture
def hosted(tmp_path):
    instance = Hub(tmp_path)
    yield instance
    instance.server.shutdown()
    instance.thread.join()
    instance.server.server_close()


def post(url, path, payload, key=None, token=None):
    headers = {**(token or {}), "Content-Type": "application/json", **({"Idempotency-Key": key} if key else {})}
    try:
        response = urlopen(Request(url + path, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"))
    except HTTPError as exc:
        response = exc
    with response:
        return response.status, response.headers, json.loads(response.read().decode("utf-8"))


def send(person, path, payload, key=None):
    return post(person.hub.url, path, payload, key, person.token)


def test_a_branch_move_sent_again_with_its_key_returns_the_first_result(pushed):
    folder, goal, db, url, project_id = pushed
    main = read_refs(db, "demo")["refs"]["main"]
    tip = _local_commit(folder, goal, "Second step")
    upload_blobs(db, {"project_id": project_id, "blobs": _blobs(_base(folder), tip, [main])})
    move = {"project_name": "demo", "project_id": project_id, "ref": "main", "old": main, "new": tip}
    status, headers, first = post(url, "/api/v3/refs", move, "move-1")
    assert status == 200 and first["result"]["changed"] is True and headers.get("Idempotent-Replayed") is None
    # The reply was lost and the CLI sends the request again. A quoted key is the same key.
    status, headers, again = post(url, "/api/v3/refs", move, '"move-1"')
    assert status == 200 and headers["Idempotent-Replayed"] == "true" and again == first
    # Without the key the hub refuses: main is no longer where this request saw it.
    status, _, refused = post(url, "/api/v3/refs", move)
    assert status == 409 and refused["error"]["code"] == "NON_FAST_FORWARD"
    assert read_refs(db, "demo")["refs"]["main"] == tip


def test_a_key_belongs_to_one_request_of_one_account(hosted):
    hub = hosted
    ana, ben = Person(hub, "ana"), Person(hub, "ben")
    assert send(ana, "/api/v2/link", {"project_name": "app"}, "k")[0] == 200
    status, _, body = send(ana, "/api/v2/link", {"project_name": "other"}, "k")
    assert status == 422 and body["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert send(ana, "/api/v3/refs", {"project_name": "app"}, "k")[0] == 422
    assert ana.cli_get("/api/v1/projects")[1]["result"]["projects"][0]["name"] == "app"
    # Another account's use of the same key is its own request.
    status, headers, _ = send(ben, "/api/v2/link", {"project_name": "other"}, "k")
    assert status == 200 and headers.get("Idempotent-Replayed") is None
    status, _, body = send(ana, "/api/v2/link", {"project_name": "app"}, "not a key")
    assert status == 400 and "Idempotency-Key" in body["error"]["message"]
    # Deleting the account takes its keys with it.
    with connect(hub.db) as conn:
        conn.execute("DELETE FROM accounts WHERE id = ?", (ana.id,))
        assert [row["owner"] for row in conn.execute("SELECT owner FROM idempotency_keys")] == [ben.id]


@pytest.fixture
def database(tmp_path):
    path = str(tmp_path / "inthub.db")
    db.migrate_target(path, require_backward_compatible=True)
    return path


def test_a_refused_write_runs_again_and_an_expired_key_is_forgotten(database, monkeypatch):
    runs = []

    def write():
        runs.append(1)
        if len(runs) == 1:
            raise APIError("NON_FAST_FORWARD", "Remote history changed.", 409)
        return {"run": len(runs)}

    with pytest.raises(APIError):
        idempotency.once(database, None, "k", "sha", write)
    assert idempotency.once(database, None, "k", "sha", write) == ({"run": 2}, False)
    assert idempotency.once(database, None, "k", "sha", write) == ({"run": 2}, True)
    monkeypatch.setattr(idempotency, "KEEP", -idempotency.KEEP)
    assert idempotency.once(database, None, "old", "sha", write) == ({"run": 3}, False)
    assert idempotency.once(database, None, "old", "sha", write) == ({"run": 4}, False)


def test_only_the_newest_keys_of_an_owner_are_kept_and_large_results_are_not(database, monkeypatch):
    monkeypatch.setattr(idempotency, "KEYS_PER_OWNER", 3)
    for number in range(5):
        idempotency.once(database, None, f"k{number}", "sha", lambda: {"n": number})
    with connect(database) as conn:
        assert conn.execute("SELECT COUNT(*) AS total FROM idempotency_keys").fetchone()["total"] == 3
    assert idempotency.once(database, None, "k4", "sha", lambda: {"n": "again"}) == ({"n": 4}, True)
    assert idempotency.once(database, None, "k0", "sha", lambda: {"n": "again"}) == ({"n": "again"}, False)
    large = {"text": "x" * idempotency.RESULT_MAX_BYTES}
    assert idempotency.once(database, None, "large", "sha", lambda: large) == (large, False)
    assert idempotency.once(database, None, "large", "sha", lambda: {"n": "again"}) == ({"n": "again"}, False)


def test_a_repeat_waits_for_the_request_still_running(database):
    started, release, runs, results = threading.Event(), threading.Event(), [], []

    def write():
        runs.append(1)
        started.set()
        assert release.wait(5)
        return {"moved": True}

    threads = [threading.Thread(target=lambda: results.append(idempotency.once(database, None, "k", "sha", write))) for _ in range(2)]
    threads[0].start()
    assert started.wait(5)
    threads[1].start()
    release.set()
    for thread in threads:
        thread.join(5)
    assert len(runs) == 1 and sorted(results, key=lambda item: item[1]) == [({"moved": True}, False), ({"moved": True}, True)]
    assert idempotency._running == {}
