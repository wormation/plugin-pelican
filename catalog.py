"""Compile the two forms and dispatch allowlist from reviewed Pelican contracts."""

import json
import re
import sys
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from extract import compact

PIN = "b7ef9f979ff69bf980423e55a072e40d4b9a238df74ca017c4f3856814794367"
APIS = ("application", "client")

# One line per relative path. The stable action key is resource + verb label.
ROUTES = {
    "application": """
node /nodes GET:list POST:create
node /nodes/{node} GET:get PATCH:update DELETE:delete
node /nodes/deployable GET:listDeployable
node /nodes/{node}/configuration GET:configuration
allocation /nodes/{node}/allocations GET:list POST:create
allocation /nodes/{node}/allocations/{allocation} DELETE:delete
server /servers GET:list POST:create
server /servers/{server} GET:get DELETE:delete
server /servers/{server}/{force} DELETE:forceDelete
server /servers/external/{external_id} GET:getByExternalId
server /servers/{server}/details PATCH:updateDetails
server /servers/{server}/build PATCH:updateBuild
server /servers/{server}/startup PATCH:updateStartup
server /servers/{server}/suspend POST:suspend
server /servers/{server}/unsuspend POST:unsuspend
server /servers/{server}/reinstall POST:reinstall
server /servers/{server}/transfer POST:transfer
server /servers/{server}/transfer/cancel POST:cancelTransfer
user /users GET:list POST:create
user /users/{user} GET:get PATCH:update DELETE:delete
user /users/external/{externalId} GET:getByExternalId
user /users/{user}/roles/assign PATCH:assignRoles
user /users/{user}/roles/remove PATCH:removeRoles
role /roles GET:list POST:create
role /roles/{role} GET:get PATCH:update DELETE:delete
egg /eggs GET:list
egg /eggs/{egg} GET:get DELETE:delete
egg /eggs/uuid/{egg} DELETE:deleteByUuid
egg /eggs/{egg}/export GET:export
egg /eggs/import POST:import
database /servers/{server}/databases GET:list POST:create
database /servers/{server}/databases/{database} GET:get DELETE:delete
database /servers/{server}/databases/{database}/reset-password POST:resetPassword
host /database-hosts GET:list POST:create
host /database-hosts/{databaseHost} GET:get PATCH:update DELETE:delete
mount /mounts GET:list POST:create
mount /mounts/{mount} GET:get PATCH:update DELETE:delete
mount /mounts/{mount}/eggs GET:listEggs POST:addEggs
mount /mounts/{mount}/nodes GET:listNodes POST:addNodes
mount /mounts/{mount}/servers GET:listServers POST:addServers
mount /mounts/{mount}/eggs/{egg_id} DELETE:removeEgg
mount /mounts/{mount}/nodes/{node_id} DELETE:removeNode
mount /mounts/{mount}/servers/{server_id} DELETE:removeServer
plugin /plugins GET:list
plugin /plugins/{plugin} GET:get
plugin /plugins/import/file POST:importFile
plugin /plugins/import/url POST:importUrl
plugin /plugins/hub PUT:configureHub
plugin /plugins/{plugin}/install POST:install
plugin /plugins/{plugin}/uninstall POST:uninstall
plugin /plugins/{plugin}/update POST:update
plugin /plugins/{plugin}/enable POST:enable
plugin /plugins/{plugin}/disable POST:disable
webhook /webhooks GET:list POST:create
webhook /webhooks/{webhook} GET:get PATCH:update DELETE:delete
webhook /webhooks/{webhook}/test POST:test
webhook /webhooks/types GET:listTypes
webhook /webhooks/events GET:listEvents
""",
    "client": """
account /account GET:get
account /account/activity GET:activity
account /account/username PUT:changeUsername
account /account/email PUT:changeEmail
account /account/password PUT:changePassword
server / GET:list
server /servers/{server} GET:get
server /servers/{server}/resources GET:getResources
server /servers/{server}/activity GET:activity
server /servers/{server}/websocket GET:websocket
server /servers/{server}/power POST:power
server /servers/{server}/command POST:sendCommand
backup /servers/{server}/backups GET:list POST:create
backup /servers/{server}/backups/{backup} GET:get DELETE:delete
backup /servers/{server}/backups/{backup}/download GET:download
backup /servers/{server}/backups/{backup}/rename PUT:rename
backup /servers/{server}/backups/{backup}/lock POST:toggleLock
backup /servers/{server}/backups/{backup}/restore POST:restore
file /servers/{server}/files/list GET:list
file /servers/{server}/files/contents GET:readText
file /servers/{server}/files/download GET:download
file /servers/{server}/files/upload GET:upload
file /servers/{server}/files/rename PUT:rename
file /servers/{server}/files/copy POST:copy
file /servers/{server}/files/write POST:writeText
file /servers/{server}/files/compress POST:compress
file /servers/{server}/files/decompress POST:decompress
file /servers/{server}/files/delete POST:delete
file /servers/{server}/files/create-folder POST:createFolder
file /servers/{server}/files/chmod POST:changeMode
file /servers/{server}/files/pull POST:pull
schedule /servers/{server}/schedules GET:list POST:create
schedule /servers/{server}/schedules/{schedule} GET:get POST:update DELETE:delete
schedule /servers/{server}/schedules/{schedule}/execute POST:execute
task /servers/{server}/schedules/{schedule}/tasks POST:create
task /servers/{server}/schedules/{schedule}/tasks/{task} POST:update DELETE:delete
allocation /servers/{server}/network/allocations GET:list POST:create
allocation /servers/{server}/network/allocations/{allocation} POST:updateNotes DELETE:delete
allocation /servers/{server}/network/allocations/{allocation}/primary POST:setPrimary
database /servers/{server}/databases GET:list POST:create
database /servers/{server}/databases/{database} DELETE:delete
database /servers/{server}/databases/{database}/rotate-password POST:rotatePassword
subuser /servers/{server}/users GET:list POST:create
subuser /servers/{server}/users/{user} GET:get POST:update DELETE:delete
permission /permissions GET:list
startup /servers/{server}/startup GET:listVariables
startup /servers/{server}/startup/variable PUT:updateVariable
settings /servers/{server}/settings/rename POST:rename
settings /servers/{server}/settings/description POST:setDescription
settings /servers/{server}/settings/reinstall POST:reinstall
settings /servers/{server}/settings/docker-image PUT:setDockerImage
apiKey /account/api-keys GET:list POST:create
apiKey /account/api-keys/{identifier} DELETE:delete
sshKey /account/ssh-keys GET:list POST:create
sshKey /account/ssh-keys/{fingerprint} DELETE:delete
""",
}

