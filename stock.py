"""Verify credential routing with an unmodified worker on an isolated Docker network."""

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import urllib.request
from contextlib import ExitStack
from pathlib import Path

from fixture_tls import NODE, certs

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("bundle", type=Path)
parser.add_argument("--host", type=Path, default=Path("../../wormation"))
args = parser.parse_args()
root = args.host.resolve()
sys.path.insert(0, str(root / "crates/plugin-host/fixtures"))
import cutover
import forms
import integration as api

WORKER = "ghcr.io/wormation/wormation-worker@sha256:d6074f6430f70f7e43c1e2aaf3915f578e362cda7ac59ae60d45769463cd1695"
ENDPOINT = """
const fs=require('node:fs'), https=require('node:https');
const accounts=JSON.parse(fs.readFileSync('/fixture/accounts.json'));
https.createServer({key:fs.readFileSync('/fixture/key'),cert:fs.readFileSync('/fixture/cert')},(req,res)=>{
    const url=new URL(req.url,'https://'+req.headers.host);
    const index=accounts.findIndex(([root,key,api,rotated])=>url.href.startsWith(root+'/api/'+api) &&
        [key,rotated].some(token=>req.headers.authorization==='Bearer '+token));
    if(index<0 || req.method!=='GET'){console.log('denied');res.writeHead(403).end();return}
    const path=url.href.slice(accounts[index][0].length).split('?')[0];
    const rotated=req.headers.authorization==='Bearer '+accounts[index][3];
    if(!url.search && (path==='/api/application/nodes'||path==='/api/client/account')){
        console.log(index,rotated?'rotated':'test');res.end('{}');return
    }
    if(path==='/api/application/nodes/99'){
        console.log(index,'redirect');
        res.writeHead(302,{Location:'/outside'}).end();return
    }
    if(!['/api/application/nodes','/api/client'].includes(path)||
        url.searchParams.get('per_page')!=='25'){console.log('invalid');res.writeHead(400).end();return}
    const page=Number(url.searchParams.get('page'));
    console.log(index,page);
    res.setHeader('content-type','application/json');
    const data=Array.from({length:page===1?25:1},(_,i)=>{
        const id=(page-1)*25+i+1;
        return {object:'server',attributes:{id,name:'Game '+id,identifier:'abc'+id,
            uuid:'10d7ae03-8fe1-4bdb-93a4-'+String(id).padStart(12,'0')}};
    });
    res.end(JSON.stringify({data,meta:{pagination:{current_page:page,total_pages:2}}}));
}).listen(443);
"""


def docker(*args, env=None):
    return cutover.cmd("docker", *args, env=env, text=True).strip()


def check(call, endpoint, ip, accounts):
    plugin = api.install(call, args.bundle)
    recipes = plugin["credentialRequests"]
    assert len(recipes) == len(plugin["kinds"]) == 2
    call(
        "PluginService/SetPluginActivation",
        package="pelican",
        version=plugin["version"],
        installation=plugin["installation"],
        enabled=True,
        acknowledgeUnsigned=True,
        approvedTypes=[r["id"] for r in recipes],
        operations=[dict(o, approved=True) for o in plugin["operations"]],
    )
    flow = call("FlowService/CreateFlow", name="Stock transport")["flow"]["id"]

    def test():
        job = call("CredentialService/TestCredential", id=account)
        return call("CredentialService/WatchCredentialJob", jobId=job["jobId"])[-1][
            "job"
        ]

    token = call(
        "AuthService/IssueApiToken",
        name="Discovery",
        scopes=["flows:read", "credentials:read"],
    )["token"]
    for i, (base, key, surface, rotated) in enumerate(accounts):
        app = surface == "application"
        kind = next(k for k in plugin["kinds"] if f".pelican.{surface}@" in k)
        recipe = next(r for r in recipes if surface in r["label"].lower())
        resource = "node" if app else "server"
        config = {"resource": resource, "operation": resource + ".list"}
        described = forms.describe(call, token, kind, **config)
        assert "credential" in [f["name"] for f in described["configSchema"]["fields"]]
        account = call(
            "CredentialService/CreateCredential",
            type=recipe["id"],
            name=f"Route {i}",
            fields={"origin": base + ("/" if i in (0, 5) else ""), "api_key": key},
        )["credential"]["id"]
        if not i:
            assert test()["status"] != "succeeded" and not docker("logs", endpoint)
            call.sql(
                f"INSERT INTO tenant_network_allowlist(tenant_id,cidr,description,enabled) SELECT tenant_id,'{ip}/32','fixture',true FROM credentials WHERE id='{account}'"
            )
        status = test()
        assert status["status"] == "succeeded", status.get("message", "TLS test failed")
        lookup = {
            "kind": kind,
            "flowId": flow,
            "credentialId": account,
            "field": "nodeId" if app else "serverUuid",
        }
        first = call("PluginService/LookupPluginChoices", **lookup)
        second = call(
            "PluginService/LookupPluginChoices",
            **lookup,
            continuation=first["continuation"],
        )
        assert [r["choices"][0]["label"] for r in (first, second)] == [
            "Game 1",
            "Game 26",
        ]
        result = api.run(
            call,
            kind,
            {
                "credential": account,
                **config,
                "pages": 2,
                "baseUrl": "https://unused.example.org",
            },
            [{}],
        )
        assert result["status"] == "succeeded", result.get("error")
        assert [r["attributes"]["id"] for r in json.loads(result["itemsJson"])] == list(
            range(1, 26 if app else 27)
        )
        assert key not in json.dumps([status, first, second, result])
        if app:
            redirected = api.run(
                call,
                kind,
                {
                    "credential": account,
                    "resource": "node",
                    "operation": "node.get",
                    "nodeId": "99",
                },
                [{}],
            )
            assert redirected["status"] == "failed"
        call(
            "CredentialService/UpdateCredential",
            id=account,
            fields={"api_key": rotated},
        )
        assert test()["status"] == "succeeded"
    call.sql("UPDATE tenant_network_allowlist SET enabled=false")
    assert test()["status"] != "succeeded"
    assert docker("logs", endpoint).splitlines() == [
        f"{i} {step}"
        for i, (_, _, surface, _) in enumerate(accounts)
        for step in (
            ["test", 1, 2, 1, "redirect", "rotated"]
            if surface == "application"
            else ["test", 1, 2, 1, 2, "rotated"]
        )
    ]
    print(
        "Stock TLS worker: private denial and revocation, redirects, three roots, six credentials, key rotation, picker and execution paging passed"
    )


