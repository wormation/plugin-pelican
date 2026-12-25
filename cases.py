"""Transport expectations for the built component. Never contacts a panel."""

import json
from pathlib import Path
from urllib.parse import quote

from responses import RESPONSES, collection, record

ORIGIN = "https://panel.example.org"
PANEL = ORIGIN + "/proxy"
BASE = PANEL + "/api"
UUID = "10d7ae03-8fe1-4bdb-93a4-f822c9639c3d"
CASES = []


def fixture(api, op, config, **kwargs):
    settings = {"resource": op.split(".")[0], "operation": op, **config}
    if "confirm" in settings:
        settings["confirm_" + settings.pop("confirm").replace(".", "_")] = True
    return dict(
        name=api + " " + op,
        kind="pelican." + api,
        config=settings,
        credential={
            "origin": ORIGIN,
            "connection": {"type": api, "origin": ORIGIN, "url": PANEL + "/"},
        },
        **kwargs,
    )


for line in Path("wire.jsonl").read_text().splitlines():
    row = json.loads(line)
    api, key = row["api"], row["key"]
    if key == "plugin.importFile":
        continue  # exercised through the installed worker
    step = {
        "method": row["method"],
        "url": BASE + "/" + api + row["url"],
        "expect_headers": {"accept": "application/json"},
    }
    if row["body"] is not None:
        step["expect_json"] = row["body"]
        step["expect_headers"]["content-type"] = row["mime"]
    step["status"], response, result = RESPONSES[api, key]
    if response is not None:
        step["body" if isinstance(response, str) else "json"] = response
    CASES.append(
        fixture(
            api,
            key,
            row["config"],
            http=[step],
            expect={"items": result, "origins": [0] * len(result), "requests": 1},
        )
    )
    denied = fixture(
        api,
        key,
        row["config"],
        http=[dict(step, status=403, json={"errors": [{"detail": "canary"}]})],
        expect={"requests": 1, "error": {"contains": "403", "excludes": "canary"}},
    )
    denied["name"] += " permission denied"
    CASES.append(denied)
    if "confirm" in row["config"]:
        denial = fixture(
            api,
            key,
            dict(row["config"], confirm="wrong"),
            expect={"error": {"contains": "Confirm"}, "requests": 0},
        )
        denial["name"] += " stale confirmation"
        CASES.append(denial)


def test(name, api, key, config, steps, expect, **extra):
    case = fixture(api, key, config, http=steps, expect=expect, **extra)
    case["name"] = name
    CASES.append(case)
    return case


def reject(name, api, key, cfg):
    return test(name, api, key, cfg, [], {"error": {}, "requests": 0})


routes = {
    (api, key): json.loads(spec)
    for api in ("application", "client")
    for key, spec in (
        line.split("\t") for line in Path(f"src/{api}.routes").read_text().splitlines()
    )
}
for row in map(json.loads, Path("wire.jsonl").read_text().splitlines()):
    api, key = row["api"], row["key"]
    route = routes[api, key]
    _, body, _ = RESPONSES[api, key]
    label = f"{api} {key}"
    if row["list"]:
        test(
            label + " empty",
            api,
            key,
            row["config"],
            [{"json": {**body, "data": []}}],
            {"items": []},
        )
    if route["raw"]:
        test(
            label + " raw",
            api,
            key,
            {**row["config"], "useRawData": True},
            [{"json": body, "headers": {"date": "today", "set-cookie": "omit"}}],
            {"items": [{"status": 200, "headers": {"date": "today"}, "body": body}]},
        )
    if route["paged"]:
        # Page mode still filters sensitive values, but retains record wrappers.
        page = {**body, "data": [record(body["data"][0]["object"], {"id": 7})]}
        test(
            label + " page",
            api,
            key,
            {**row["config"], "keepPage": True},
            [{"json": page}],
            {"items": [page]},
        )