BLOCKED = {
    "application": {
        "node.configuration": "May return the Wings daemon token",
        "plugin.configureHub": "Requires a Hub secret",
        **{
            f"webhook.{op}": "May return private delivery headers or endpoint secrets"
            for op in ("list", "get", "update", "test")
        },
    },
    "client": {
        **{
            f"account.change{key}": "Requires current password"
            for key in ("Email", "Username", "Password")
        },
        "apiKey.create": "Returns a new secret token",
        "server.websocket": "Returns a WebSocket token",
        **{
            k: "Returns a signed URL"
            for k in ("backup.download", "file.download", "file.upload")
        },
        "database.create": "Includes the generated password",
        "database.rotatePassword": "Includes the generated password",
    },
}

PAGING = {
    "application": {
        "node.list",
        "allocation.list",
        "server.list",
        "user.list",
        "role.list",
        "host.list",
        "mount.list",
        "plugin.list",
    },
    "client": {"server.list", "account.activity", "server.activity", "backup.list"},
}
LABELS = {
    "apiKey": "API key",
    "sshKey": "SSH key",
    "host": "Database host",
    "task": "Schedule task",
    "settings": "Server settings",
    "plugin": "Panel plugin",
    "node": "Node",
    "externalId": "Server external ID",
    "userExternalId": "User external ID",
    "id": "ID",
    "eggUuid": "Egg UUID",
    "ip": "IP address",
    "fqdn": "Host name (FQDN)",
    "time_offset": "Delay (seconds, 0–900)",
    "memory": "Memory (MiB)",
    "disk": "Disk (MiB)",
    "cpu": "CPU (%)",
    "directory": "Directory",
    "copyDirectory": "Source directory",
    "location": "Source file",
    "roles": "Role IDs",
    "server_id": "Server ID",
    "identifier": "Key identifier",
    "pages": "Maximum pages (1–10)",
    "page": "Starting page",
    "nameFilter": "Name filter",
    "url": "Public HTTPS URL",
    "notes": "Allocation notes",
    "confirm": "Confirm action",
    "permission": "Permission",
    "filename": "File name",
    "filenamePick": "File name or path",
    "onlyFree": "Only unassigned allocations",
    "cpu_overallocate": "CPU overallocation (%)",
    "disk_overallocate": "Disk overallocation (%)",
    "memory_overallocate": "Memory overallocation (%)",
    "daemon_sftp": "SFTP port",
    "daemon_listen": "Daemon listen port",
    "daemon_connect": "Daemon connection port",
    "endpoint": "Public HTTPS endpoint",
    "serverUuid": "Server UUID",
    "public_key": "SSH public key",
    "uploadName": "Archive file name",
    "oom_killer": "Enable OOM killer",
    "truncate": "Delete existing files before restore",
    "perPage": "Items per page",
    "delete": "Delete plugin files",
    "use_header": "Use remote file name",
}
HELP = {
    "signal": "Stop requests a clean shutdown. Kill immediately terminates the process.",
    "files": "JSON array: names, {from,to} pairs for rename, or {file,mode} for permissions.",
    "environment": "Nonsecret egg variables only. Never enter access keys or passwords.",
    "limits": "JSON: memory and disk in MiB, swap, io, cpu and optional threads.",
    "feature_limits": "JSON counts for databases, allocations and backups.",
    "allocation": 'Use {"default":42} or omit this field and use Deploy.',
    "deploy": 'Automatic placement: {"dedicated_ip":false,"tags":[],"port_range":[]}.',
    "url": "Pelican fetches this address. Use a trusted public URL without credentials.",
    "eggContent": "Raw YAML or JSON. A matching UUID overwrites the installed egg.",
    "contents": "Plain UTF-8. Existing file contents will be replaced. No secrets.",
    "truncate": "Remove existing server files before restoring the selected backup.",
    "serverUuid": "Use the full UUID. Only grant lookup for accounts without startup-variable access.",
    "serverId": "Enter a numeric ID or map {{ $json.id }} from Application → Server → List. Server lookups are disabled because the list includes environment values.",
    "externalId": "Enter the server's external ID or map {{ $json.external_id }}.",
    "permissions": "JSON array of names. Permission → List returns one permission field per item.",
    "ports": 'JSON array of ports or ranges, e.g. ["25565","25570-25575"].',
    "public_key": "Paste the OpenSSH public key only.",
    "command": "Runs once per input on the server console. Never include secrets.",
    "file": "Choose an archive in Root. Pelican receives Root and the file name separately.",
    "location": "Choose a name in Source directory or leave the directory blank and enter a full path.",
    "ignored": "One excluded path or pattern per line.",
    "uploadName": "The input must contain binary.id. Import may reinstall an existing plugin.",
    "filenamePick": "With Directory, choose a single file name. Otherwise enter a path such as /logs/latest.log.",
    "backupUuid": "Check completion and lock state first. Restore may overwrite existing files.",
    "endpoint": "Pelican sends events to this address. Never include a token or secret.",
    "time_offset": "Delay after the previous task finishes.",
    "action": "Provide the command, power signal or file list in Payload. Use only nonsecret values.",
    "pages": "One requests a single page. Larger values fail if more pages remain.",
    "fingerprint": "Paste the complete fingerprint. The host cannot send IDs containing a slash.",
}


