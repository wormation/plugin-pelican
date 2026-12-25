# /// script
# requires-python = ">=3.11"
# dependencies = ["wasmtime==45.0.0"]
# ///
"""Replay WASM requests against a disposable, offline Pelican Panel 1.0.1."""

import json
import secrets
import subprocess
import tomllib
from pathlib import Path

import plugin_lab as lab
from cases import fixture
from catalog import catalog
from extract import extract
from responses import RESPONSES

IMAGE = "ghcr.io/pelican/panel@sha256:b23be40dc1c0f145c1d63d05003fe66607279d18a7881fe88df31ad6cb14f8fa"
BOOT = r"""
require "vendor/autoload.php";
$app=require "bootstrap/app.php";
$app->make(Illuminate\Contracts\Console\Kernel::class)->bootstrap();
"""
INIT = r"""
$user=App\Models\User::create(["username"=>"fixture","external_id"=>"panel-7","email"=>"fixture@example.org","password"=>bcrypt(Illuminate\Support\Str::random())]);
$user->assignRole(App\Models\Role::getRootAdmin());
foreach (["application"=>App\Models\ApiKey::TYPE_APPLICATION,"client"=>App\Models\ApiKey::TYPE_ACCOUNT] as $api=>$type) {
    $key=app(App\Services\Api\KeyCreationService::class)->setKeyType($type)->handle([
        "user_id"=>$user->id,"memo"=>"Local test","allowed_ips"=>[],
        "permissions"=>array_fill_keys(App\Models\ApiKey::getPermissionList(),3)]);
    file_put_contents("/tmp/".$api,$key->identifier.$key->token);
}
"""
# Seed database-backed Client resources in the isolated container only.
# Avoid the normal server provisioning service, which would contact Wings.
SERVER = r"""
[$eggId,$allocationId]=json_decode(stream_get_contents(STDIN),true);
$allocation=App\Models\Allocation::findOrFail($allocationId);
$uuid=(string) Illuminate\Support\Str::uuid();
$server=App\Models\Server::create([
    'owner_id'=>App\Models\User::firstOrFail()->id, 'node_id'=>$allocation->node_id,
    'allocation_id'=>$allocationId, 'egg_id'=>$eggId, 'uuid'=>$uuid,
    'uuid_short'=>substr($uuid,0,8), 'name'=>'Fixture', 'description'=>'Local',
    'status'=>null, 'skip_scripts'=>false, 'memory'=>512, 'swap'=>0, 'disk'=>512,
    'io'=>500, 'cpu'=>0, 'startup'=>'echo fixture', 'image'=>'example.org/demo:latest',
]);
$allocation->server_id=$server->id;
$allocation->saveOrFail();
$variable=App\Models\EggVariable::create(['egg_id'=>$eggId, 'name'=>'Greeting',
    'env_variable'=>'MOTD', 'default_value'=>'fixture', 'description'=>'Welcome',
    'user_viewable'=>true, 'user_editable'=>true, 'rules'=>['required','string']]);
App\Models\ServerVariable::create(['server_id'=>$server->id, 'variable_id'=>$variable->id,
    'variable_value'=>'overridden']);
$schedule=App\Models\Schedule::create(['server_id'=>$server->id,'name'=>'Nightly','is_active'=>false]);
App\Models\Task::create(['schedule_id'=>$schedule->id,'sequence_id'=>1,
    'action'=>'command','payload'=>'fixture','time_offset'=>0]);
$host=App\Models\BackupHost::firstOrCreate(['name'=>'Fixture'],['schema'=>'local']);
App\Models\Backup::create(['server_id'=>$server->id,'backup_host_id'=>$host->id,
    'uuid'=>(string) Illuminate\Support\Str::uuid(), 'name'=>'Snapshot',
    'is_successful'=>true, 'completed_at'=>now(), 'ignored_files'=>[]]);
echo $uuid;
"""
REQUEST = r"""
$input=json_decode(stream_get_contents(STDIN),true,flags:JSON_THROW_ON_ERROR);
$url=parse_url($input["url"]);
$path=substr($url["path"],strlen("/proxy"));
$api=explode("/",$path)[2];
$request=Illuminate\Http\Request::create($path.(isset($url["query"])?"?".$url["query"]:""),$input["method"],[],[],[],[
    "HTTP_HOST"=>"panel.example.org","HTTPS"=>"on","HTTP_ACCEPT"=>"application/json",
    "CONTENT_TYPE"=>array_column($input["headers"],1,0)["content-type"]??"",
    "HTTP_AUTHORIZATION"=>"Bearer ".file_get_contents("/tmp/".$api)
],$input["body"]);
$response=$app->make(Illuminate\Contracts\Http\Kernel::class)->handle($request);
$error=$response->exception??null;
$body=$response->getContent();
if ($body===false) {
    ob_start();
    $response->sendContent();
    $body=ob_get_clean();
}
echo json_encode(["status"=>$response->getStatusCode(),"body"=>$body,
    "exception"=>$error ? get_class($error)." ".basename($error->getFile()).":".$error->getLine() : ""],JSON_THROW_ON_ERROR);
"""