business = {"object": "custom", "data": [{"attributes": {"id": 9}}]}
test(
    "nested resources, nulls, empty collections and colliding attributes",
    "application",
    "server.get",
    {"serverId": "7"},
    [
        {
            "json": record(
                "server",
                {
                    "id": 7,
                    "node": 2,
                    "config": business,
                    "relationships": {
                        "node": record(
                            "node",
                            {
                                "id": 2,
                                "relationships": {
                                    "allocations": collection(
                                        "allocation",
                                        {
                                            "id": 17,
                                            "relationships": {
                                                "server": {
                                                    "object": "null_resource",
                                                    "attributes": None,
                                                }
                                            },
                                        },
                                    )
                                },
                            },
                        ),
                        "databases": {"object": "list", "data": []},
                        "owner": record("user", {"id": 4}),
                    },
                },
            )
        }
    ],
    {
        "items": [
            {
                "id": 7,
                "node": 2,
                "config": business,
                "databases": [],
                "owner": {"id": 4},
                "relationships": {
                    "node": {"id": 2, "allocations": [{"id": 17, "server": None}]}
                },
            }
        ]
    },
)
allocations = collection("allocation", {"id": 7})
test(
    "page preserves relationship envelopes after filtering",
    "client",
    "server.list",
    {"keepPage": True},
    [
        {
            "json": collection(
                "server",
                {
                    "invocation": "omit",
                    "relationships": {
                        "allocations": allocations,
                        "variables": collection(
                            "egg_variable", {"server_value": "omit"}
                        ),
                    },
                },
            )
        }
    ],
    {"items": [collection("server", {"relationships": {"allocations": allocations}})]},
)
test(
    "permissions retain order and input origins across an empty result",
    "client",
    "permission.list",
    {},
    [
        {"json": record("system_permissions", {"permissions": names})}
        for names in ([], ["control.stop", "control.start"], ["file.read"])
    ],
    {
        "items": [
            {"permission": name}
            for name in ("control.stop", "control.start", "file.read")
        ],
        "origins": [1, 1, 2],
    },
    items=[{}, {}, {}],
)
for invalid in (None, {}, ["ok", {"name": "canary"}]):
    test(
        "reject malformed permissions " + str(invalid),
        "client",
        "permission.list",
        {},
        [{"json": record("system_permissions", {"permissions": invalid})}],
        {"error": {"contains": "permission list", "excludes": "canary"}},
    )
test(
    "only add image metadata to rows that lack the field",
    "client",
    "startup.listVariables",
    {"serverUuid": UUID},
    [
        {
            "json": {
                "data": [
                    record("egg_variable", {"name": "A", "docker_images": None}),
                    record("egg_variable", {"name": "B"}),
                ],
                "meta": {"docker_images": {"Demo": "demo:1"}, "other": "omit"},
            }
        }
    ],
    {
        "items": [
            {"name": "A", "docker_images": None},
            {"name": "B", "docker_images": {"Demo": "demo:1"}},
        ]
    },
)
test(
    "bound image metadata expansion",
    "client",
    "startup.listVariables",
    {"serverUuid": UUID},
    [
        {
            "json": {
                "data": [{"name": "A"}] * 100,
                "meta": {"docker_images": {"Demo": "a" * 22000}},
            }
        }
    ],
    {"error": {"contains": "metadata is too large"}},
)
test(
    "reject secrets inside a nested relationship",
    "client",
    "server.get",
    {"serverUuid": UUID},
    [
        {
            "json": record(
                "server",
                {
                    "relationships": {
                        "owner": record("user", {"secret_token": "canary"})
                    }
                },
            )
        }
    ],
    {"error": {"contains": "withheld", "excludes": "canary"}},
)
test(
    "empty accepted write remains pending",
    "client",
    "settings.reinstall",
    {"serverUuid": UUID, "confirm": "settings.reinstall"},
    [{"status": 202}],
    {"items": [{"status": 202, "accepted": True, "body": None}]},
)


for surface, operation, endpoint in (
    ("application", "node.list", "/api/application/nodes?page=1&per_page=25"),
    ("client", "server.list", "/api/client?page=1&per_page=25"),
):
    for prefix in ("", "/", "/team/pelican", "/team/pelican/"):
        test(
            f"{surface} Panel URL {ORIGIN}{prefix}",
            surface,
            operation,
            {},
            [{"url": ORIGIN + prefix.rstrip("/") + endpoint, "json": {"data": []}}],
            {"requests": 1, "items": []},
        )["credential"]["connection"]["url"] = ORIGIN + prefix
    for suffix in (
        "/api",
        "/api/",
        "/api/application",
        "/api/client/",
        "/application",
        "/client",
        "/docs",
    ):
        case = reject(f"{surface} invalid suffix {suffix}", surface, operation, {})
        case["credential"]["connection"]["url"] = PANEL + suffix
        case["expect"]["error"] = {"contains": "Pelican Panel URL"}