def title(key):
    return LABELS.get(
        key,
        re.sub(r"([A-Z])", r" \1", key.replace("_", " "))
        .strip()
        .capitalize()
        .replace(" uuid", " UUID")
        .replace(" id", " ID")
        .replace(" url", " URL"),
    )


def permission(api, key, method):
    resource, verb = key.split(".")
    if api == "application":
        scope = {"database": "server_database", "host": "database_host"}.get(
            resource, resource
        )
        return scope + (" read" if method == "GET" else " write")
    if resource in ("apiKey", "account", "permission", "sshKey"):
        return "Account"
    if resource == "server":
        return {
            "activity": "activity.read",
            "power": "control.start / stop / restart (by signal)",
            "sendCommand": "control.console",
            "websocket": "websocket.connect",
        }.get(verb, "Server access")
    if resource == "file":
        return "file." + {
            "list": "read",
            "readText": "read-content",
            "download": "read-content",
            "rename": "update",
            "changeMode": "update",
            "delete": "delete",
            "compress": "archive",
        }.get(verb, "create")
    if resource == "task":
        return "schedule.delete" if verb == "delete" else "schedule.update"
    if resource == "settings":
        return {
            "rename": "settings.rename",
            "setDescription": "settings.description",
            "reinstall": "settings.reinstall",
            "setDockerImage": "startup.docker-image",
        }[verb]
    return (
        ("user" if resource == "subuser" else resource)
        + "."
        + {
            "list": "read",
            "get": "read",
            "toggleLock": "delete",
            "rename": "delete",
            "execute": "update",
            "updateNotes": "update",
            "setPrimary": "update",
            "rotatePassword": "update",
            "listVariables": "read",
            "updateVariable": "update",
        }.get(verb, verb)
    )


