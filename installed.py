"""Replay the reviewed requests using the Wormation test worker's loopback transport."""

import argparse
import json
import re
import secrets
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from cases import UUID, fixture

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("bundle", type=Path)
parser.add_argument("--host", type=Path, default=Path("../../wormation"))
parser.add_argument("--ui", action="store_true")
parser.add_argument("--dist", type=Path)
parser.add_argument("--all", action="store_true")
args = parser.parse_args()
root = args.host.resolve()
sys.path.insert(0, str(root / "crates/plugin-host/fixtures"))
import integration as api

keys = {surface: secrets.token_hex(24) for surface in ("application", "client")}
calls = []
expected = None


def mcp_lookup(call, token, kind, account, flow, revoked=False):
    args = {
        "kind": kind,
        "field": "backupUuid",
        "credential_id": account,
        "flow_id": flow,
        "parents": {"serverUuid": UUID},
    }
    request = urllib.request.Request(
        call.url + "/mcp",
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "lookup_plugin_choices", "arguments": args},
            }
        ).encode(),
        {
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-06-18",
        },
    )
    with urllib.request.urlopen(request, timeout=15) as result:
        text = result.read().decode()
    if not text.startswith("{"):
        text = next(
            line[5:]
            for line in text.splitlines()
            if line.startswith("data:") and ("result" in line or "error" in line)
        )
    result = json.loads(text)
    if revoked:
        assert "approval" in text and (
            "error" in result or result["result"].get("isError")
        )
    else:
        assert result["result"]["structuredContent"]["choices"][0]["value"] == UUID


def respond(method, path, headers, raw):
    if path == "/source":
        assert not headers.get("Authorization")
        return 200, b"fixture archive"
    assert headers["x-fixture-origin"] == "https://one.example.org"
    base = "/test/api/"
    assert path.startswith(base)
    surface = urlsplit(path).path[len(base) :].split("/")[0]
    assert headers["Authorization"] == "Bearer " + keys[surface]
    calls.append((method, path))
    if expected:
        assert (
            method == expected["method"] and path == base + surface + expected["url"]
        ), (method, path)
        if expected["key"] == "plugin.importFile":
            assert headers["Content-Type"].startswith("multipart/form-data; boundary=")
            assert (
                b'name="plugin"; filename="example.zip"' in raw
                and b"fixture archive" in raw
            )
            return 201, b""
        if expected["body"] is not None:
            assert headers["Content-Type"] == expected["mime"]
            got = (
                json.loads(raw)
                if expected["mime"] == "application/json"
                else raw.decode()
            )
            assert got == expected["body"], (path, got)
        else:
            assert not raw
        if method != "GET":
            return 204, b""
        if expected["key"] in ("file.readText", "egg.export"):
            return 200, b"text"
        record = {"object": expected["key"].split(".")[0], "attributes": {"id": 7}}
        return 200, {"object": "list", "data": [record]} if expected["list"] else record
    assert method == "GET"
    url = urlsplit(path)
    if url.path == "/test/api/application/users":
        return 200, {
            "data": [
                {
                    "attributes": {
                        "username": "player",
                        "external_id": "panel-7",
                        "id": 7,
                    }
                },
                {"attributes": {"username": "local", "external_id": None, "id": 8}},
                {"attributes": {"username": "empty", "external_id": "", "id": 9}},
            ]
        }
    if url.path == "/test/api/client/account/api-keys":
        return 200, {
            "data": [
                {"attributes": {"identifier": "key-one", "description": "First key"}},
                {"attributes": {"identifier": "key-two", "description": None}},
                {"attributes": {"identifier": "key-three", "description": " "}},
            ]
        }
    if url.path.endswith("/files/list"):
        return 200, {"data": [{"attributes": {"name": "game 1.zip", "size": 42}}]}
    row = {
        "attributes": {
            "id": 7,
            "name": "Game",
            "username": "player",
            "uuid": UUID,
            "ip": "192.0.2.1",
            "port": 25565,
            "database": "sample",
            "identifier": "example",
            "description": "Test",
            "fingerprint": "SHA256:abc",
            "action": "backup",
            "size": 8,
        },
        "id": "regular",
        "label": "Test",
        "event": "server:created",
    }
    return 200, {
        "data": [row],
        "attributes": {"relationships": {"tasks": {"data": [row]}}},
    }