for path in (
    "http://panel.example.org",
    PANEL + "?a",
    PANEL + "#a",
    ORIGIN + "/%2f/team",
    ORIGIN + "/../team",
    ORIGIN + "//team",
    ORIGIN + ".other/team",
):
    reject("bad URL " + path, "application", "node.list", {})["credential"][
        "connection"
    ]["url"] = path
reject("missing connection", "client", "account.get", {}).pop("credential")
reject("wrong API", "client", "account.get", {})["credential"]["connection"]["type"] = (
    "application"
)
reject("tampered pair", "application", "node.list", {"resource": "role"})
reject(
    "invalid signal",
    "client",
    "server.power",
    {"serverUuid": UUID, "signal": "reset", "confirm": "server.power"},
)
reject("invalid raw", "application", "node.list", {"useRawData": "false"})
reject(
    "slash in fingerprint",
    "client",
    "sshKey.delete",
    {"fingerprint": "SHA256:a/b", "confirm": "sshKey.delete"},
)
reject(
    "secret input",
    "application",
    "user.create",
    {"email": "test@example.org", "username": "test", "password": "canary"},
)
reject(
    "private import",
    "application",
    "plugin.importUrl",
    {"url": "https://127.0.0.1/x", "confirm": "plugin.importUrl"},
)
reject(
    "wrong webhook scope",
    "application",
    "webhook.create",
    {
        "name": "Test",
        "event": "server:created",
        "scope": "server",
        "endpoint": "https://example.org/hook",
        "confirm": "webhook.create",
    },
)
reject(
    "secret startup key",
    "client",
    "startup.updateVariable",
    {
        "serverUuid": UUID,
        "key": "DB_PASSWORD",
        "value": "canary",
        "confirm": "startup.updateVariable",
    },
)
reject("path traversal", "application", "server.getByExternalId", {"externalId": ".."})
reject(
    "ignore hidden user ID",
    "application",
    "server.getByExternalId",
    {"userExternalId": "user-7"},
)
reject(
    "ignore old shared ID",
    "application",
    "user.getByExternalId",
    {"externalId": "server-7"},
)
reject(
    "invalid user ID", "application", "user.getByExternalId", {"userExternalId": "a/b"}
)
test(
    "map user external ID independently of server",
    "application",
    "user.getByExternalId",
    {"userExternalId": "{{ $json.external_id }}", "externalId": "server-7"},
    [{"url": BASE + "/application/users/external/user%207", "json": {"id": 8}}],
    {"items": [{"id": 8}]},
    items=[{"external_id": "user 7"}],
)
reject("bad uuid", "client", "server.get", {"serverUuid": "123"})
reject(
    "secret key in mapped body",
    "application",
    "server.updateStartup",
    {
        "serverId": "1",
        "eggId": "1",
        "environment": {"secret_token": "canary"},
        "skip_scripts": True,
        "confirm": "server.updateStartup",
    },
)
reject("over limit", "application", "node.list", {})["items"] = [{}] * 17
reject("over paging budget", "client", "server.list", {"pages": 10})["items"] = [
    {}
] * 103
for n in (0, 1, 16, 17):
    api = "client" if n == 17 else "application"
    op = "server.getResources" if api == "client" else "node.get"
    cfg = {"serverUuid": UUID} if api == "client" else {"nodeId": "{{ $json.id }}"}
    steps = [
        {
            "url": BASE
            + (
                "/client/servers/" + UUID + "/resources"
                if api == "client"
                else "/application/nodes/" + str(i + 1)
            ),
            "json": {"index": i},
        }
        for i in range(n)
    ]
    test(
        f"{n} items",
        api,
        op,
        cfg,
        steps,
        {"items": [x["json"] for x in steps], "origins": list(range(n))},
        items=[{"id": i + 1} for i in range(n)],
    )
