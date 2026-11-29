import os
import copy
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from apps.inthub_api.auth import (
    account_for_access_token,
    account_for_session,
    create_account_access_token,
    create_web_session,
    upsert_github_account,
)
from apps.inthub_api.access import VISITOR
from apps.inthub_api.common import APIError
from apps.inthub_api.db import connect
from apps.inthub_api.history import link_history, push_history, read_history
from intent_cli import repo
from intent_cli.hub.versions import revision_id
from apps.inthub_api.projects import delete_project, export_project, rename_project, set_visibility, transfer_project
from apps.inthub_api.repository import fetch_blobs, read_refs, update_ref, upload_blobs
from apps.inthub_api.revisions import project_revisions, revision_detail
from apps.inthub_api.queries import list_projects, project_home, project_overview
from apps.inthub_api.teams import accept_invite, create_invite, create_team, delete_team, set_member_role, team_detail
from apps.inthub_api.tenon import (
    account_for_identity, account_for_session as tenon_account_for_session,
    bind_existing_account, consume_attempt, create_attempt, create_session,
)
import json
import time
from uuid import uuid4
from apps.inthub_api.product_deletion import delete_product_account
from apps.inthub_api.tenon import ISSUERS


POSTGRES_URL = os.getenv("INTHUB_TEST_POSTGRES_URL")


@pytest.mark.skipif(not POSTGRES_URL, reason="INTHUB_TEST_POSTGRES_URL is not configured")
def test_postgresql_product_deletion_receipt_and_subject_lock():
    subject = "deletion-" + os.urandom(6).hex()
    info = {"sub": subject, "name": "Integration", "platform_role": "user", "expires_at": time.time() + 60}
    account = account_for_identity(POSTGRES_URL, info)
    session = create_session(POSTGRES_URL, account["id"], info)
    pat = create_account_access_token(POSTGRES_URL, account["id"])
    project = link_history(POSTGRES_URL, subject, account["id"])
    proof = {"issuer": ISSUERS[0], "sub": subject, "productId": "inthub", "operationId": str(uuid4())}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: delete_product_account(POSTGRES_URL, proof), range(2)))
    assert results[0] == results[1] == {"operationId": proof["operationId"], "status": "completed", "deleted": True}
    assert tenon_account_for_session(POSTGRES_URL, session["token"]) is None
    assert account_for_access_token(POSTGRES_URL, pat["token"]) is None
    with connect(POSTGRES_URL) as conn:
        assert conn.execute("SELECT id FROM projects WHERE id = ?", (project["project_id"],)).fetchone() is None
        assert conn.execute("SELECT count(*) AS n FROM product_deletion_receipts WHERE operation_id = ?", (proof["operationId"],)).fetchone()["n"] == 1
    attempt = create_attempt(POSTGRES_URL)
    started = consume_attempt(POSTGRES_URL, attempt["state"])["started_at"]
    replacement = account_for_identity(POSTGRES_URL, info, request_started_at=started)
    assert replacement["id"] != account["id"]
    assert delete_product_account(POSTGRES_URL, {**proof, "completed": True}) == results[0]
    assert account_for_identity(POSTGRES_URL, info, request_started_at=started)["id"] == replacement["id"]


