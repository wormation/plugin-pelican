"""Extract factual contracts from two Panel Scramble exports, never examples or hosts."""

import hashlib
import json
import re
import sys
from pathlib import Path


def compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def extract(api, doc):
    def schema(obj):
        if "$ref" in obj:
            target = doc
            for part in obj["$ref"].removeprefix("#/").split("/"):
                target = target[part]
            return target
        return obj

    def shape(obj, stack=()):
        if isinstance(obj, list):
            return [shape(i, stack) for i in obj]
        if not isinstance(obj, dict):
            return obj
        if "$ref" in obj:
            ref = obj["$ref"]
            return ref if ref in stack else shape(schema(obj), (*stack, ref))
        return {
            k: shape(v, stack)
            for k, v in obj.items()
            if k
            not in ("example", "examples", "description", "summary", "tags", "servers")
        }

    assert doc["openapi"].startswith("3.1")
    assert doc["components"]["securitySchemes"]["http"]["scheme"] == "bearer"
    for path, group in sorted(doc["paths"].items()):
        for verb, op in sorted(group.items()):
            if verb in ("parameters", "description", "summary", "servers"):
                continue
            assert verb in ("get", "post", "put", "patch", "delete")
            params = [
                schema(p)
                for p in group.get("parameters", []) + op.get("parameters", [])
            ]
            body = schema(op.get("requestBody", {})).get("content", {})
            model = schema(body.get("application/json", {}).get("schema", {}))
            fields = {}
            for name, spec in model.get("properties", {}).items():
                spec = schema(spec)
                kind = spec.get("type", "string")
                if isinstance(kind, list):
                    kind = kind[0] + "?"
                if name in model.get("required", []):
                    kind += "!"
                fields[name] = (
                    spec["enum"] if 0 < len(spec.get("enum", [])) < 20 else kind
                )
            contract = [
                shape(op),
                shape(params),
                op.get("security", doc.get("security")),
            ]
            digest = hashlib.sha256(
                json.dumps(contract, sort_keys=True).encode()
            ).hexdigest()
            yield {
                "api": api,
                "method": verb.upper(),
                "path": path,
                "id": op["operationId"],
                "parameters": [p["name"] for p in params if p["in"] == "query"],
                "required": model.get("required", []),
                "fields": fields,
                "success": [s for s in op["responses"] if re.fullmatch("2..", s)],
                "digest": digest,
            }


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("python3 extract.py application.json client.json > candidate.jsonl")
    for api, file in zip(("application", "client"), sys.argv[1:]):
        for entry in extract(api, json.loads(Path(file).read_text())):
            print(compact(entry))
