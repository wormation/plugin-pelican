"""Verify that the CLI packed the locally tested guest and its approved manifest."""

import base64
import hashlib
import json
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

bundle = Path(sys.argv[1]).read_bytes()
digest = hashlib.sha256(bundle).hexdigest()
if len(sys.argv) > 2 and digest != sys.argv[2]:
    raise SystemExit("Package digest mismatch")
packed = json.loads(bundle)
guest = base64.b64decode(packed["component"], validate=True)
assert guest == Path("plugin.wasm").read_bytes()
manifest = tomllib.loads(Path("manifest.toml").read_text())
# The CLI embeds the SVG, normalizing whitespace and attribute order.
assert manifest["icon"] == "plugin:pelican"
icons = manifest.pop("icons")
assert icons == {"pelican": "icons/pelican.svg"}
assert set(packed["manifest"]["icons"]) == set(icons)
assert ET.canonicalize(from_file=icons["pelican"], strip_text=True) == ET.canonicalize(
    packed["manifest"]["icons"]["pelican"], strip_text=True
)
# The CLI canonicalizes these two sets before it serializes the manifest.
manifest["kinds"].sort()
for policy in manifest["execution"].values():
    policy["requires"].sort()
for key, value in manifest.items():
    assert packed["manifest"][key] == value, key
assert not packed["manifest"].get("http_credential")
subprocess.run(["wasm-tools", "validate", "plugin.wasm"], check=True)
wit = subprocess.check_output(
    ["wasm-tools", "component", "wit", "plugin.wasm"], text=True
)
for interface in (
    "import wormation:node/host@0.3.0;",
    "export wormation:node/node@0.3.0;",
):
    assert interface in wit
print("Bundle SHA-256:", digest)
print("Component SHA-256:", hashlib.sha256(guest).hexdigest())