@pytest.mark.skipif(not POSTGRES_URL, reason="INTHUB_TEST_POSTGRES_URL is not configured")
def test_postgresql_shared_history_serializes_concurrent_pushes():
    name = "shared-" + os.urandom(6).hex()
    account = upsert_github_account(POSTGRES_URL, {"id": name, "login": name})
    with ThreadPoolExecutor(max_workers=2) as pool:
        links = list(pool.map(lambda _: link_history(POSTGRES_URL, name, account["id"]), range(2)))
    assert links[0] == links[1]
    pid = links[0]["project_id"]
    snapshot = {"intents": [{"id": "intent-001", "object": "intent", "status": "active",
                            "created_at": "2026-10-04T00:00:00+00:00", "origin": "test",
                            "what": "shared", "why": "concurrency", "snap_ids": [], "decision_ids": []}],
                "snaps": [], "decisions": []}
    first = {"project_name": name, "project_id": pid, "parent": None,
             "revision": revision_id(None, snapshot), "snapshot": snapshot}
    assert push_history(POSTGRES_URL, first, account["id"])["changed"]
    assert push_history(POSTGRES_URL, first, account["id"])["changed"] is False
    barrier = threading.Barrier(2)

    def push(label):
        following = copy.deepcopy(snapshot)
        following["snaps"].append({"id": "snap-001", "object": "snap", "what": label,
                                    "created_at": "2026-10-04T00:00:01+00:00", "origin": "test",
                                    "why": "", "intent_id": "intent-001"})
        following["intents"][0]["snap_ids"].append("snap-001")
        payload = {**first, "snapshot": following, "parent": first["revision"],
                   "revision": revision_id(first["revision"], following)}
        barrier.wait()
        try:
            return push_history(POSTGRES_URL, payload, account["id"])
        except APIError as exc:
            return {"error": exc.code}

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(push, ["first", "second"]))
    assert sum(result.get("changed") is True for result in results) == 1
    assert sum(result.get("error") == "NON_FAST_FORWARD" for result in results) == 1
    with connect(POSTGRES_URL) as conn:
        assert conn.execute("SELECT count(*) AS count FROM semantic_versions WHERE project_id = ?", (pid,)).fetchone()["count"] == 2
    overview = project_overview(POSTGRES_URL, pid, account_id=account["id"])
    assert overview["history"]["revision"] == read_history(POSTGRES_URL, name, account["id"])["revision"]
    assert "workspaces" not in overview


@pytest.mark.skipif(not POSTGRES_URL, reason="INTHUB_TEST_POSTGRES_URL is not configured")
def test_postgresql_project_rename_export_and_delete():
    name = "managed-" + os.urandom(6).hex()
    account = upsert_github_account(POSTGRES_URL, {"id": name, "login": name})
    pid = link_history(POSTGRES_URL, name, account["id"])["project_id"]
    taken = link_history(POSTGRES_URL, name + "-taken", account["id"])["project_id"]
    snapshot = {"intents": [], "snaps": [], "decisions": []}
    renamed = name + "-renamed"
    with pytest.raises(APIError) as exc:
        rename_project(POSTGRES_URL, pid, name + "-taken", account["id"])
    assert exc.value.code == "NAME_TAKEN"
    assert rename_project(POSTGRES_URL, pid, renamed, account["id"])["project"]["name"] == renamed
    # A push that names the old project but carries its ID lands on the renamed one.
    pushed = push_history(POSTGRES_URL, {"project_name": name, "project_id": pid, "parent": None,
                                         "revision": revision_id(None, snapshot), "snapshot": snapshot}, account["id"])
    assert pushed["project_name"] == renamed
    assert read_history(POSTGRES_URL, name, account["id"], project_id=pid)["project_name"] == renamed
    assert len(export_project(POSTGRES_URL, pid, account["id"])["revisions"]) == 1
    assert delete_project(POSTGRES_URL, pid, renamed, account["id"]) == {"deleted": True, "id": pid}
    assert [project["id"] for project in list_projects(POSTGRES_URL, account_id=account["id"])["projects"]] == [taken]


