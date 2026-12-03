"""Exercise the real Nginx and API listeners using disposable owner headers only."""

import http.client
import json
import socket
import sys

ORIGIN = "https://mil-stage.example.ts.net"
OWNER = {"Tailscale-User-Login": "fixture@example.invalid"}
MUTATION = {**OWNER, "Origin": ORIGIN}
SOCKET = "/run/mil-edge/web.sock"


class UnixHTTPConnection(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(SOCKET)


def request(path, headers=None, method="GET", payload=None):
    connection = UnixHTTPConnection("mil-stage.example.ts.net", timeout=5)
    try:
        request_headers = {"Content-Type": "application/json", **(headers or {})}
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


def main():
    for path in ("/", "/research/candidates", "/api/v1/auth/me", "/health/deployment"):
        expect(path, 401)
        expect(path, 401, {"Tailscale-User-Login": "someone-else@example.invalid"})
        expect(path, 401, {**OWNER, "Tailscale-Funnel-Request": "?1"})
    expect("/", 401, {"Tailscale-User-Login": "fixture@example.invalid, fixture@example.invalid"})
    expect("/research/candidates", 200, OWNER)
    expect("/api/v1/research/candidates", 200, OWNER)
    metadata = json.loads(expect("/health/deployment", 200, OWNER))
    assert metadata["git_sha"] == sys.argv[1]
    identity = json.loads(expect("/api/v1/auth/me", 200, OWNER))
    assert identity["provider"] == "tailscale"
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
    print(
        "Unix-socket ingress, retained data and reversible admin mode passed."
    )


if __name__ == "__main__":
    main()
