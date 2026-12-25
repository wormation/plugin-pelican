"""Offline contract checks. No schema download, credentials or tenant required."""

import json
import re
import sys
import tomllib
from hashlib import sha256
from pathlib import Path

from catalog import APIS, BLOCKED, catalog, generate
from responses import RESPONSES

# Maintainer-approved v0.4.0 dispatch tables, including each operation's
# method, path, input bindings, confirmation, paging and raw response policy.
RELEASE_ROUTES = {
    "application": "c733b142696b3cae4405530840db9f5f232c1fea1b2dc493ec5c921ca85d1dc7",
    "client": "c896eb6d050b4326868e872278799c5527fc73e659e533aa3388e822ca99ab31",
}


def check():
    for path, content in generate():
        assert Path(path).read_text() == content, f"Regenerate {path}"
    manifest = tomllib.loads(Path("manifest.toml").read_text())
    assert manifest["kinds"] == ["pelican." + api for api in APIS]
    assert (
        manifest["version"]
        == tomllib.loads(Path("Cargo.toml").read_text())["package"]["version"]
    )
    assert (
        manifest["hosts"] == []
        and manifest["hosts_from_credentials"]
        and manifest["tenant_hosts"]
    )
    assert manifest["credential_bindings"] == [
        {"type": api, "kinds": ["pelican." + api], "required": True} for api in APIS
    ]
    assert {c["id"]: c["test_path"] for c in manifest["credential_types"]} == {
        "application": "/api/application/nodes",
        "client": "/api/client/account",
    }
    for credential in manifest["credential_types"]:
        url = credential["service_url"]
        assert url["path"] and url["label"] == "Pelican Panel URL"
        assert url["placeholder"] == "https://panel.example.org"
    fixtures = {}
    for row in map(json.loads, Path("wire.jsonl").read_text().splitlines()):
        pair = row["api"], row["key"]
        assert pair not in fixtures, pair
        fixtures[pair] = row
    assert fixtures.keys() == RESPONSES.keys()
    for api in APIS:
        form = json.loads(Path(f"src/{api}.json").read_text())
        fields = {f["name"]: f for f in form["fields"]}
        assert len(fields) == len(form["fields"])
        if api == "application":
            # ServerData always serializes container.environment in Panel 1.0.1.
            assert {"serverId", "externalId"}.isdisjoint(form["lookups"])
            assert all(
                d["path"] != "/api/application/servers"
                for d in form["lookups"].values()
            )
            assert fields["userExternalId"]["showIf"]["operation"] == [
                "user.getByExternalId"
            ]
            assert fields["externalId"]["showIf"]["operation"] == [
                "server.getByExternalId"
            ]
        assert (
            not {"credential", "headers", "api_key", "password", "baseUrl"}
            & fields.keys()
        )
        actions = list(catalog(api))
        assert len(actions) == len(dict(actions))
        options = fields["operation"]["options"]
        assert [o["value"] for o in options] == [
            k for k, v in actions if not v["blocked"]
        ]
        assert dict(actions)[fields["operation"]["default"]]["method"] == "GET"
        if api == "client":
            resources = {o["value"]: o["label"] for o in fields["resource"]["options"]}
            assert (
                resources["file"] == "File"
                and fields["file"]["label"] == "Archive file"
            )
        assert {k for k, v in actions if v["blocked"]} == BLOCKED[api].keys()
        for key, action in actions:
            if action["blocked"]:
                continue
            row = fixtures.pop((api, key))
            status, body, items = RESPONSES[api, key]
            assert [str(status)] == action["success"], key
            assert row["list"] == (isinstance(body, dict) and "data" in body), key
            assert items and all(isinstance(item, dict) for item in items), key
            assert row["method"] == action["method"]
            pattern = re.sub(
                r"\{\w+\}",
                "[^/]+",
                action["path"].replace("{force}", "force").rstrip("/"),
            )
            assert re.fullmatch(pattern, row["url"].split("?")[0]), key
            assert action["confirm"] == (row["config"].get("confirm") == key), key
            if action["confirm"]:
                confirm = fields["confirm_" + key.replace(".", "_")]
                assert confirm["confirmationFor"] == "operation" and confirm["showIf"][
                    "operation"
                ] == [key]
            for name, location, wire, typ, required in action["fields"]:
                assert key in fields[name]["showIf"]["operation"]
                if required:
                    assert name in row["config"], (key, name)
        for name, declaration in form["lookups"].items():
            assert fields[name]["type"] == "string"
            assert re.fullmatch(f"/api/{api}(/.+)?", declaration["path"])
            assert "password" not in str(declaration)
    assert not fixtures, fixtures.keys()
    print(
        "All 154 route contracts accounted for. Selectable actions have request and response fixtures."
    )
    if "--release" in sys.argv:
        if manifest["version"] != "0.4.0" or not __debug__:
            sys.exit("Release requires a reviewed version and enabled contract checks.")
        for api, digest in RELEASE_ROUTES.items():
            routes = Path(f"src/{api}.routes").read_bytes()
            if sha256(routes).hexdigest() != digest:
                sys.exit(f"Release blocked: review changed {api} operations.")
        print("Approved v0.4.0 scope: 138 operations; 16 sensitive operations excluded.")


if __name__ == "__main__":
    check()