@pytest.mark.skipif(not POSTGRES_URL, reason="INTHUB_TEST_POSTGRES_URL is not configured")
def test_postgresql_records_pushers_and_verifies_authors():
    subject = "identity-" + os.urandom(6).hex()
    email = f"{subject}@example.com"
    account = account_for_identity(POSTGRES_URL, {"sub": subject, "name": "Ana", "email": email,
                                                  "platform_role": "user", "expires_at": time.time() + 60})
    pid = link_history(POSTGRES_URL, subject, account["id"])["project_id"]
    intents = [{"id": f"intent-{number:03d}", "object": "intent", "status": "active", "origin": "test",
                "created_at": "2026-10-30T00:00:00+00:00", "what": str(number), "why": "", "snap_ids": [], "decision_ids": [],
                "author": {"name": "Ana", "email": email.upper()}} for number in range(1, 602)]
    intents.append({**intents[0], "id": "intent-602", "author": {"name": "Bo", "email": "bo@example.com"}})
    snapshot = {"intents": intents, "snaps": [], "decisions": []}
    revision = revision_id(None, snapshot)
    push_history(POSTGRES_URL, {"project_name": subject, "project_id": pid, "parent": None, "revision": revision,
                                "snapshot": snapshot, "pusher": {"name": "Ana", "email": email},
                                "repository": "https://github.com/acme/app"}, account["id"])
    overview = project_overview(POSTGRES_URL, pid, account_id=account["id"])
    assert overview["project"]["repository_url"] == "https://github.com/acme/app"
    assert sum(1 for intent in overview["active_intents"] if intent.get("verified")) == 601
    view = project_revisions(POSTGRES_URL, pid, account_id=account["id"])["revisions"][0]
    assert view["pushed_by"]["name"] == "Ana" and view["pusher"]["email"] == email and view["summary"]["intents_added"] == 602
    assert revision_detail(POSTGRES_URL, pid, revision, account["id"])["changes"]["intents"]["truncated"] is True
    delete_project(POSTGRES_URL, pid, subject, account["id"])
    with connect(POSTGRES_URL) as conn:
        assert conn.execute("SELECT count(*) AS n FROM verified_objects WHERE project_id = ?", (pid,)).fetchone()["n"] == 0


