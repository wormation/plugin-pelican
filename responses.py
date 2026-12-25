"""Reviewed Panel 1.0.1 success examples, shared by component and worker tests.

Each operation is named explicitly. Reuse an example only when the controller
uses the same serializer. Expected items are independent of guest code.
"""

RESPONSES = {}
PAGE = {
    "total": 1,
    "count": 1,
    "per_page": 25,
    "current_page": 1,
    "total_pages": 1,
    "links": {},
}
UUID = "10d7ae03-8fe1-4bdb-93a4-f822c9639c3d"


def register(api, keys, status, body, items):
    for key in keys.split():
        assert (api, key) not in RESPONSES
        RESPONSES[api, key] = (status, body, items)


def record(kind, fields):
    return {"object": kind, "attributes": fields}


def collection(kind, fields):
    return {"object": "list", "data": [record(kind, fields)]}


def resource(
    api,
    kind,
    fields,
    *,
    one="",
    many="",
    paged="",
    created="",
    linked="",
    expected=None,
    meta=None,
):
    items = [fields if expected is None else expected]
    row = record(kind, fields)
    if meta:
        row["meta"] = meta
    page = collection(kind, fields)
    register(api, one, 200, row, items)
    register(api, many, 200, page, items)
    register(api, paged, 200, {**page, "meta": {"pagination": PAGE}}, items)
    register(api, created, 201, row, items)
    register(
        api,
        linked,
        201,
        {
            **row,
            "meta": {"resource": "https://panel.example.org/api/application/example/7"},
        },
        items,
    )


APP, CLIENT = "application", "client"
resource(
    APP,
    "node",
    {
        "id": 7,
        "name": "North",
        "allocated_resources": {"memory": 1024, "cpu": 50, "disk": 100},
    },
    one="node.get node.update",
    many="node.listDeployable mount.listNodes",
    paged="node.list",
    linked="node.create",
)
resource(
    APP,
    "allocation",
    {"id": 7, "ip": "192.0.2.1", "port": 25565, "assigned": False},
    paged="allocation.list",
)
resource(
    APP,
    "server",
    {
        "id": 7,
        "uuid": UUID,
        "limits": {"cpu": 50},
        "container": {
            "image": "example:1",
            "startup_command": "omit",
            "environment": {"MOTD": "omit"},
        },
    },
    expected={
        "id": 7,
        "uuid": UUID,
        "limits": {"cpu": 50},
        "container": {"image": "example:1"},
    },
    one="server.get server.getByExternalId server.updateDetails server.updateBuild server.updateStartup",
    created="server.create",
    paged="server.list",
    many="mount.listServers",
)
resource(
    APP,
    "user",
    {"id": 7, "username": "player", "external_id": "test", "2fa_enabled": False},
    one="user.get user.getByExternalId user.update user.assignRoles user.removeRoles",
    paged="user.list",
    linked="user.create",
)
resource(
    APP,
    "role",
    {"id": 7, "name": "Reader"},
    one="role.get role.update",
    paged="role.list",
    linked="role.create",
)
resource(
    APP,
    "egg",
    {
        "id": 7,
        "uuid": UUID,
        "name": "Demo",
        "config": {"stop": "stop"},
        "script": {"entry": "sh"},
    },
    one="egg.get",
    many="egg.list mount.listEggs",
    created="egg.import",
)
resource(
    APP,
    "server_database",
    {"id": 7, "server": 1, "database": "s1_game", "host": 4},
    one="database.get",
    many="database.list",
    linked="database.create",
)
resource(
    APP,
    "database_host",
    {"id": 7, "name": "Primary", "port": 3306},
    one="host.get host.update",
    paged="host.list",
    linked="host.create",
)
resource(
    APP,
    "mount",
    {"id": 7, "name": "Maps", "read_only": True},
    one="mount.get mount.update mount.addEggs mount.addNodes mount.addServers",
    paged="mount.list",
    linked="mount.create",
)
resource(
    APP,
    "plugin",
    {"id": "demo", "name": "Demo", "meta": {"data": [1, 2]}},
    one="plugin.get plugin.install plugin.uninstall plugin.update plugin.enable plugin.disable",
    paged="plugin.list",
)
resource(
    APP,
    "webhook",
    {
        "id": 7,
        "type": "regular",
        "events": ["server:created"],
        "endpoint": "omit",
        "headers": {},
        "payload": "omit",
    },
    expected={"id": 7, "type": "regular", "events": ["server:created"]},
    linked="webhook.create",
)
register(
    APP,
    "webhook.listTypes",
    200,
    {"data": [{"id": "regular", "label": "Regular", "has_preview": False}]},
    [{"id": "regular", "label": "Regular", "has_preview": False}],
)
register(
    APP,
    "webhook.listEvents",
    200,
    {
        "data": [{"event": "server:created", "label": "Created"}],
        "meta": {"scope": "global"},
    },
    [{"event": "server:created", "label": "Created", "scope": "global"}],
)
register(APP, "egg.export", 200, "name: Demo\n", [{"value": "name: Demo\n"}])
register(
    APP,
    "plugin.importFile plugin.importUrl",
    201,
    None,
    [{"success": True, "status": 201}],
)
register(
    APP,
    """node.delete allocation.create allocation.delete server.delete server.forceDelete
    server.suspend server.unsuspend server.reinstall server.transfer server.cancelTransfer
    user.delete role.delete egg.delete egg.deleteByUuid database.delete database.resetPassword
    host.delete mount.delete mount.removeEgg mount.removeNode mount.removeServer webhook.delete""",
    204,
    None,
    [{"success": True, "status": 204}],
)

