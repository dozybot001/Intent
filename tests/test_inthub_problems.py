import http.client
import json
import logging
import re
import threading
from contextlib import contextmanager
from http.server import ThreadingHTTPServer

from apps.inthub_api import http_common
from apps.inthub_api.problems import problem_type
from apps.inthub_api.server import make_handler
from tests.test_inthub_api_server import FakeTenonOIDCClient

REQUEST_ID = re.compile(r"req_[0-9a-f]{16}")


@contextmanager
def _hub(tmp_path, **options):
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(str(tmp_path / "inthub.db"), **options))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port)
    try:
        yield connection
    finally:
        connection.close()
        server.shutdown()
        thread.join()
        server.server_close()


def _ask(connection, method, path, **options):
    connection.request(method, path, **options)
    response = connection.getresponse()
    return response.status, response.headers, response.read().decode("utf-8")


def test_an_error_is_a_problem_document_that_older_clients_still_read(tmp_path):
    with _hub(tmp_path) as connection:
        status, headers, raw = _ask(connection, "GET", "/api/v1/projects/proj_missing/overview")
    body = json.loads(raw)
    assert status == 404 and headers["Content-Type"] == "application/problem+json; charset=utf-8"
    assert body["type"] == "tag:tenonai.cn,2026:inthub/problem/object-not-found"
    assert (body["title"], body["status"]) == ("Not found", 404)
    assert body["detail"] == body["error"]["message"]
    assert REQUEST_ID.fullmatch(body["requestId"]) and headers["X-Request-Id"] == body["requestId"]
    # What clients read before problem details existed.
    assert body["ok"] is False and body["error"]["code"] == "OBJECT_NOT_FOUND" and body["error"]["details"] == {}


def test_every_answer_names_its_request_and_a_kept_connection_gets_a_new_id_each_time(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="inthub.api")
    with _hub(tmp_path) as connection:
        first = _ask(connection, "GET", "/api/v1/projects")
        second = _ask(connection, "GET", "/api/v1/projects")
        refused = _ask(connection, "PUT", "/api/v1/projects")
    ids = [headers["X-Request-Id"] for _, headers, _ in (first, second, refused)]
    assert first[0] == second[0] == 200 and first[1]["Content-Type"].startswith("application/json")
    assert all(REQUEST_ID.fullmatch(request_id) for request_id in ids) and len(set(ids)) == 3
    assert "requestId" not in json.loads(first[2])
    # The request log carries the same ID, so a reported failure can be found.
    logged = [record.getMessage() for record in caplog.records if record.name == "inthub.api"]
    assert any(line.startswith("GET /api/v1/projects 200 ") and line.endswith(ids[0]) for line in logged)
    assert any(line.startswith("PUT /api/v1/projects 405 ") and line.endswith(ids[2]) for line in logged)


def test_refusals_keep_their_headers(tmp_path):
    signed_in_only = {"tenon_client_id": "test", "tenon_client_secret": "test", "oauth_client": FakeTenonOIDCClient(),
                      "public_api_base_url": "https://inthub.example"}
    with _hub(tmp_path, **signed_in_only) as connection:
        status, headers, raw = _ask(connection, "POST", "/api/v2/link", body="{}", headers={"Content-Type": "application/json"})
        assert status == 401 and headers["WWW-Authenticate"] == "Bearer"
        assert json.loads(raw)["title"] == "Sign-in required"
        status, headers, raw = _ask(connection, "DELETE", "/api/v1/projects")
        assert status == 405 and headers["Allow"] == "GET, HEAD, POST, OPTIONS"
        assert json.loads(raw)["type"] == problem_type("METHOD_NOT_ALLOWED")


def test_a_rate_limit_says_how_long_to_wait(tmp_path):
    signed_in_only = {"tenon_client_id": "test", "tenon_client_secret": "test", "oauth_client": FakeTenonOIDCClient(),
                      "public_api_base_url": "https://inthub.example"}
    start = {"body": "{}", "headers": {"Content-Type": "application/json"}}
    with _hub(tmp_path, **signed_in_only) as connection:
        assert [_ask(connection, "POST", "/api/v1/auth/device/start", **start)[0] for _ in range(10)] == [200] * 10
        status, headers, raw = _ask(connection, "POST", "/api/v1/auth/device/start", **start)
    body = json.loads(raw)
    assert status == 429 and body["title"] == "Too many requests" and body["error"]["code"] == "RATE_LIMITED"
    assert 1 <= int(headers["Retry-After"]) <= 60
    assert body["error"]["details"] == {"retry_after": int(headers["Retry-After"])}


def test_the_wait_runs_to_the_oldest_request_leaving_the_window(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(http_common.time, "monotonic", lambda: clock[0])
    limiter = http_common._RateLimiter(limit=2, window_seconds=60)
    assert limiter.wait("a") == 0
    clock[0] = 130.0
    assert limiter.wait("a") == 0 and limiter.wait("b") == 0
    assert limiter.wait("a") == 30 and not limiter.allow("a")
    clock[0] = 159.5
    assert limiter.wait("a") == 1
    clock[0] = 160.5
    assert limiter.wait("a") == 0 and limiter.wait("a") == 30