def pickers(api):
    routes = {}

    def add(key, path, label="name", value="id", detail=None, paged=False, **extra):
        routes[key] = {
            "path": f"/api/{api}{path}",
            "items": "/data",
            "label": ["/attributes/" + label],
            "value": "/attributes/" + value,
            "detail": "/attributes/" + (detail or value),
        }
        if paged:
            routes[key]["page"] = {"param": "page", "size": "per_page"}
        routes[key].update(extra)

    if api == "application":
        for field, path in (
            ("nodeId", "nodes"),
            ("roleId", "roles"),
            ("mountId", "mounts"),
            ("databaseHostId", "database-hosts"),
            ("pluginId", "plugins"),
        ):
            add(field, "/" + path, paged=True)
        add("userId", "/users", "username", paged=True)
        add("userExternalId", "/users", "username", "external_id", paged=True)
        add("eggId", "/eggs")
        add("eggUuid", "/eggs", value="uuid")
        add(
            "allocationId",
            "/nodes/{nodeId}/allocations",
            "ip",
            detail="port",
            paged=True,
        )
        add("databaseId", "/servers/{serverId}/databases", "database")
        for field, path, value in (
            ("type", "types", "id"),
            ("event", "events", "event"),
        ):
            routes[field] = {
                "path": f"/api/{api}/webhooks/{path}",
                "items": "/data",
                "label": ["/label"],
                "value": "/" + value,
            }
        routes["event"]["query"] = {"scope": {"field": "scope", "optional": True}}
    else:
        add("serverUuid", "", value="uuid", detail="identifier", paged=True)
        base = "/servers/{serverUuid}"
        add("backupUuid", base + "/backups", value="uuid", paged=True)
        add("subuserUuid", base + "/users", "username", "uuid")
        add("databaseId", base + "/databases")
        add("allocationId", base + "/network/allocations", "ip", detail="port")
        add("scheduleId", base + "/schedules")
        add(
            "taskId",
            base + "/schedules/{scheduleId}",
            "action",
            items="/attributes/relationships/tasks/data",
        )
        for field, parent in (
            ("filenamePick", "directory"),
            ("location", "copyDirectory"),
            ("file", "root"),
        ):
            add(
                field,
                base + "/files/list",
                value="name",
                detail="size",
                query={"directory": {"field": parent, "optional": True}},
            )
        add("fingerprint", "/account/ssh-keys", value="fingerprint")
        add("identifier", "/account/api-keys", "description", "identifier")
        routes["identifier"]["label"].append("/attributes/identifier")
    return routes