with ExitStack() as cleanup:
    work = Path(
        cleanup.enter_context(tempfile.TemporaryDirectory(dir="target"))
    ).resolve()
    network = "pelican-test-" + secrets.token_hex(6)
    docker("network", "create", "--internal", network)
    cleanup.callback(docker, "network", "rm", network)
    cid, port = cleanup.enter_context(cutover.database())
    docker("network", "connect", "--alias", "database", network, cid)
    certs(work, "one.example.org", "two.example.org")
    accounts = [
        ("https://" + path, secrets.token_hex(24), surface, secrets.token_hex(24))
        for path in (
            "one.example.org/proxy",
            "one.example.org/team/pelican",
            "two.example.org",
        )
        for surface in ("application", "client")
    ]
    (work / "accounts.json").write_text(json.dumps(accounts))
    endpoint = docker(
        "run",
        "--rm",
        "-d",
        "--network",
        network,
        "--network-alias",
        "one.example.org",
        "--network-alias",
        "two.example.org",
        "-v",
        f"{work}:/fixture:ro",
        NODE,
        "node",
        "-e",
        ENDPOINT,
    )
    cleanup.callback(docker, "rm", "-f", endpoint)
    ip = docker(
        "inspect",
        "-f",
        "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
        endpoint,
    )
    private = work.parent / (work.name + ".key")
    cleanup.callback(private.unlink, missing_ok=True)
    public = cutover.cmd(
        root / "target/debug/wormation-worker",
        "credentials",
        "keygen",
        "--private-key-file",
        private,
        text=True,
    ).strip()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        listen = f"127.0.0.1:{sock.getsockname()[1]}"
    url = "http://" + listen
    db = f"postgres://postgres:{cutover.PASSWORD}@"
    server = cleanup.enter_context(
        cutover.process(
            api.SERVER,
            {
                "PATH": os.environ["PATH"],
                "HOME": str(work),
                "DATABASE_URL": db + f"127.0.0.1:{port}/postgres",
                "WORMATION_LISTEN": listen,
                "WORMATION_PUBLIC_BASE_URL": url,
                "WORMATION_CREDENTIALS_PUBLIC_KEY": public,
                "WORMATION_BOOTSTRAP_ADMIN_EMAIL": cutover.EMAIL,
                "WORMATION_BOOTSTRAP_ADMIN_PASSWORD": cutover.PASSWORD,
            },
            work,
        )
    )
    cutover.ready(
        lambda: urllib.request.urlopen(url + "/healthz", timeout=1).status == 200,
        server,
    )
    worker = docker(
        "run",
        "--rm",
        "-d",
        "--network",
        network,
        "-e",
        "DATABASE_URL",
        "-e",
        "WORMATION_CREDENTIALS_PRIVATE_KEY",
        "-e",
        "SSL_CERT_FILE=/ca.pem",
        "-v",
        f"{work}/ca.pem:/ca.pem:ro",
        WORKER,
        env=dict(
            os.environ,
            DATABASE_URL=db + "database:5432/postgres",
            WORMATION_CREDENTIALS_PRIVATE_KEY=private.read_text().strip(),
        ),
    )
    cleanup.callback(docker, "rm", "-f", worker)
    token = ""

    def call(method, **request):
        payload = json.dumps(request)
        args = [
            root / "admin-ui/node_modules/.bin/buf",
            "curl",
            "--protocol",
            "grpcweb",
            "--schema",
            root / "proto",
        ]
        if token:
            args.extend(["-H", "@-"])
            payload = (
                f"Authorization: Bearer {token}\nx-wormation-node-versions: 1\n\n"
                + payload
            )
        result = subprocess.run(
            [*args, "-d", "@-", f"{url}/wormation.v1.{method}"],
            check=False,
            capture_output=True,
            text=True,
            input=payload,
            timeout=90,
        )
        if result.returncode:
            raise RuntimeError(method + ": " + result.stderr[:350])
        if method.endswith("WatchRun"):
            return {}
        events = []
        rest = result.stdout.strip()
        while rest:
            row, end = json.JSONDecoder().raw_decode(rest)
            events.append(row)
            rest = rest[end:].strip()
        return (
            events if method.endswith("WatchCredentialJob") else next(iter(events), {})
        )

    call.sql = lambda statement: docker(
        "exec",
        cid,
        "psql",
        "-U",
        "postgres",
        "-v",
        "ON_ERROR_STOP=1",
        "-Atc",
        statement,
    )
    cutover.ready(
        lambda: (
            call.sql(
                "SELECT EXISTS (SELECT FROM worker_registrations WHERE NOT stopped)"
            )
            == "t"
        ),
        server,
    )
    token = call("AuthService/Login", email=cutover.EMAIL, password=cutover.PASSWORD)[
        "token"
    ]
    call.url = url
    check(call, endpoint, ip, accounts)