def check_responses(surface, doc, plugin, descriptors, manifest):
    """Compare envelopes with the fresh export and simulate every documented error."""
    configs = {
        row["key"]: row["config"]
        for row in map(json.loads, Path("wire.jsonl").read_text().splitlines())
        if row["api"] == surface
    }
    original = lab.Host

    class ErrorHost(original):
        # Only the response is under test here. installed.py tests multipart framing.
        def error_reply(self, *_):
            return lab.record(
                status=self.case["status"],
                headers=[],
                body=b'{"errors":[{"detail":"canary"}]}',
            )

        _answer = upload = error_reply

    count = 0
    try:
        lab.Host = ErrorHost
        for key, action in catalog(surface):
            if action["blocked"]:
                continue
            responses = doc["paths"][action["path"]][action["method"].lower()][
                "responses"
            ]
            status, body, _ = RESPONSES[surface, key]
            content = responses[str(status)].get("content", {})
            props = (
                content.get("application/json", {})
                .get("schema", {})
                .get("properties", {})
            )
            if props:
                # Scramble misstates some attribute types (e.g. node and mount).
                # Check the documented envelope; test actual attributes separately.
                assert props.keys() == body.keys(), key
                if "meta" in props:
                    assert props["meta"]["properties"].keys() == body["meta"].keys(), (
                        key
                    )
                fields, example = props, body
                if "data" in props:
                    fields, example = (
                        props["data"]["items"].get("properties", {}),
                        body["data"][0],
                    )
                if kind := fields.get("object", {}).get("const"):
                    assert example["object"] == kind, key
            for code in responses:
                if code.startswith("2"):
                    continue
                item = (
                    {"binary": {"id": "fixture"}} if key == "plugin.importFile" else {}
                )
                case = fixture(
                    surface,
                    key,
                    configs[key],
                    inputs={"main": [item]},
                    status=int(code),
                )
                _, result = lab.execute(
                    plugin, descriptors[case["kind"]], case, manifest
                )
                assert f"HTTP {code}." in result["error"][
                    "message"
                ] and "canary" not in str(result), (key, code)
                count += 1
    finally:
        lab.Host = original
    print(
        surface,
        len(configs),
        "success contracts checked;",
        count,
        "error responses simulated",
    )


