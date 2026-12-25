# <img src="icons/pelican.svg" width="32" height="32" alt=""> Pelican Panel for Wormation

**Version 0.4.0.** Two nodes under **Integrations** connect to your
Pelican Panel. The [operation matrix](OPERATIONS.md) lists all 154 routes in
stock Panel 1.0.1. This release supports 79 of 85 Application operations,
59 of 69 Client operations and 25 lookups. The 16 operations requiring
protected handling of secrets or signed URLs are disabled.

Install **Pelican** from the Wormation Marketplace or download the
[unsigned package](https://github.com/wormation/plugin-pelican/releases/tag/v0.4.0).
Use reviewed nonsecret resources. Filtering the output cannot prevent
the plugin from receiving sensitive values in a Panel response. Verify your
Panel version, permissions and installed extensions on disposable resources
first. All 138 operations have fixture coverage; only a subset has run against
an isolated Panel. Installation-specific API differences and Wings-backed
operations such as power, file transfers and restores remain unverified.

## Result changes in 0.4.0

**Review downstream mappings before upgrading.** Development links pick up
the new output on rebuild. Installed workflows pinned to earlier versions
keep their existing output.

| Operation | Default output |
|---|---|
| Client → Server → Get | `allocations` is an array and `user_permissions` lists the caller's permissions. |
| Client → Schedule → Get or List | Each schedule includes its `tasks` array when Pelican returns it. |
| Client → Startup → List variables | Each variable includes the available `docker_images`. Startup commands, defaults and server values are omitted. |
| Client → Backup → List | Each backup includes Pelican's `backup_count` (non-failed backups across pages). |
| Application → Webhook → List events | Each event includes its `scope`. |
| Client → Permission → List | One item per name, e.g. `{"permission":"control.start"}`. An empty list produces no items. |

For example, replace `{{ $json.relationships.tasks.data[0].attributes.action }}`
with `{{ $json.tasks[0].action }}`. Related records are unwrapped recursively.
An absent related record represented by `null_resource` becomes `null`. If
the record already has a field such as `node`, it keeps its value and the
related object stays under `relationships.node`.

**Permission → List** previously returned one `permissions` array. Use
`{{ $json.permission }}` for a single name. Filter and collect the intended
names into one array before a subuser write. Connecting the whole list
directly to a write can cause one request per permission. **Raw data**
keeps the original array at `body.attributes.permissions`.

Empty HTTP 201 and 204 responses now produce a receipt, for example
`{"success":true,"status":204}`. HTTP 202 still returns `accepted: true`,
`status` and `body`; check Pelican for completion. **Raw data** and
**Keep pagination metadata** retain their existing response structures.

## Lookup changes in 0.3.0

- **Application → User → Get by External ID:** select a username to store
  its external ID. Users without an external ID are skipped. Approve
  `choices:userExternalId` for a paged read of `/api/application/users`.
- **Client → File → Copy:** set **Source directory** and look up **Source file**,
  or leave the directory unset and enter a path. Copy joins the directory
  and name once. **Decompress** looks up **Archive file** in **Root** and
  sends the two values separately. Approve `choices:location` and `choices:file`
  individually. Both read directory listings only. Choose a file of the
  correct type; the listing can include folders and non-archives.
- **Client → API key → Delete:** keys without a description are listed by
  their identifier. Check the identifier before confirming deletion.

**Upgrading User → Get by External ID:** reselect the user or move your
existing value or expression from `externalId` to `userExternalId`. The old
field is now reserved for servers. A missing user ID stops execution before
dispatch. This applies immediately to development links. Flows pinned to
older installed versions retain their existing fields.

## Result fields since 0.2.0

Both APIs return the contents of each Pelican record's `attributes` as the
workflow item. For example, **Node → List** returns one item per node:

```json
{"id": 7, "name": "North", "allocated_resources": {"memory": 1024}}
```

**Breaking change from 0.1.x:** update downstream mappings such as
`{{ $json.attributes.id }}` to `{{ $json.id }}`. A nested field is now
`{{ $json.allocated_resources.memory }}`. The outer resource label is
omitted. Business fields such as `type` keep their values. See the 0.4.0
changes above for nested relationships.

## Set up a connection

1. Use matching Wormation server, worker and editor versions with plugin-v3
   and declared lookups (0.62.0 or later; tested with the 0.64.0 worker).
   Review the bundle digest, credential definitions and grants before
   activation. The standard bundle is unsigned. Respect the tenant's signing
   policy. Keep old versions available for flows pinned to them.
2. Create a dedicated key in Pelican. Choose the node and key together:

   | Node | Where to create the key | First test |
   |---|---|---|
   | **Pelican · Application API** | Admin panel → API keys. Use an administrator with only the required resource permissions. | **Node → List**. The credential test also needs node read access. |
   | **Pelican · Client API** | User account → API credentials. Use a user with only the necessary server memberships and permissions. | **Account → Get**. An Application key cannot authenticate this request. |

3. Enter the **Pelican Panel URL** you use to open the panel, such as
   `https://panel.example.org`, and the matching API key without `Bearer `.
   Include any reverse-proxy prefix. A trailing slash is optional. Omit
   `/api`, `/application`, `/client`, `/docs`, query parameters and fragments.
   The plugin adds the API path for the selected node:

   | Panel URL | Application → List nodes | Client → List servers |
   |---|---|---|
   | `https://panel.example.org` | `/api/application/nodes` | `/api/client` |
   | `https://panel.example.org/team/` | `/team/api/application/nodes` | `/team/api/client` |

   **Upgrading from the earlier preview?** Remove the final `/api` from
   each saved credential before testing the connection or using a lookup.
   For example, change `https://panel.example.org/team/api` to
   `https://panel.example.org/team`. The API key stays the same.
4. Allow the worker's outbound IP in Pelican. Use a trusted TLS certificate.
   Private destinations require administrator approval of the installation
   and tenant network access to the specific address. Explicitly approve
   nonstandard ports. Keep TLS verification enabled. For a redirect, set the
   final HTTPS address in the credential. The guest validates the suffix
   before execution; host-managed tests and choices use the stored service
   path directly, so check the address before saving.
5. Grant `http`, `expressions` and dependent choices for both nodes. Review
   `binary-upload` and `binary-upload-form-data` for Application imports,
   `batch` and `paged-reads` for Client, and each `choices:<field>` separately.
   Only grant access to sources whose complete response is safe for the worker.
   A successful connection test does not grant further access in Pelican.

## Choose a target

Choose **Resource**, then **Operation**. Use **Look up** to search with the
selected credential. Check the ID or port when labels match. Each request
reads one page; request the next page explicitly. Search is local to the
returned records. A short list can be incomplete. For child choices select
the parent first and check the child again after changing the parent.
Manual values and expressions work without a lookup grant.

Use the full **Server UUID** in Client. For example, after **Server → List**,
map `{{ $json.uuid }}` into it. Application uses numeric server
IDs. Enter one directly or filter a reviewed **Application → Server → List**
to the intended server and map `{{ $json.id }}`. For **Get by External ID**
use `{{ $json.external_id }}` when set. From a Client server record on the
same Panel, `{{ $json.internal_id }}` supplies the numeric Application ID.
Pelican 1.0.1 includes environment values in Application server lists, so
both Application server identifiers stay manual or mapped. Webhook IDs
are manual because the source can expose private delivery settings. To select a role
or event use the single picker **or** a JSON array, never both.

In MCP, describe the node with its resource and operation first. Ask the
user for fresh consent before each `lookup_plugin_choices` call, including
continuations. Pass the pinned kind, flow ID, credential ID, field and
literal `lookupParents` values. It requires `flows:write`, `credentials:read`
and the field grant. Discovery, opening and saving do not fetch choices.

## Three example flows

**Find a free allocation.** In Application choose **Node allocation → List**,
pick the node and enable **Only unassigned allocations**. Check the IP and
port and filter to exactly one available record before **Server → Create**.
Map its `{{ $json.id }}` to **Allocation ID**. Choose a user and
egg, give the server a name and supply the nonsecret environment variables
required by that egg. Example JSON fields:

| Field | Example |
|---|---|
| Limits | `{"memory":1024,"disk":4096,"swap":0,"io":500,"cpu":100}` |
| Feature limits | `{"databases":0,"allocations":1,"backups":2}` |
| Environment | `{"MOTD":"Practice server"}` |

Memory and disk use MiB; 100 CPU means one core. For automatic placement
leave both allocation inputs blank and set **Deploy** to
`{"dedicated_ip":false,"tags":[],"port_range":[]}`. Pelican rechecks
availability. A conflicting allocation can already have been taken.

**Restart a server.** In Client choose **Server → Get resources**. Check the
current state. On the branch that needs a restart, use **Server → Power**
with the same UUID, select **Restart**, check the target and confirm. **Stop**
requests a clean shutdown. **Kill** terminates immediately. Check resources
again in a later step to verify the result.

**Restore a backup.** Choose **Backup → List** for the selected server.
Check the backup UUID, successful completion and lock state with **Get**.
**Toggle lock** inverts the current state; repeating it reverses the action.
In **Restore**, select the server and backup again. Restoring can overwrite
files. Enable **Delete existing files before restore** only if you intend
to clear the server first. Confirm and check the server status afterwards.

## Execution and safety

- Each input can trigger one write. Filter upstream before confirming.
  Automatic retry is off. A 202 means accepted; a 204 produces a success receipt.
  After a lost reply or a 5xx, inspect the target before repeating any write.
  In particular, Panel 1.0.1 returned HTTP 500 for deletion of a role it
  created with the `sanctum` guard. Deletion of a `web` role succeeded.
- Application supports at most 16 inputs per execution because the host
  disallows batching with uploads. Split larger lists upstream and run each
  group separately. Application reads one requested page. Client accepts
  batches and up to ten pages per input, within 1,024 requests. The default
  is one page of 25 where supported. The maximum page size is 100 (50 for
  backups). Higher page counts fail if more pages remain at the cap.
  **Keep pagination metadata** returns a page as one item, keeping the
  original `data` array with its record wrappers and `meta.pagination`.
- Empty lists emit no items. Plain objects pass through. Root arrays split once;
  scalars use `value`. On selected reads **Raw data (full response)** keeps
  the status, allowed headers and body together. Ordinary HTTP is bounded
  at 2 MiB. Reduce the page size or file size if a request exceeds the limit.
- **File → Read text / Write text** use UTF-8. Enter a full path or choose
  a directory followed by one file name. Writing empty content clears the
  file. **Panel plugin → Import file** requires an upstream run-local
  `binary.id` and the archive name. The worker frames one `plugin` part.
  Import can replace code. Egg import accepts raw YAML or JSON; a matching
  UUID replaces the egg. Check the source before importing. Pull, URL import
  and webhook delivery run from Pelican. Provide only trusted public HTTPS
  names without credentials or query strings; verify DNS and destination
  policy separately. Slash-bearing SSH fingerprints cannot be sent.
- Use invitation-only user creation, passwordless database host creation
  and updates that leave existing secrets unchanged. No arbitrary request
  headers, daemon configuration overrides or password includes are offered.
  Do not put secrets into files, commands, URLs, variables, egg definitions,
  tasks, JSON, expressions or workflow items. Some responses can contain
  operator-provided secrets. Server environment and startup values, task
  payloads and private delivery details are omitted on relevant outputs;
  this does **not** prevent the guest receiving the original HTTP response.
  Restrict Client server lookups to accounts without `startup.read`. Use
  only reviewed nonsecret schedules, servers, files and eggs.
- The host's protected HTTP profiles cannot handle Pelican passwords, Hub
  keys, issued keys, database passwords, daemon tokens, signed URLs or
  WebSocket tokens. Four webhook routes can disclose existing endpoint
  secrets or headers. These operations are absent from dispatch, including
  saved configurations. Consult [OPERATIONS.md](OPERATIONS.md) for each reason.
- Check the key type on 401, permissions and allowed IPs on 403, the Panel URL
  and IDs on 404, state and locks on 409/423, required fields on 400/422,
  and the retry interval on 429. Use item errors for independent inputs.
  Error messages omit upstream bodies.

## Build and verification

Use Rust with `wasm32-unknown-unknown`, `wasm-tools`, Python 3.11+, `uv`
and a compatible Wormation CLI. Run from this checkout:

```sh
export WORMATION_SERVER="$PWD/../../wormation/target/debug/wormation-server"
python3 check.py
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
sh build.sh
wasm-tools component wit plugin.wasm
uv run plugin_lab.py manifest
uv run plugin_lab.py test cases.py
bundle=pelican-0.4.0.wormation-plugin
"$WORMATION_SERVER" plugin pack --manifest manifest.toml --component plugin.wasm --output "$bundle"
python3 verify.py "$bundle"
```

Use a fresh output path for pack. The offline checks compare the pinned
contract digest, two generated forms, routes, manifest, matrix and reviewed
requests in `wire.jsonl` and response examples in `responses.py`. After reviewing a change, use
`python3 catalog.py --write` to update generated files. For authorized
sanitized exports run `python3 extract.py application.json client.json`
and compare the output with `contracts.jsonl` before updating the pin.
Keep private documents and credentials outside this repository.

With Docker, `uv run live.py` migrates a network-isolated SQLite Panel 1.0.1,
re-exports both contracts and routes WASM requests into its Laravel kernel.
It checks response envelopes and simulates documented errors from each export.
It also exercises account and infrastructure reads, node and allocation
changes, role changes and an egg round trip by UUID. Seeded database records
exercise server permissions, allocations, startup images, schedules, tasks
and backup counts without contacting Wings. The tests use synthetic accounts
and require no production key. Power, deployment and backup creation and
restore still need live verification.

`python3 -Bu stock.py "$bundle"` exercises a released worker against isolated
HTTPS fixtures. `python3 -Bu installed.py "$bundle" --all` checks the actual
bundle against the loopback test worker for all selectable routes and lookups,
including upload framing. These need the core checkout, local server, Buf
and fixture tools described in [CI](.github/workflows/ci.yml). Add `--ui`
with Playwright and a current Admin UI build (`--dist PATH` to override).
These fixtures prove transport and editor behavior independently of Pelican.

For GitHub, use `wormation/plugin-pelican`, topic `wormation-plugin`, protected
`v*` tags matching the manifest, and the pinned Wormation release workflow.
`python3 check.py --release` checks the approved v0.4.0 dispatch tables.
Review the version and operation scope before changing the pins.
CI has read-only access. Only the
publication job requests write permission.
