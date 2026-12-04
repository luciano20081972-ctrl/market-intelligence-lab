"""API container readiness over its private Unix socket."""

import http.client
import socket

from packages.auth.tailnet import API_SOCKET


def main() -> None:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(3)
        client.connect(API_SOCKET)
        client.sendall(
            b"GET /health/ready HTTP/1.1\r\nHost: mil-internal\r\nConnection: close\r\n\r\n"
        )
        response = http.client.HTTPResponse(client)
        response.begin()
        if response.status != 200:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