test(
    "collect failures",
    "client",
    "account.get",
    {},
    [{"status": 403, "body": "canary"}, {"json": {"id": 2}}],
    {
        "items": [{"id": 2}],
        "origins": [1],
        "item_errors": [{"index": 0, "contains": "403", "excludes": "canary"}],
    },
    items=[{}, {}],
    continue_on_item_errors=True,
)
test(
    "no write replay",
    "client",
    "server.power",
    {"serverUuid": UUID, "signal": "stop", "confirm": "server.power"},
    [{"error": "canary"}],
    {"error": {"contains": "Outcome unknown", "excludes": "canary"}, "requests": 1},
)
nodes = [
    {"id": 1, "name": "North", "allocated_resources": {"memory": 1024}},
    {"id": 2, "name": "South", "allocated_resources": {"memory": 2048}},
]
node_page = {
    "object": "list",
    "data": [{"object": "node", "attributes": node} for node in nodes],
    "meta": {"pagination": {"current_page": 1, "total_pages": 1}},
}
test(
    "node list exposes attributes and keeps input origins",
    "application",
    "node.list",
    {},
    [{"json": {"data": []}}, {"json": node_page}],
    {"items": nodes, "origins": [1, 1], "requests": 2},
    items=[{}, {}],
)
test(
    "raw mode preserves Pelican wrappers",
    "application",
    "node.list",
    {"useRawData": True},
    [{"json": node_page, "headers": {"set-cookie": "canary"}}],
    {"items": [{"status": 200, "headers": {}, "body": node_page}]},
)
account = {
    "uuid": UUID,
    "type": "player",
    "relationships": {"roles": {"data": [{"object": "role", "attributes": {"id": 1}}]}},
}
test(
    "single resource keeps business fields and nested relationships",
    "client",
    "account.get",
    {},
    [{"json": {"object": "user", "attributes": account, "meta": {"source": "test"}}}],
    {"items": [{"uuid": UUID, "type": "player", "roles": [{"id": 1}]}]},
)
test(
    "unwrap only resource records in a mixed array",
    "client",
    "account.activity",
    {},
    [
        {
            "json": [
                {"type": "activity_log", "attributes": {"event": "start"}},
                {"id": 7, "attributes": {"note": "ordinary field"}},
                {"attributes": []},
                None,
            ]
        }
    ],
    {
        "items": [
            {"event": "start"},
            {"id": 7, "attributes": {"note": "ordinary field"}},
            {"attributes": []},
            {"value": None},
        ]
    },
)
test(
    "collection",
    "application",
    "node.list",
    {"baseUrl": "https://other.invalid", "nodeId": "bad", "useRawData": False},
    [{"url": BASE + "/application/nodes?page=1&per_page=25", "json": {"data": [1, 2]}}],
    {"items": [{"value": 1}, {"value": 2}]},
)
test(
    "no secrets",
    "client",
    "account.get",
    {},
    [{"json": {"meta": {"secret_token": "canary"}}}],
    {"error": {"contains": "withheld", "excludes": "canary"}},
)
test(
    "environment omitted",
    "application",
    "server.get",
    {"serverId": 42},
    [
        {
            "json": {
                "attributes": {
                    "container": {"environment": {"abc": "canary"}, "image": "ok"}
                }
            }
        }
    ],
    {"items": [{"container": {"image": "ok"}}]},
)
test(
    "encoded file path",
    "client",
    "file.readText",
    {"directory": "/cfg", "filenamePick": "a b.txt", "serverUuid": UUID},
    [
        {
            "url": BASE
            + "/client/servers/"
            + UUID
            + "/files/contents?file="
            + quote("/cfg/a b.txt", safe=""),
            "body": "",
        }
    ],
    {"items": [{"value": ""}]},
)
for status in (400, 401, 403, 404, 409, 422, 423, 429, 500):
    test(
        f"safe HTTP {status}",
        "client",
        "account.get",
        {},
        [{"status": status, "json": {"errors": [{"detail": "canary"}]}}],
        {"error": {"contains": str(status), "excludes": "canary"}},
    )
