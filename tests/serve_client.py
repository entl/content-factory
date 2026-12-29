"""Talks to a served API from a process of its own: tests may not connect.

`request <port> <method> <path> [<json body> <secret>]` prints the status and the
body. `listen <port> <file>` writes the event stream to the file until it ends.
"""

import http.client
import json
import sys
from pathlib import Path


def request(
    port: str, method: str, path: str, body: str = "", secret: str = ""
) -> None:
    connection = http.client.HTTPConnection("127.0.0.1", int(port), timeout=30)
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["Authorization"] = f"Bearer {secret}"
    connection.request(method, path, body or None, headers)
    response = connection.getresponse()
    print(json.dumps({"status": response.status, "body": json.load(response)}))


def listen(port: str, file: str) -> None:
    connection = http.client.HTTPConnection("127.0.0.1", int(port), timeout=60)
    connection.request("GET", "/api/events")
    response = connection.getresponse()
    with Path(file).open("wb", buffering=0) as output:
        while line := response.readline():
            output.write(line)


if __name__ == "__main__":
    action, *arguments = sys.argv[1:]
    if action == "listen":
        listen(*arguments)
    else:
        request(*arguments)
