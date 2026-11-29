"""Errors as RFC 9457 problem details, each tied to its request by an ID."""

import secrets

PROBLEM_MEDIA_TYPE = "application/problem+json; charset=utf-8"
# The short name of the status. The sentence about this one failure goes in "detail".
TITLES = {
    400: "Bad request",
    401: "Sign-in required",
    403: "Forbidden",
    404: "Not found",
    405: "Method not allowed",
    409: "Conflict",
    410: "Gone",
    413: "Request too large",
    415: "Unsupported media type",
    429: "Too many requests",
    500: "Internal error",
    502: "Bad gateway",
    503: "Unavailable",
}


def new_request_id():
    return "req_" + secrets.token_hex(8)


def problem_type(code):
    # A tag URI (RFC 4151): a stable name for the kind of problem, not a page to fetch.
    return "tag:tenonai.cn,2026:inthub/problem/" + code.lower().replace("_", "-")


def problem(status, code, message, request_id, details=None):
    """One error body. Clients older than problem details read "ok" and "error"."""
    return {
        "type": problem_type(code),
        "title": TITLES.get(status, "Error"),
        "status": status,
        "detail": message,
        "requestId": request_id,
        "ok": False,
        "error": {"code": code, "message": message, "details": details or {}},
    }
