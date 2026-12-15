"""Run only after a confirmed test end. This targets the active local process."""

import argparse
import json
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from vera.contracts.wire import Health, TeardownResponse


class _LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def cleanup(port: int) -> None:
    if not 1 <= port <= 65535:
        raise ValueError("Invalid port")
    url = f"http://127.0.0.1:{port}/v1"
    client = build_opener(ProxyHandler({}), _LocalOnly())
    with client.open(Request(url + "/teardown", method="POST"), timeout=5) as response:
        TeardownResponse.model_validate(json.load(response))
    with client.open(url + "/healthz", timeout=5) as response:
        counts = Health.model_validate(json.load(response)).contexts_loaded
    if any(counts.model_dump().values()):
        raise RuntimeError("Nonempty store after teardown")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--confirmed-end", action="store_true", required=True)
    cleanup(parser.parse_args().port)
    print("Run cleared. All four context counts are zero.")