def inputs(api, key, spec):
    """name, wire location, wire key, type, required. No arbitrary request fields."""
    app = api == "application"
    fields = []

    def add(name, where, wire, kind="string", required=False):
        fields.append([name, where, wire, kind, required])

    for path in re.findall(r"{(\w+)}", spec["path"]):
        if path == "force":
            continue
        name = {
            "external_id": "externalId",
            "externalId": "userExternalId",
            "identifier": "identifier",
            "fingerprint": "fingerprint",
        }.get(path, path.removesuffix("_id") + "Id")
        if key == "egg.deleteByUuid":
            name = "eggUuid"
        if not app:
            name = {
                "server": "serverUuid",
                "user": "subuserUuid",
                "backup": "backupUuid",
            }.get(path, name)
        kind = "uuid" if name.endswith("Uuid") else "id"
        if name in (
            "externalId",
            "userExternalId",
            "pluginId",
            "fingerprint",
            "identifier",
        ):
            kind = "segment"
        add(name, "path", path, kind, True)
    if key in PAGING[api]:
        add("page", "query", "page", "integer")
        add("perPage", "query", "per_page", "integer")
        if not app:
            add("pages", "local", "pages", "integer")
        if key in (
            "server.list",
            "node.list",
            "host.list",
            "role.list",
            "mount.list",
            "plugin.list",
        ):
            add("nameFilter", "query", "filter[name]")
        if key == "user.list":
            add("usernameFilter", "query", "filter[username]")
        if key == "allocation.list":
            add("onlyFree", "query", "filter[server_id]", "boolean")
        if key.endswith(".activity"):
            add("eventFilter", "query", "filter[event]")
    if key == "server.list" and not app:
        add("access", "query", "type", ["owner", "admin", "admin-all"])
    if key == "node.listDeployable":
        for field in ("page", "memory", "disk", "cpu"):
            add(field, "query", field, "integer", field in ("memory", "disk"))
        add("tags", "query", "tags[]", "array")
    if key == "egg.export":
        add("format", "query", "format", ["yaml", "json"])
    if key == "egg.import":
        add("eggContent", "raw", "egg", "text", True)
    if key == "plugin.importFile":
        add("uploadName", "upload", "plugin", "string", True)
    if key == "webhook.listEvents":
        add("scope", "query", "scope", ["global", "server"])
    if key == "file.copy":
        add("copyDirectory", "local", "directory")
    if key in ("file.list", "file.readText", "file.writeText"):
        add("directory", "query" if key == "file.list" else "local", "directory")
        if key != "file.list":
            add("filenamePick", "query", "file", "string", True)
        if key == "file.writeText":
            add("contents", "raw", "text", "text", True)
    if key == "server.transfer":
        add("nodeId", "body", "node_id", "id", True)
        add("allocationId", "body", "allocation_id", "id", True)
        add("allocation_additional", "body", "allocation_additional", "array")
    if key == "server.create":
        add("nodeId", "local", "node", "id")
        add("allocationId", "single", "allocation", "id")
    if key == "startup.updateVariable":
        for field in ("key", "value"):
            add(field, "body", field, "string", True)
    for wire, kind in spec["fields"].items():
        if wire in ("password", "headers", "daemon_config") or key == "file.writeText":
            continue
        required = wire in spec["required"]
        if isinstance(kind, str):
            kind = kind.rstrip("!").replace("number", "integer")
        name = wire
        if wire in ("user", "egg") or (key == "database.create" and wire == "host"):
            name, kind = ("databaseHostId" if wire == "host" else wire + "Id"), "id"
        if wire == "environment":
            kind = "object"
        if wire == "allocation" and key == "server.updateBuild":
            name = "primaryAllocation"
        if wire == "type":
            kind = "string"
        if wire == "scope":
            kind = ["global", "server"]
        if wire in ("command", "ignored", "public_key"):
            kind = "text"
        if wire == "roles":
            add("roleId", "single", "roles", "id")
            required = False
        if wire == "events":
            add("event", "single", "events")
            required = False
        if wire == "server_id":
            name, kind = "serverId", "id"
        if wire == "payload" and app:
            name, kind = "webhookPayload", "object?"
        add(name, "body", wire, kind, required)
    return fields


