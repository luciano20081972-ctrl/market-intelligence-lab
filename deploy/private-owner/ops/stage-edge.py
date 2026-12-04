"""Exercise the real Nginx and API listeners using disposable owner headers only."""

import http.client
import json
import socket
import sys

AUTHORITY = "mil-stage.example.ts.net:8443"
ORIGIN = f"https://{AUTHORITY}"
OWNER = {"Tailscale-User-Login": "fixture@example.invalid"}
MUTATION = {**OWNER, "Origin": ORIGIN}
SOCKET = "/run/mil-edge/web.sock"


class UnixHTTPConnection(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(SOCKET)


def request(path, headers=None, method="GET", payload=None):
    connection = UnixHTTPConnection("localhost", timeout=5)
    try:
        # Tailscale Serve terminates TLS and uses the Unix target's host on this hop.
        request_headers = {
            "Host": "localhost",
            "X-Forwarded-Host": AUTHORITY,
            "X-Forwarded-Proto": "https",
            "Content-Type": "application/json",
            **(headers or {}),
        }
        body = json.dumps(payload) if payload is not None else None
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def expect(path, status, headers=None, method="GET", payload=None):
    result, body = request(path, headers, method, payload)
    assert result == status, (path, result, status)
    return body


def expect_duplicate_header_rejected(name, value, status):
    connection = UnixHTTPConnection("localhost", timeout=5)
    try:
        connection.putrequest("GET", "/api/v1/auth/me", skip_host=True)
        connection.putheader("Host", "localhost")
        connection.putheader("X-Forwarded-Host", AUTHORITY)
        connection.putheader("X-Forwarded-Proto", "https")
        connection.putheader("Tailscale-User-Login", OWNER["Tailscale-User-Login"])
        connection.putheader(name, value)
        connection.endheaders()
        response = connection.getresponse()
        assert response.status == status, (name, response.status, status)
    finally:
        connection.close()


def main():
    # Put the original failure before the static authorizer's secondary error.
    identity = json.loads(expect("/api/v1/auth/me", 200, OWNER))
    assert identity["provider"] == "tailscale"
    expect("/api/v1/auth/me", 200, {**OWNER, "Host": AUTHORITY})
    expect("/api/v1/auth/me", 400, {**OWNER, "Host": "foreign.example"})
    expect("/api/v1/auth/me", 400, {**OWNER, "Host": "localhost/invalid"})
    expect_duplicate_header_rejected("Host", AUTHORITY, 400)
    expect_duplicate_header_rejected("Tailscale-User-Login", OWNER["Tailscale-User-Login"], 401)

    # Forwarded authority cannot substitute for a trusted Host, owner identity or Origin.
    forwarded = {"X-Forwarded-Host": "foreign.example, invalid host", "X-Forwarded-Proto": "http"}
    expect("/api/v1/auth/me", 200, {**OWNER, **forwarded})
    expect("/api/v1/auth/me", 401, forwarded)
    expect("/api/v1/auth/owner-admin", 403, {**OWNER, **forwarded}, "POST")
    for origin in ("https://mil-stage.example.ts.net", "https://mil-stage.example.ts.net:8444"):
        expect("/api/v1/auth/owner-admin", 403, {**OWNER, "Origin": origin}, "POST")
    expect("/api/v1/auth/owner-admin", 403, {**OWNER, "Origin": "https://localhost"}, "POST")
    for path in ("/", "/research/candidates", "/api/v1/auth/me", "/health", "/health/deployment"):
        expect(path, 401)
        expect(path, 401, {"Tailscale-User-Login": "someone-else@example.invalid"})
        expect(path, 401, {**OWNER, "Tailscale-Funnel-Request": "?1"})
    expect("/", 401, {"Tailscale-User-Login": "fixture@example.invalid, fixture@example.invalid"})
    expect("/research/candidates", 200, OWNER)
    expect("/api/v1/research/candidates", 200, OWNER)
    health = json.loads(expect("/health", 200, OWNER))
    assert health["status"] == health["database"] == "healthy"
    assert expect("/status", 200, OWNER).startswith(b"<!doctype html>")
    metadata = json.loads(expect("/health/deployment", 200, OWNER))
    assert metadata["git_sha"] == sys.argv[1]
    assert metadata["alembic_revision"] == sys.argv[2]
    print("Replacement web container returned healthy JSON and exact deployment metadata.")
    assert any(
        idea["title"] == "Release staging fixture"
        for idea in json.loads(expect("/api/v1/ideas", 200, OWNER))
    )
    assert any(
        watchlist["name"] == "Release staging fixture"
        for watchlist in json.loads(expect("/api/v1/watchlists", 200, OWNER))
    )
    workspaces = json.loads(expect("/api/v1/workspaces", 200, OWNER))
    workspace = "/api/v1/workspaces/" + workspaces[0]["id"]
    assert workspaces[0]["role"] == "member"
    expect(workspace, 403, MUTATION, "PATCH", {"name": "Blocked"})
    expect("/api/v1/auth/owner-admin", 403, OWNER, "POST")
    admin = json.loads(expect("/api/v1/auth/owner-admin", 200, MUTATION, "POST"))
    grant = {**MUTATION, "X-MIL-Admin-Grant": admin["grant"]}
    expect(workspace, 200, grant, "PATCH", {"name": workspaces[0]["name"]})
    expect("/api/v1/auth/owner-admin", 204, grant, "DELETE")
    expect(workspace, 403, grant, "PATCH", {"name": "Blocked"})
    expect("/api/v1/auth/login", 404, MUTATION, "POST", {"login": "fixture", "password": "test"})
    print("Tailscale HTTPS :8443 Unix headers, malformed headers and retained owner access passed.")
    print("Research navigation, retained data and reversible admin mode passed.")


if __name__ == "__main__":
    main()