def upload(call, kind, config):
    flow = call("FlowService/CreateFlow", name="Archive")["flow"]
    (start,) = flow["nodes"]
    flow.update(
        nodes=[
            start,
            {
                "id": "file",
                "type": "core.http",
                "configJson": json.dumps(
                    {"url": "https://example.com/source", "responseFormat": "binary"}
                ),
            },
            {"id": "upload", "type": kind, "configJson": json.dumps(config)},
        ],
        edges=[{"from": start["id"], "to": "file"}, {"from": "file", "to": "upload"}],
    )
    run = call("RunService/StartRun", flowId=flow["id"], draft=flow, inputJson="[{}]")[
        "runId"
    ]
    call("RunService/WatchRun", runId=run)
    return call(
        "RunService/GetNodeData", runId=run, nodeId="upload", side="DATA_SIDE_OUTPUT"
    )


def exercise(call):
    global expected
    plugin = api.install(call, args.bundle)
    activation = {
        "package": "pelican",
        "version": plugin["version"],
        "installation": plugin["installation"],
        "approvedTypes": [r["id"] for r in plugin["credentialRequests"]],
        "enabled": True,
        "acknowledgeUnsigned": True,
    }
    grants = [dict(o, approved=True) for o in plugin["operations"]]
    call("PluginService/SetPluginActivation", **activation, operations=grants)
    icon = plugin["customIcon"]
    assert icon["viewBox"] == "0 0 64 64" and icon["children"]
    nodes = {n["type"]: n for n in call("FlowService/ListNodeTypes")["types"]}
    for kind in plugin["kinds"]:
        assert nodes[kind]["customIcon"] == icon, kind
    print("Package and both node icons match")
    flow = call("FlowService/CreateFlow", name="Pelican")["flow"]
    token = call(
        "AuthService/IssueApiToken",
        name="Pelican choices",
        scopes=["flows:write", "credentials:read"],
    )["token"]
    other = None
    user_flow = None
    for surface, key in keys.items():
        kind = next(k for k in plugin["kinds"] if f".pelican.{surface}@" in k)
        recipe = next(
            r for r in plugin["credentialRequests"] if surface in r["label"].lower()
        )
        account = call(
            "CredentialService/CreateCredential",
            name="Fixture " + surface,
            type=recipe["id"],
            fields={"origin": "https://one.example.org/test", "api_key": key},
        )["credential"]["id"]
        schema = json.loads(Path("src/" + surface + ".json").read_text())
        before = len(calls)
        for invalid in ["", other] if other else [""]:
            try:
                call(
                    "PluginService/LookupPluginChoices",
                    kind=kind,
                    flowId=flow["id"],
                    field=next(iter(schema["lookups"])),
                    credentialId=invalid,
                )
            except RuntimeError as err:
                assert "LookupPluginChoices" in str(err)
            else:
                raise AssertionError("Invalid credential accepted")
        assert before == len(calls)
        other = account
        for field, d in schema["lookups"].items():
            parents = {
                k: UUID if k == "serverUuid" else "7"
                for k in re.findall(r"{(\w+)}", d["path"])
            }
            if field == "event":
                parents["scope"] = "server"
            directories = {
                "filenamePick": "directory",
                "location": "copyDirectory",
                "file": "root",
            }
            if field in directories:
                parents[directories[field]] = "/logs"
            lookup = {
                "kind": kind,
                "flowId": flow["id"],
                "credentialId": account,
                "field": field,
                "parents": parents,
            }
            reply = call("PluginService/LookupPluginChoices", **lookup)
            assert reply["choices"][0]["value"] and key not in json.dumps(reply), field
            assert urlsplit(calls[-1][1]).path == "/test" + d["path"].format(**parents)
            if field == "event":
                assert calls[-1][1].endswith("?scope=server")
            if field in directories:
                assert calls[-1][1].endswith("?directory=%2Flogs")
                assert reply["choices"][0]["value"] == "game 1.zip"
                without_directory = call(
                    "PluginService/LookupPluginChoices",
                    **dict(lookup, parents={"serverUuid": UUID}),
                )
                assert calls[-1][1].endswith("/files/list")
                assert without_directory["choices"] == reply["choices"]
            if field == "userExternalId":
                assert calls[-1][1].endswith("/users?page=1&per_page=25")
                assert [(c["label"], c["value"]) for c in reply["choices"]] == [
                    ("player", "panel-7")
                ]
            if field == "identifier":
                assert [(c["label"], c["value"]) for c in reply["choices"]] == [
                    ("First key", "key-one"),
                    ("key-two", "key-two"),
                    ("key-three", "key-three"),
                ]
        print(surface, len(schema["lookups"]), "lookup projections passed")
        if surface == "client":
            mcp_lookup(call, token, kind, account, flow["id"])
        before = len(calls)
        call("PluginService/SetPluginActivation", **activation, operations=[])
        try:
            call("PluginService/LookupPluginChoices", **lookup)
        except RuntimeError as err:
            assert "approval" in str(err)
        else:
            raise AssertionError("Revoked lookup succeeded")
        if surface == "client":
            mcp_lookup(call, token, kind, account, flow["id"], revoked=True)
        assert len(calls) == before
        call("PluginService/SetPluginActivation", **activation, operations=grants)
        if surface == "application" and args.ui:
            draft = call("FlowService/CreateFlow", name="External IDs")["flow"]
            start = draft["nodes"][0]
            config = {
                "resource": "user",
                "operation": "user.getByExternalId",
                "credential": account,
            }
            draft.update(
                nodes=[
                    start,
                    {
                        "id": "step",
                        "type": kind,
                        "x": 300,
                        "configJson": json.dumps(config),
                    },
                ],
                edges=[{"from": start["id"], "to": "step"}],
            )
            user_flow = call(
                "FlowService/SaveFlow",
                flow=draft,
                expectedDraftVersion=draft["draftVersion"],
            )["flow"]["id"]
            assert len(calls) == before
        if surface == "client":
            config = {
                "resource": "server",
                "operation": "server.getResources",
                "serverUuid": "{{ $json.uuid }}",
                "credential": account,
            }
            start = flow["nodes"][0]
            flow.update(
                nodes=[
                    start,
                    {
                        "id": "step",
                        "type": kind,
                        "x": 300,
                        "configJson": json.dumps(config),
                    },
                ],
                edges=[{"from": start["id"], "to": "step"}],
            )
            saved = call(
                "FlowService/SaveFlow",
                flow=flow,
                expectedDraftVersion=flow["draftVersion"],
            )["flow"]
            assert (
                call("FlowService/GetFlow", id=flow["id"])["flow"]["nodes"]
                == saved["nodes"]
            )
            assert len(calls) == before
            if args.ui:
                from inspectors import check

                check(
                    call.url,
                    flow["id"],
                    user_flow,
                    args.dist or root / "admin-ui/dist",
                    calls,
                )
        count = 0
        for row in map(json.loads, Path("wire.jsonl").read_text().splitlines()):
            if row["api"] != surface or (
                not args.all
                and row["key"]
                not in (
                    "node.list",
                    "plugin.importFile",
                    "server.power",
                    "file.writeText",
                    "role.create",
                    "account.get",
                )
            ):
                continue
            expected = row
            config = fixture(surface, row["key"], row["config"])["config"]
            config["credential"] = account
            before = len(calls)
            if row["key"] == "plugin.importFile":
                result = upload(call, kind, config)
            else:
                result = api.run(call, kind, config, [{}])
            assert len(calls) == before + 1 and result["status"] == "succeeded", (
                row["key"],
                result.get("error"),
            )
            assert key not in json.dumps(result)
            if row["method"] == "GET" and row["key"] not in (
                "file.readText",
                "egg.export",
            ):
                assert json.loads(result["itemsJson"]) == [{"id": 7}], row["key"]
            count += 1
            expected = None
        print(surface, count, "installed request checks passed")


with tempfile.TemporaryDirectory() as folder:
    cert, keyfile = Path(folder) / "cert.pem", Path(folder) / "key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-nodes",
            "-newkey",
            "rsa:2048",
            "-days",
            "1",
            "-subj",
            "/CN=fixture",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-addext",
            "basicConstraints=CA:FALSE",
            "-out",
            cert,
            "-keyout",
            keyfile,
        ],
        check=True,
        capture_output=True,
    )
    with api.tenant(respond, tls=(cert, keyfile)) as client:
        exercise(client)