def catalog(api):
    records = [
        r
        for r in map(json.loads, Path("contracts.jsonl").read_text().splitlines())
        if r["api"] == api
    ]
    routes = {(r["method"], r["path"]): r for r in records}
    assert len(routes) == len(records) == (85 if api == "application" else 69)
    for line in ROUTES[api].strip().splitlines():
        resource, path, *actions = line.split()
        for action in actions:
            method, verb = action.split(":")
            spec = routes.pop((method, path))
            key = resource + "." + verb
            blocked = BLOCKED[api].get(key)
            confirm = method != "GET" and (
                method == "DELETE"
                or resource
                in (
                    "plugin",
                    "file",
                    "subuser",
                    "role",
                    "task",
                    "webhook",
                    "sshKey",
                    "startup",
                    "settings",
                )
                or verb not in ("create", "update", "rename", "updateNotes")
                or key in ("host.update", "user.update")
            )
            yield (
                key,
                {
                    "resource": resource,
                    "label": title(verb),
                    "method": method,
                    "path": path,
                    "confirm": confirm,
                    "paged": key in PAGING[api],
                    "blocked": blocked,
                    "fields": [] if blocked else inputs(api, key, spec),
                    "upstream": spec["id"],
                    "success": spec["success"],
                    "permission": permission(api, key, method),
                },
            )
    assert not routes, routes.keys()


def form(api, actions):
    enabled = {k: v for k, v in actions.items() if not v["blocked"]}
    resources = list(dict.fromkeys(x["resource"] for x in enabled.values()))

    def selector(name, options, default):
        return {
            "name": name,
            "label": title(name),
            "type": "select",
            "required": True,
            "searchable": True,
            "runtimeExpression": False,
            "default": default,
            "options": options,
        }

    fields = [
        selector(
            "resource",
            [
                {
                    "value": k,
                    "label": "Node allocation"
                    if api == "application" and k == "allocation"
                    else title(k),
                }
                for k in resources
            ],
            resources[0],
        ),
        dict(
            selector(
                "operation",
                [
                    {"value": k, "label": v["label"], "parents": [v["resource"]]}
                    for k, v in enabled.items()
                ],
                next(iter(enabled)),
            ),
            dependsOn="resource",
        ),
    ]
    visible = defaultdict(list)
    required = defaultdict(list)
    types = {}
    for key, action in enabled.items():
        for name, _, _, kind, req in action["fields"]:
            visible[name].append(key)
            required[name].append(req)
            typ = kind.rstrip("?") if isinstance(kind, str) else kind
            assert types.setdefault(name, typ) == typ, (name, types[name], typ)
    first = (
        "serverUuid",
        "serverId",
        "nodeId",
        "userId",
        "eggId",
        "scheduleId",
        "backupUuid",
        "directory",
        "copyDirectory",
        "root",
        "scope",
    )
    for name in sorted(
        visible,
        key=lambda n: (
            first.index(n) if n in first else len(first) + int(not all(required[n]))
        ),
    ):
        kind = types[name]
        f = {"name": name, "label": title(name), "showIf": {"operation": visible[name]}}
        if name == "file":
            f["label"] = "Archive file"
        if all(required[name]):
            f["required"] = True
        if name in HELP:
            f["description"] = HELP[name]
        if isinstance(kind, list):
            f.update(
                type="select",
                runtimeExpression=False,
                options=[{"value": x, "label": title(x)} for x in kind],
            )
        elif kind in ("array", "object"):
            f.update(type="code", language="json", jsonTemplate=True, expression=True)
        elif kind == "boolean":
            f.update(type="boolean", widget="checkbox")
        elif kind == "integer":
            f.update(type="number", expression=name != "pages")
            if name in ("page", "pages", "perPage"):
                f["default"] = 25 if name == "perPage" else 1
        else:
            f.update(type="text" if kind == "text" else "string", expression=True)
        fields.append(f)
    for key, v in enabled.items():
        if v["confirm"]:
            fields.append(
                {
                    "name": "confirm_" + key.replace(".", "_"),
                    "label": "Confirm: "
                    + title(v["resource"])
                    + " · "
                    + v["label"]
                    + " per item",
                    "type": "boolean",
                    "runtimeExpression": False,
                    "confirmationFor": "operation",
                    "showIf": {"operation": [key]},
                }
            )
    fields.extend(
        [
            {
                "name": "keepPage",
                "label": "Keep pagination metadata",
                "type": "boolean",
                "runtimeExpression": False,
                "showIf": {"operation": sorted(PAGING[api])},
            },
            {
                "name": "useRawData",
                "label": "Raw data (full response)",
                "type": "boolean",
                "runtimeExpression": False,
                "default": False,
                "showIf": {"operation": [k for k, v in enabled.items() if v["raw"]]},
            },
        ]
    )
    result = {"fields": fields, "lookups": pickers(api)}
    if api == "application":
        result["uploadFormats"] = ["form-data"]
    else:
        result["pagedReads"] = True
    return result