pages = [
    {
        "url": BASE + f"/client?page={i}&per_page=25",
        "json": {
            "data": [{"object": "server", "attributes": {"id": i}}],
            "meta": {
                "pagination": {
                    "current_page": i,
                    "total_pages": 2,
                    "links": {"next": "https://wrong.example.org"},
                }
            },
        },
    }
    for i in (1, 2)
]
test(
    "page by number",
    "client",
    "server.list",
    {"pages": 2},
    pages,
    {"items": [{"id": 1}, {"id": 2}]},
)
test(
    "stalled page",
    "client",
    "server.list",
    {"pages": 2},
    [pages[0], {"json": pages[0]["json"]}],
    {"error": {"contains": "stalled"}},
)
test(
    "bad response",
    "client",
    "account.get",
    {},
    [{"body": "bad"}],
    {"error": {"contains": "Invalid JSON"}},
)
test(
    "empty response",
    "client",
    "server.list",
    {},
    [{"json": {"data": []}}],
    {"items": []},
)
test(
    "page metadata",
    "client",
    "server.list",
    {"keepPage": True},
    [pages[0]],
    {"items": [pages[0]["json"]]},
)
test(
    "page cap",
    "client",
    "server.list",
    {"pages": 2},
    [
        pages[0],
        {
            "json": {
                "data": [],
                "meta": {"pagination": {"current_page": 2, "total_pages": 3}},
            }
        },
    ],
    {"error": {"contains": "More pages remain"}},
)
for label, directory, location, expected_path in (
    ("subdirectory", "/my files/", "log 1.txt", "/my files/log 1.txt"),
    ("root", "/", "log.txt", "/log.txt"),
    ("manual path", None, "/cfg/log.txt", "/cfg/log.txt"),
):
    test(
        "copy " + label,
        "client",
        "file.copy",
        {
            "serverUuid": UUID,
            "confirm": "file.copy",
            "location": "{{ $json.name }}",
            "directory": "/stale",
            **({"copyDirectory": directory} if directory else {}),
        },
        [{"status": 204, "expect_json": {"location": expected_path}}],
        {"items": [{"success": True, "status": 204}], "requests": 1},
        items=[{"name": location}],
    )
reject(
    "copy file outside selected directory",
    "client",
    "file.copy",
    {
        "serverUuid": UUID,
        "confirm": "file.copy",
        "copyDirectory": "/cfg",
        "location": "../x",
    },
)
test(
    "decompress sends root and name separately",
    "client",
    "file.decompress",
    {
        "serverUuid": UUID,
        "confirm": "file.decompress",
        "root": "/archive",
        "file": "game 1.zip",
    },
    [{"status": 204, "expect_json": {"root": "/archive", "file": "game 1.zip"}}],
    {"items": [{"success": True, "status": 204}], "requests": 1},
)
test(
    "zero bytes",
    "client",
    "file.writeText",
    {
        "serverUuid": UUID,
        "filenamePick": "/new.txt",
        "contents": "",
        "confirm": "file.writeText",
    },
    [{"status": 204, "expect_json": ""}],
    {"items": [{"success": True, "status": 204}]},
)
test(
    "typed mapping",
    "client",
    "file.delete",
    {
        "serverUuid": UUID,
        "root": "/",
        "files": "{{ $json.files }}",
        "confirm": "file.delete",
    },
    [{"status": 204, "expect_json": {"root": "/", "files": ["xyz"]}}],
    {"items": [{"success": True, "status": 204}]},
    items=[{"files": ["xyz"]}],
)
test(
    "one role",
    "application",
    "user.assignRoles",
    {"userId": "5", "roleId": "3", "confirm": "user.assignRoles"},
    [
        {
            "status": 200,
            "expect_json": {"roles": [3]},
            "json": {"object": "user", "attributes": {"id": 5}},
        }
    ],
    {"items": [{"id": 5}]},
)
test(
    "mapped allocation",
    "application",
    "server.create",
    {
        "userId": "1",
        "eggId": "2",
        "name": "Demo",
        "environment": {},
        "allocationId": "{{ $json.id }}",
        "limits": {"cpu": 100, "memory": 512, "disk": 2048, "swap": 0, "io": 500},
        "feature_limits": {"allocations": 1, "databases": 0, "backups": 1},
    },
    [
        {
            "status": 201,
            "json": {"object": "server", "attributes": {"id": 7}},
            "expect_json": {
                "user": 1,
                "egg": 2,
                "name": "Demo",
                "allocation": {"default": 42},
                "environment": {},
                "limits": {
                    "cpu": 100,
                    "memory": 512,
                    "disk": 2048,
                    "swap": 0,
                    "io": 500,
                },
                "feature_limits": {"allocations": 1, "databases": 0, "backups": 1},
            },
        }
    ],
    {"items": [{"id": 7}]},
    items=[{"id": 42}],
)
cases = CASES