resource(
    CLIENT,
    "user",
    {"uuid": UUID, "username": "player", "root_admin": False, "2fa_enabled": True},
    one="account.get",
)
resource(
    CLIENT,
    "activity_log",
    {"id": "log-7", "event": "server:power", "properties": {"command": "omit"}},
    expected={"id": "log-7", "event": "server:power"},
    paged="account.activity server.activity",
)
allocation = {"id": 7, "port": 25565, "ip": "192.0.2.1", "is_default": True}
server = {
    "internal_id": 7,
    "uuid": UUID,
    "server_owner": False,
    "invocation": "omit",
    "relationships": {
        "allocations": collection("allocation", allocation),
        "variables": collection("egg_variable", {"server_value": "omit"}),
    },
}
server_item = {
    "internal_id": 7,
    "uuid": UUID,
    "server_owner": False,
    "allocations": [allocation],
}
resource(CLIENT, "server", server, expected=server_item, paged="server.list")
resource(
    CLIENT,
    "server",
    server,
    one="server.get",
    meta={"is_server_owner": False, "user_permissions": ["control.start"]},
    expected={**server_item, "user_permissions": ["control.start"]},
)
resource(
    CLIENT,
    "stats",
    {
        "current_state": "running",
        "is_suspended": False,
        "resources": {"cpu_absolute": 7.5, "uptime": 101},
    },
    one="server.getResources",
)
backup = {"uuid": UUID, "name": "First", "is_successful": True, "bytes": 4096}
resource(
    CLIENT,
    "backup",
    backup,
    one="backup.create backup.get backup.rename backup.toggleLock",
)
register(
    CLIENT,
    "backup.list",
    200,
    {**collection("backup", backup), "meta": {"pagination": PAGE, "backup_count": 1}},
    [{**backup, "backup_count": 1}],
)
resource(
    CLIENT,
    "file_object",
    {"name": "game.zip", "is_file": True, "size": 42, "mimetype": "application/zip"},
    one="file.compress",
    many="file.list",
)
register(CLIENT, "file.readText", 200, "one\ntwo\n", [{"value": "one\ntwo\n"}])
task = {"id": 7, "action": "command", "time_offset": 0}
resource(
    CLIENT,
    "schedule_task",
    {**task, "payload": "omit"},
    expected=task,
    one="task.create task.update",
)
schedule = {"id": 7, "name": "Nightly", "cron": {"minute": "0", "hour": "1"}}
resource(
    CLIENT,
    "server_schedule",
    {
        **schedule,
        "relationships": {
            "tasks": collection("schedule_task", {**task, "payload": "omit"})
        },
    },
    expected={**schedule, "tasks": [task]},
    one="schedule.get schedule.create schedule.update",
    many="schedule.list",
)
resource(
    CLIENT,
    "allocation",
    allocation,
    one="allocation.create allocation.updateNotes allocation.setPrimary",
    many="allocation.list",
)
resource(
    CLIENT,
    "server_database",
    {"id": 7, "name": "s1_game", "host": {"address": "db.example.org", "port": 3306}},
    many="database.list",
)
resource(
    CLIENT,
    "server_subuser",
    {"uuid": UUID, "username": "player", "permissions": ["control.start"]},
    one="subuser.create subuser.get subuser.update",
    many="subuser.list",
)
register(
    CLIENT,
    "permission.list",
    200,
    record("system_permissions", {"permissions": ["control.start", "control.stop"]}),
    [{"permission": "control.start"}, {"permission": "control.stop"}],
)
variable = {"name": "Greeting", "env_variable": "MOTD", "is_editable": True}
variable_wire = {**variable, "server_value": "omit", "default_value": "omit"}
commands = {"startup_command": "omit", "raw_startup_command": "omit"}
resource(
    CLIENT,
    "egg_variable",
    variable_wire,
    one="startup.updateVariable",
    expected=variable,
    meta=commands,
)
register(
    CLIENT,
    "startup.listVariables",
    200,
    {
        **collection("egg_variable", variable_wire),
        "meta": {**commands, "docker_images": {"Demo": "example.org/demo:latest"}},
    },
    [{**variable, "docker_images": {"Demo": "example.org/demo:latest"}}],
)
resource(
    CLIENT,
    "api_key",
    {"identifier": "fixture", "description": None, "allowed_ips": []},
    many="apiKey.list",
)
resource(
    CLIENT,
    "ssh_key",
    {
        "name": "Laptop",
        "fingerprint": "SHA256:fixture",
        "public_key": "ssh-ed25519 example",
    },
    many="sshKey.list",
    one="sshKey.create",
)
register(
    CLIENT,
    "schedule.execute settings.reinstall",
    202,
    [],
    [{"accepted": True, "status": 202, "body": []}],
)
register(
    CLIENT,
    """server.power server.sendCommand backup.delete backup.restore file.rename file.copy file.writeText
    file.decompress file.delete file.createFolder file.changeMode file.pull schedule.delete task.delete
    allocation.delete database.delete subuser.delete settings.rename settings.setDescription settings.setDockerImage
    apiKey.delete sshKey.delete""",
    204,
    None,
    [{"success": True, "status": 204}],
)