@pytest.mark.skipif(not POSTGRES_URL, reason="INTHUB_TEST_POSTGRES_URL is not configured")
def test_postgresql_teams_visibility_and_transfer():
    suffix = os.urandom(6).hex()

    def person(name):
        return account_for_identity(POSTGRES_URL, {"sub": f"{name}-{suffix}", "name": name, "email": f"{name}-{suffix}@example.com",
                                                   "platform_role": "user", "expires_at": time.time() + 60})["id"]

    admin, member, stranger = person("admin"), person("member"), person("stranger")
    slug = f"team-{suffix}"
    team_id = create_team(POSTGRES_URL, "Team", slug, admin)["team"]["id"]
    invite = create_invite(POSTGRES_URL, team_id, "member", admin)
    token = invite["path"].split("token=")[1]
    assert accept_invite(POSTGRES_URL, token, member)["joined"] is True
    with pytest.raises(APIError, match="no longer valid"):
        accept_invite(POSTGRES_URL, token, stranger)

    ref = f"{slug}/app"
    pid = link_history(POSTGRES_URL, ref, member)["project_id"]
    assert link_history(POSTGRES_URL, ref, admin)["project_id"] == pid
    intent = {"id": "intent-001", "object": "intent", "status": "active", "origin": "test", "created_at": "2026-10-30T00:00:00+00:00",
              "what": "Ship", "why": "", "snap_ids": [], "decision_ids": [], "author": {"name": "Ana", "email": "ana@private.example"}}
    snapshot = {"intents": [intent], "snaps": [], "decisions": []}
    pushed = push_history(POSTGRES_URL, {"project_name": ref, "project_id": pid, "parent": None,
                                         "revision": revision_id(None, snapshot), "snapshot": snapshot}, member)
    assert pushed["project_name"] == ref
    listed = {row["id"]: row for row in project_home(POSTGRES_URL, member)["projects"]}
    assert listed[pid]["full_name"] == ref and listed[pid]["permission"] == "write" and listed[pid]["active_intents"] == 1
    assert read_history(POSTGRES_URL, ref, stranger)["project_id"] is None

    set_visibility(POSTGRES_URL, pid, "public", "app", admin)
    for reader in (VISITOR, stranger):
        overview = project_overview(POSTGRES_URL, pid, account_id=reader)
        assert overview["project"]["permission"] == "public"
        assert "email" not in overview["active_intents"][0]["author"]
    assert "email" in project_overview(POSTGRES_URL, pid, account_id=member)["active_intents"][0]["author"]

    assert transfer_project(POSTGRES_URL, pid, None, "app", admin)["project"]["full_name"] == "app"
    assert read_history(POSTGRES_URL, "app", admin, project_id=pid)["project_id"] == pid
    assert transfer_project(POSTGRES_URL, pid, team_id, "app", admin)["project"]["full_name"] == ref

    # Two admins cannot demote each other at the same time: the team row is locked.
    set_member_role(POSTGRES_URL, team_id, member, "admin", admin)
    outcomes = []

    def demote(target, actor):
        try:
            outcomes.append(set_member_role(POSTGRES_URL, team_id, target, "viewer", actor))
        except APIError as exc:
            outcomes.append(exc.code)

    threads = [threading.Thread(target=demote, args=pair) for pair in ((member, admin), (admin, member))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    with connect(POSTGRES_URL) as conn:
        admins = conn.execute("SELECT count(*) AS n FROM team_members WHERE team_id = ? AND role = 'admin'", (team_id,)).fetchone()["n"]
    assert admins >= 1

    survivor = member if team_detail(POSTGRES_URL, team_id, member)["role"] == "admin" else admin
    delete_team(POSTGRES_URL, team_id, slug, survivor)
    with connect(POSTGRES_URL) as conn:
        assert conn.execute("SELECT count(*) AS n FROM projects WHERE id = ?", (pid,)).fetchone()["n"] == 0


@pytest.mark.skipif(not POSTGRES_URL, reason="INTHUB_TEST_POSTGRES_URL is not configured")
def test_postgresql_tenon_mapping_attempt_and_session():
    suffix = os.urandom(6).hex()
    account = upsert_github_account(POSTGRES_URL, {"id": "legacy-" + suffix, "login": suffix})
    subject = "tenon-" + suffix
    bind_existing_account(POSTGRES_URL, account["id"], subject)
    info = {"sub": subject, "name": "Integration", "platform_role": "admin", "expires_at": time.time() + 60}
    assert account_for_identity(POSTGRES_URL, info)["id"] == account["id"]
    attempt = create_attempt(POSTGRES_URL)
    assert consume_attempt(POSTGRES_URL, attempt["state"])["nonce"] == attempt["nonce"]
    session = create_session(POSTGRES_URL, account["id"], info)
    assert tenon_account_for_session(POSTGRES_URL, session["token"])["role"] == "admin"


@pytest.mark.skipif(not POSTGRES_URL, reason="INTHUB_TEST_POSTGRES_URL is not configured")
def test_postgresql_account_and_session_round_trip():
    suffix = os.urandom(6).hex()
    account = upsert_github_account(
        POSTGRES_URL,
        {
            "id": f"integration-{suffix}",
            "login": f"integration-{suffix}",
            "name": "Integration Account",
        },
    )
    session = create_web_session(POSTGRES_URL, account["id"], ttl_seconds=60)

    recovered = account_for_session(POSTGRES_URL, session["token"])
    assert recovered["id"] == account["id"]
    assert recovered["login"] == f"integration-{suffix}"

    access_token = create_account_access_token(
        POSTGRES_URL,
        account["id"],
        ttl_seconds=60,
    )
    recovered_for_cli = account_for_access_token(POSTGRES_URL, access_token["token"])
    assert recovered_for_cli["id"] == account["id"]


@pytest.mark.skipif(not POSTGRES_URL, reason="INTHUB_TEST_POSTGRES_URL is not configured")
def test_postgresql_keeps_the_revision_graph_beside_protocol_2():
    subject = "graph-" + os.urandom(6).hex()
    account = account_for_identity(POSTGRES_URL, {"sub": subject, "name": "Ana", "email": f"{subject}@example.com",
                                                  "platform_role": "user", "expires_at": time.time() + 60})
    pid = link_history(POSTGRES_URL, subject, account["id"])["project_id"]
    empty = {"intents": [], "snaps": [], "decisions": []}
    pushed = push_history(POSTGRES_URL, {"project_name": subject, "project_id": pid, "parent": None,
                                         "revision": revision_id(None, empty), "snapshot": empty}, account["id"])
    main = read_refs(POSTGRES_URL, subject, account["id"])["refs"]["main"]
    assert read_refs(POSTGRES_URL, subject, account["id"])["refs"]["main"] == main

    goal = {"id": "intent-001", "object": "intent", "status": "active", "origin": "test", "what": "Goal", "why": "",
            "created_at": "2026-10-30T00:00:00+00:00", "snap_ids": [], "decision_ids": []}
    body = json.dumps(goal)
    version = repo._digest(body.encode())
    blobs = [{"kind": "object", "digest": version, "body": body}]

    def keep(kind, data):
        text = repo._canonical(data).decode()
        blobs.append({"kind": kind, "digest": repo._digest(text.encode()), "body": text})
        return blobs[-1]["digest"]

    tree = repo.tree_digest({"intent-001": version}, lambda data: keep("tree", data))
    tip = keep("revision", {"parents": [main], "tree": tree, "time": "2026-10-30T00:00:00+00:00", "summary": "One",
                            "changes": [{"id": "intent-001", "action": "added"}]})
    upload_blobs(POSTGRES_URL, {"project_id": pid, "blobs": blobs}, account["id"])
    upload_blobs(POSTGRES_URL, {"project_id": pid, "blobs": blobs}, account["id"])
    payload = {"project_name": subject, "project_id": pid, "ref": "main", "old": main, "new": tip}
    assert update_ref(POSTGRES_URL, payload, account["id"])["changed"] is True
    assert update_ref(POSTGRES_URL, {**payload, "old": tip}, account["id"])["changed"] is False
    assert update_ref(POSTGRES_URL, {**payload, "ref": "side", "old": None}, account["id"])["changed"] is True
    with pytest.raises(APIError) as refused:
        update_ref(POSTGRES_URL, {**payload, "old": None}, account["id"])
    assert refused.value.code == "NON_FAST_FORWARD"

    head = read_history(POSTGRES_URL, subject, account["id"])
    assert head["parent"] == pushed["revision"] and head["tip"] == tip
    assert [intent["what"] for intent in head["snapshot"]["intents"]] == ["Goal"]
    page = project_revisions(POSTGRES_URL, pid, account_id=account["id"])
    assert [row["revision"] for row in page["revisions"]] == [tip, main]
    assert revision_detail(POSTGRES_URL, pid, pushed["revision"], account["id"])["revision"] == main
    fetched = fetch_blobs(POSTGRES_URL, {"project_id": pid, "want": [tip], "have": []}, account["id"])
    assert {blob["digest"] for blob in fetched["blobs"]} >= {tip, version}
    assert delete_project(POSTGRES_URL, pid, subject, account["id"]) == {"deleted": True, "id": pid}


@pytest.mark.skipif(not POSTGRES_URL, reason="INTHUB_TEST_POSTGRES_URL is not configured")
def test_postgresql_remembers_a_keyed_write_and_keeps_only_the_newest(monkeypatch):
    from apps.inthub_api import idempotency

    subject = "keys-" + os.urandom(6).hex()
    owner = account_for_identity(POSTGRES_URL, {"sub": subject, "name": "Ana", "email": f"{subject}@example.com",
                                                "platform_role": "user", "expires_at": time.time() + 60})["id"]
    runs = []

    def write():
        runs.append(1)
        return {"run": len(runs)}

    assert idempotency.once(POSTGRES_URL, owner, "k", "sha", write) == ({"run": 1}, False)
    assert idempotency.once(POSTGRES_URL, owner, "k", "sha", write) == ({"run": 1}, True)
    with pytest.raises(APIError) as refused:
        idempotency.once(POSTGRES_URL, owner, "k", "another request", write)
    assert refused.value.code == "IDEMPOTENCY_KEY_REUSED"
    monkeypatch.setattr(idempotency, "KEYS_PER_OWNER", 2)
    for key in ("k2", "k3"):
        idempotency.once(POSTGRES_URL, owner, key, "sha", write)
    kept = "SELECT idempotency_key FROM idempotency_keys WHERE owner = ? ORDER BY idempotency_key"
    with connect(POSTGRES_URL) as conn:
        assert [row["idempotency_key"] for row in conn.execute(kept, (owner,))] == ["k2", "k3"]
        conn.execute("DELETE FROM accounts WHERE id = ?", (owner,))
        assert conn.execute(kept, (owner,)).fetchall() == []
