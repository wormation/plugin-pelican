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
from extract import extract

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
        inside("php", "-r", BOOT + INIT)
        lab.Host = Local
        assert call("client", "account.get")[0]["username"] == "fixture"
        assert call("client", "server.list") == []
        assert call("client", "permission.list")[0]["permissions"]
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
        call(
            "application",
            "egg.deleteByUuid",
            eggUuid=egg["uuid"],
            confirm="egg.deleteByUuid",
        )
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
        call(
            "application",
            "allocation.delete",
            nodeId=node_id,
            allocationId=str(allocation["id"]),
            confirm="allocation.delete",
        )
        call("application", "node.delete", nodeId=node_id, confirm="node.delete")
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
        assert call("application", "webhook.listEvents", scope="server")[0]["event"]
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