def generate():
    assert sha256(Path("contracts.jsonl").read_bytes()).hexdigest() == PIN
    manifest = """# Generated by catalog.py
id = "pelican"
version = "0.4.0"
protocol = "0.3.0"
icon = "plugin:pelican"
hosts = []
hosts_from_credentials = true
tenant_hosts = true
kinds = ["pelican.application", "pelican.client"]

[icons]
pelican = "icons/pelican.svg"
"""
    docs = """# Panel 1.0.1 operation matrix

See [setup and safety requirements](README.md). **Selectable** and **Confirm**
are implemented in the preview. All other rows are blocked before dispatch.
The fixture ID is the API section and action together. Permission hints are
starting points for scoped keys; panel roles, server membership and the specific
payload can impose further checks. Status codes come from the reference export.
The [live test](live.py) covers a subset; the remaining rows have fixture evidence only.
"""
    for api in APIS:
        actions = dict(catalog(api))
        for key, v in actions.items():
            v["raw"] = (
                v["method"] == "GET"
                and key != "mount.listServers"
                and (
                    v["resource"]
                    in ("role", "allocation", "mount", "permission", "backup", "node")
                    or key
                    in (
                        "server.getResources",
                        "webhook.listTypes",
                        "webhook.listEvents",
                    )
                )
            )
        schema = form(api, actions)
        text = compact(schema)
        print(
            api,
            len(actions) - len(BLOCKED[api]),
            "actions,",
            len(text.encode()),
            "form bytes,",
            len(schema["lookups"]),
            "lookups",
        )
        assert len(text.encode()) <= 32768 and len(schema["lookups"]) <= 16
        yield f"src/{api}.json", text
        docs += f"\n## {api.title()} · {len(actions)} routes\n\nAction | Request | Permission | Success | Preview | Upstream ID\n---|---|---|---|---|---\n"
        rows = []
        for key, v in actions.items():
            state = v["blocked"] or ("Confirm" if v["confirm"] else "Selectable")
            docs += f"`{key}` | `{v['method']} /api/{api}{v['path'].rstrip('/')}` | {v['permission']} | {', '.join(v['success'])} | {state} | `{v['upstream']}`\n"
            if not v["blocked"]:
                rows.append(
                    key
                    + "\t"
                    + compact(
                        {
                            k: v[k]
                            for k in (
                                "resource",
                                "method",
                                "path",
                                "confirm",
                                "paged",
                                "fields",
                                "raw",
                            )
                        }
                    )
                )
        yield f"src/{api}.routes", "\n".join(rows) + "\n"
        requires = ["http", "expressions", "dependent-choices"] + (
            ["binary-upload", "binary-upload-form-data"]
            if api == "application"
            else ["batch", "paged-reads"]
        )
        requires.extend("choices:" + name for name in schema["lookups"])
        test = "nodes" if api == "application" else "account"
        manifest += f'''
[[credential_types]]
id = "{api}"
label = "Pelican {api.title()} API"
expose = true
service_url = {{ label = "Pelican Panel URL", path = true, placeholder = "https://panel.example.org", description = "Include any proxy prefix. Omit /api, /application, /client and /docs. The plugin adds /api/{api} automatically." }}
fields = [{{ name = "api_key", label = "{api.title()} API key", secret = true, description = "Enter the scoped key without the Bearer prefix." }}]
auth = {{ kind = "bearer", token = "api_key" }}
test_path = "/api/{api}/{test}"

[[credential_bindings]]
type = "{api}"
kinds = ["pelican.{api}"]
required = true

[execution."pelican.{api}"]
automatic_retry = false
requires = {compact(requires)}
'''
    yield "manifest.toml", manifest
    yield "OPERATIONS.md", docs


if __name__ == "__main__":
    for name, text in generate():
        p = Path(name)
        if "--write" in sys.argv:
            p.parent.mkdir(exist_ok=True)
            p.write_text(text)
        elif p.read_text() != text:
            sys.exit("Stale " + name + "; review and run python3 catalog.py --write")
