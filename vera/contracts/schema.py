"""Print a deterministic OpenAPI document. This command does not create files."""

import json
from dataclasses import dataclass

from pydantic import TypeAdapter

from . import CONTRACT_VERSION
from . import wire as w


@dataclass(frozen=True)
class Endpoint:
    method: str
    path: str
    request: object | None
    response: object
    optional: bool = False


ROUTES = (
    Endpoint("GET", "/v1/healthz", None, w.Health),
    Endpoint("GET", "/v1/metadata", None, w.Metadata),
    Endpoint("POST", "/v1/context", w.ContextPush, w.Accepted),
    Endpoint("POST", "/v1/tick", w.TickRequest, w.TickResponse),
    Endpoint("POST", "/v1/reply", w.ReplyRequest, w.ReplyResponse),
    Endpoint("POST", "/v1/teardown", w.TeardownRequest, w.TeardownResponse, True),
)


def openapi() -> dict:
    schemas = {}
    paths = {}

    def content(model):
        doc = TypeAdapter(model).json_schema(ref_template="#/components/schemas/{model}")
        for name, definition in doc.pop("$defs", {}).items():
            if name in schemas and schemas[name] != definition:
                raise ValueError(f"Schema name conflict for {name}")
            schemas[name] = definition
        return {"application/json": {"schema": doc}}

    for route in ROUTES:
        responses = {"200": {"description": "Success", "content": content(route.response)}}
        operation = {"responses": responses, "operationId": route.path.split("/")[-1]}
        if route.request is not None:
            operation["requestBody"] = {
                "required": not route.optional,
                "content": content(route.request),
            }
            responses["400"] = {
                "description": "Malformed request",
                "content": content(w.BadRequest),
            }
        if route.path == "/v1/context":
            responses["409"] = {
                "description": "Equal or older version",
                "content": content(w.Conflict),
            }
        if route.optional:
            operation["x-optional"] = True
        paths[route.path] = {route.method.lower(): operation}
    return {
        "openapi": "3.1.0",
        "info": {"title": "Vera challenge HTTP contract", "version": CONTRACT_VERSION},
        "paths": paths,
        "components": {"schemas": schemas},
    }


if __name__ == "__main__":
    print(json.dumps(openapi(), sort_keys=True, ensure_ascii=False, indent=2))