def run():
    plugin = lab.Plugin(Path("plugin.wasm"))
    descriptors = {r["kind"]: r for r in plugin.descriptors()}
    manifest = tomllib.loads(Path("manifest.toml").read_text())
    cid = subprocess.check_output(
        [
            "docker",
            "run",
            "--rm",
            "-d",
            "--network",
            "none",
            "--entrypoint",
            "tail",
            "-e",
            "APP_ENV=testing",
            "-e",
            "APP_URL=https://panel.example.org",
            "-e",
            "DB_CONNECTION=sqlite",
            "-e",
            "DB_DATABASE=testing.sqlite",
            "-e",
            "CACHE_STORE=array",
            "-e",
            "SESSION_DRIVER=array",
            "-e",
            "QUEUE_CONNECTION=sync",
            "-e",
            "MAIL_MAILER=array",
            "-e",
            "APP_KEY=" + secrets.token_hex(16),
            IMAGE,
            "-f",
            "/dev/null",
        ],
        text=True,
    ).strip()

    def inside(*cmd, data=None):
        return subprocess.check_output(
            ["docker", "exec", "-i", cid, *cmd],
            text=True,
            input=data,
            stderr=subprocess.PIPE,
        )

    class Local(lab.Host):
        def _answer(self, sent, request, maximum):
            assert sent["url"].startswith("https://panel.example.org/proxy/api/")
            result = json.loads(
                inside("php", "-r", BOOT + REQUEST, data=json.dumps(sent))
            )
            print(self.case["name"], result["status"], result["exception"], flush=True)
            return lab.record(
                status=result["status"], headers=[], body=result["body"].encode()
            )

    def call(api, op, **config):
        case = fixture(api, op, config, inputs={"main": [{}]})
        _, out = lab.execute(plugin, descriptors[case["kind"]], case, manifest)
        assert "error" not in out, out.get("error")
        return out["output"].get("main", [])

    original = lab.Host
    try:
        inside("touch", "database/testing.sqlite")
        inside("php", "artisan", "migrate", "--force", "--seed")
        reference = list(
            map(json.loads, Path("contracts.jsonl").read_text().splitlines())
        )
        for surface in ("application", "client"):
            source = inside(
                "php", "artisan", "scramble:export", "--api=" + surface, "--stdout"
            )
            doc = json.loads(source)
            assert list(extract(surface, doc)) == [
                row for row in reference if row["api"] == surface
            ], surface
            print(surface, "matches migrated Panel export")
            check_responses(surface, doc, plugin, descriptors, manifest)
        inside("php", "-r", BOOT + INIT)
        lab.Host = Local
        assert call("client", "account.get")[0]["username"] == "fixture"
        assert call("client", "server.list") == []
        permissions = call("client", "permission.list", useRawData=True)[0]["body"]
        assert permissions["attributes"]["permissions"]
        assert call("client", "permission.list") == [
            {"permission": name} for name in permissions["attributes"]["permissions"]
        ]
        assert call("client", "apiKey.list")[0]["identifier"]
        assert call("application", "node.list") == []
        egg = {
            "meta": {"version": "PLCN_v3"},
            "uuid": "038c2341-25e8-4532-a1a6-927f8d3ae66a",
            "name": "Preview",
            "author": "owner@example.org",
            "docker_images": {"Demo": "example.org/demo:latest"},
            "startup_commands": {"Demo": "echo test"},
            "variables": [],
            "config": {"files": "{}", "logs": "{}", "startup": "{}", "stop": "stop"},
            "scripts": {
                "installation": {
                    "script": "echo test",
                    "entrypoint": "sh",
                    "container": "example.org/demo:latest",
                }
            },
        }
        created = call(
            "application",
            "egg.import",
            eggContent=json.dumps(egg),
            confirm="egg.import",
        )[0]
        egg_id = str(created["id"])
        assert call("application", "egg.get", eggId=egg_id)[0]["uuid"] == egg["uuid"]
        assert call("application", "egg.list")
        contents = call("application", "egg.export", eggId=egg_id, format="yaml")[0][
            "value"
        ]
        assert egg["uuid"] in contents
        assert (
            call("application", "egg.export", eggId=egg_id, format="json")[0]["uuid"]
            == egg["uuid"]
        )
        updated = call(
            "application", "egg.import", eggContent=contents, confirm="egg.import"
        )[0]
        assert updated["id"] == created["id"]
        node = call(
            "application",
            "node.create",
            name="Local",
            fqdn="games.example.org",
            scheme="https",
            memory=2048,
            memory_overallocate=0,
            disk=20480,
            disk_overallocate=0,
            cpu=200,
            cpu_overallocate=0,
            daemon_sftp=2022,
            daemon_listen=8080,
            daemon_connect=8080,
        )[0]
        node_id = str(node["id"])
        assert call("application", "node.get", nodeId=node_id)[0]["name"] == "Local"
        listed = call("application", "node.list")
        raw = call("application", "node.list", useRawData=True)[0]["body"]
        assert listed == [raw["data"][0]["attributes"]]
        assert listed[0]["id"] == node["id"] and listed[0]["name"] == "Local"
        assert call("application", "node.list", keepPage=True) == [raw]
        assert call("application", "node.listDeployable", memory=100, disk=100)
        call(
            "application",
            "allocation.create",
            nodeId=node_id,
            ip="192.0.2.1",
            ports=["25565"],
        )
        allocation = call(
            "application", "allocation.list", nodeId=node_id, onlyFree=True
        )[0]
        assert int(allocation["port"]) == 25565
        server = inside(
            "php",
            "-r",
            BOOT + SERVER,
            data=json.dumps([created["id"], allocation["id"]]),
        )
        detail = call("client", "server.get", serverUuid=server)[0]
        assert "*" in detail["user_permissions"]
        assert detail["allocations"][0]["id"] == allocation["id"]
        assert not {"variables", "invocation", "relationships"} & detail.keys()
        assert call("client", "server.list")[0]["allocations"] == detail["allocations"]
        backup = call("client", "backup.list", serverUuid=server)[0]
        assert backup["name"] == "Snapshot" and backup["backup_count"] == 1
        page = call("client", "backup.list", serverUuid=server, keepPage=True)[0]
        assert page["meta"]["backup_count"] == 1
        assert backup == {**page["data"][0]["attributes"], "backup_count": 1}
        variable = call("client", "startup.listVariables", serverUuid=server)[0]
        assert variable["docker_images"] == egg["docker_images"]
        assert (
            not {
                "default_value",
                "server_value",
                "startup_command",
                "raw_startup_command",
            }
            & variable.keys()
        )
        schedule = call("client", "schedule.list", serverUuid=server)[0]
        assert (
            schedule["tasks"][0]["action"] == "command"
            and "payload" not in schedule["tasks"][0]
        )
        assert call(
            "client", "schedule.get", serverUuid=server, scheduleId=str(schedule["id"])
        ) == [schedule]
        inside(
            "php",
            "-r",
            BOOT
            + r"""
            $server=App\Models\Server::where('uuid',trim(stream_get_contents(STDIN)))->firstOrFail();
            $server->allocations()->update(['server_id'=>null]);
            App\Models\Server::whereKey($server->id)->delete();
        """,
            data=server,
        )
        call(
            "application",
            "egg.deleteByUuid",
            eggUuid=egg["uuid"],
            confirm="egg.deleteByUuid",
        )
        call(
            "application",
            "allocation.delete",
            nodeId=node_id,
            allocationId=str(allocation["id"]),
            confirm="allocation.delete",
        )
        assert call(
            "application", "node.delete", nodeId=node_id, confirm="node.delete"
        ) == [{"success": True, "status": 204}]
        assert call("application", "node.list") == []
        user = call("application", "user.list")[0]
        assert user["username"] == "fixture" and user["external_id"] == "panel-7"
        assert (
            call(
                "application",
                "user.getByExternalId",
                userExternalId=user["external_id"],
            )[0]["id"]
            == user["id"]
        )
        assert call("application", "role.list")
        assert call("application", "webhook.listTypes")[0]["id"]
        event = call("application", "webhook.listEvents", scope="server")[0]
        assert event["event"] and event["scope"] == "server"
        assert call("client", "sshKey.list") == []
        assert call("application", "host.list") == []
        assert call("application", "mount.list") == []
        assert call("application", "server.list") == []
        role = call(
            "application", "role.create", name="ReadOnly", confirm="role.create"
        )[0]
        assert (
            call("application", "role.get", roleId=str(role["id"]))[0]["name"]
            == "ReadOnly"
        )
        # Test deletion independently of the guard assigned to API-created roles.
        web_id = inside(
            "php",
            "-r",
            BOOT + r'echo App\Models\Role::findOrCreate("Disposable","web")->id;',
        )
        call("application", "role.delete", roleId=web_id, confirm="role.delete")
        assert (
            call(
                "application",
                "role.update",
                roleId=str(role["id"]),
                name="Renamed",
                confirm="role.update",
            )[0]["name"]
            == "Renamed"
        )
        guard = inside(
            "php",
            "-r",
            BOOT
            + r'echo App\Models\Role::where("name","Renamed")->value("guard_name");',
        )
        print("API-created role guard:", guard)
        try:
            call(
                "application",
                "role.delete",
                roleId=str(role["id"]),
                confirm="role.delete",
            )
        except AssertionError as error:
            if guard != "sanctum" or "HTTP 500" not in str(error):
                raise
            print(
                "Panel 1.0.1: deleting the API-created sanctum role returned HTTP 500; no replay"
            )
    finally:
        lab.Host = original
        subprocess.run(
            ["docker", "rm", "-f", cid], check=True, stdout=subprocess.DEVNULL
        )


if __name__ == "__main__":
    run()
