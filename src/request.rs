use super::*;

// The worker supplies both values. Require an exact origin boundary and an
// unambiguous prefix; never resolve a leading slash against the origin.
pub fn root(credential: &Value, api: &str) -> Result<String, String> {
    let bad = "Choose the matching credential and enter the HTTPS Pelican Panel URL without /api, /application, /client or /docs";
    let origin = credential["origin"].as_str().ok_or(bad)?;
    let authority = origin.strip_prefix("https://").ok_or(bad)?;
    let url = credential["url"].as_str().ok_or(bad)?;
    let url = url.strip_suffix('/').unwrap_or(url);
    let prefix = url.strip_prefix(origin).ok_or(bad)?;
    if credential["type"] != api
        || authority.is_empty()
        || !authority
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b".-:[]".contains(&b))
    {
        return Err(bad.into());
    }
    if !prefix.is_empty() {
        let path = prefix.strip_prefix('/').ok_or(bad)?;
        let suffix = path.rsplit('/').next().unwrap_or_default();
        if ["api", "application", "client", "docs"]
            .iter()
            .any(|s| suffix.eq_ignore_ascii_case(s))
            || !path
                .split('/')
                .all(|segment| valid_segment(segment) && encode(segment) == segment)
        {
            return Err(bad.into());
        }
    }
    Ok(format!("{url}/api/{api}"))
}

fn valid_segment(s: &str) -> bool {
    !matches!(s.trim(), "" | "." | "..")
        && !s.contains(['/', '\\', '%', ';', '?', '#'])
        && !s.chars().any(char::is_control)
}

fn file_path(directory: &str, name: String) -> Result<String, String> {
    if directory.is_empty() {
        return Ok(name);
    }
    if !valid_segment(&name) {
        return Err("Choose a single file name relative to the selected directory".into());
    }
    Ok(format!("{}/{name}", directory.trim_end_matches('/')))
}

fn encode(s: &str) -> String {
    use std::fmt::Write;
    let mut out = String::new();
    for b in s.bytes() {
        if b.is_ascii_alphanumeric() || b"-_.~".contains(&b) {
            out.push(b as char)
        } else {
            write!(out, "%{b:02X}").unwrap()
        }
    }
    out
}

fn uuid(s: &str) -> bool {
    s.len() == 36
        && s.bytes().enumerate().all(|(i, b)| {
            if matches!(i, 8 | 13 | 18 | 23) {
                b == b'-'
            } else {
                b.is_ascii_hexdigit()
            }
        })
}

// These URLs are data for the remote panel. Restrict them to conventional
// public HTTPS names. Operators must still trust the name and its DNS.
fn public_url(text: &str) -> bool {
    let Some(rest) = text.strip_prefix("https://") else {
        return false;
    };
    let host = rest.split('/').next().unwrap_or_default();
    let labels = host.split('.');
    !rest.contains(['@', '?', '#', '\\', '%'])
        && !rest.chars().any(|c| c.is_whitespace() || c.is_control())
        && host.len() <= 253
        && host.contains('.')
        && labels.clone().all(|l| {
            (1..=63).contains(&l.len())
                && !l.starts_with('-')
                && !l.ends_with('-')
                && l.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')
        })
        && labels.clone().next_back().is_some_and(|tld| {
            tld.bytes().all(|b| b.is_ascii_alphabetic())
                && !matches!(
                    tld.to_ascii_lowercase().as_str(),
                    "localhost" | "local" | "lan" | "internal"
                )
        })
}

fn checked(name: &str, kind: &Value, mut value: Value) -> Result<Value, String> {
    let fail = || format!("Check the value of {name}");
    if let Some(options) = kind.as_array() {
        return options.contains(&value).then_some(value).ok_or_else(fail);
    }
    let typ = kind.as_str().unwrap_or_default();
    if typ.ends_with('?') && value.is_null() {
        return Ok(value);
    }
    let text = value.as_str().unwrap_or_default();
    let ok = match typ.trim_end_matches('?') {
        "id" => {
            let id = value
                .as_u64()
                .or_else(|| text.parse().ok())
                .filter(|v| *v > 0)
                .ok_or_else(fail)?;
            value = json!(id);
            true
        }
        "uuid" => uuid(text),
        "segment" => valid_segment(text),
        "boolean" => value.is_boolean(),
        "array" => value.is_array(),
        "object" => value.is_object(),
        "integer" => value.as_i64().is_some_and(|v| match name {
            "page" => (1..=i32::MAX as i64).contains(&v),
            "perPage" => (1..=100).contains(&v),
            "port" | "daemon_sftp" | "daemon_listen" | "daemon_connect" => (1..=65535).contains(&v),
            "time_offset" => (0..=900).contains(&v),
            "sequence_id" | "primaryAllocation" => v >= 1,
            _ if name.ends_with("_overallocate") => v >= -1,
            _ => v >= 0,
        }),
        _ => {
            value.is_string()
                && match name {
                    "url" | "endpoint" => public_url(text),
                    "uploadName" => valid_segment(text) && text.len() <= 255 && !text.contains('"'),
                    "public_key" => {
                        text.starts_with("ssh-")
                            || text.starts_with("ecdsa-")
                            || text.starts_with("sk-")
                    }
                    "contents" | "value" | "description" | "notes" => true,
                    _ => !text.trim().is_empty(),
                }
        }
    };
    if !ok {
        return Err(fail());
    }
    Ok(value)
}

pub struct Prepared {
    method: String,
    url: String,
    query: Vec<(String, String)>,
    body: Option<Vec<u8>>,
    mime: &'static str,
    pub upload: Option<String>,
    pub page: u64,
}
impl Prepared {
    pub fn request(&self) -> HttpRequest {
        let mut url = self.url.clone();
        for (index, (name, value)) in self.query.iter().enumerate() {
            url.push(if index == 0 { '?' } else { '&' });
            url.push_str(&encode(name));
            url.push('=');
            url.push_str(&if name == "page" {
                self.page.to_string()
            } else {
                encode(value)
            });
        }
        let mut headers = vec![("accept".into(), "application/json".into())];
        if self.body.is_some() {
            headers.push(("content-type".into(), self.mime.into()))
        }
        HttpRequest {
            method: self.method.clone(),
            url,
            headers,
            body: self.body.clone(),
            timeout_ms: 15000,
            max_response_bytes: if self.upload.is_some() {
                65536
            } else {
                2 * 1024 * 1024
            },
        }
    }
}

fn validate_body(key: &str, body: &Value) -> Result<(), String> {
    if key == "startup.updateVariable" && body["key"].as_str().is_some_and(response::private_key) {
        return Err("Use nonsecret startup variables only".into());
    }
    for (field, allowed) in [
        (
            "limits",
            &["memory", "disk", "io", "swap", "cpu", "threads"][..],
        ),
        (
            "feature_limits",
            &["databases", "allocations", "backups"][..],
        ),
        ("allocation", &["default", "additional"][..]),
        ("deploy", &["dedicated_ip", "tags", "port_range"][..]),
    ] {
        if body[field]
            .as_object()
            .is_some_and(|m| m.keys().any(|k| !allowed.contains(&k.as_str())))
        {
            return Err(format!("Unexpected field in {field}"));
        }
    }
    if key == "webhook.create" && (body["scope"] == "server") != body.get("server_id").is_some() {
        return Err("Supply a server ID only for server-scoped webhooks".into());
    }
    for field in ["events", "permissions", "ports"] {
        if let Some(values) = body[field].as_array()
            && (values.is_empty()
                || values
                    .iter()
                    .any(|v| v.as_str().is_none_or(|s| s.trim().is_empty())))
        {
            return Err(format!("Expected a nonempty list of strings in {field}"));
        }
    }
    if key == "webhook.create" && body["events"].as_array().is_none_or(Vec::is_empty) {
        return Err("Choose an event or enter a list of events".into());
    }
    if key == "server.create" {
        if body.get("allocation").is_some() == body.get("deploy").is_some() {
            return Err("Choose one allocation or automatic deployment".into());
        }
        if let Some(a) = body.get("allocation")
            && a["default"].as_u64().unwrap_or(0) == 0
        {
            return Err("Supply a positive default allocation ID".into());
        }
        if let Some(d) = body.get("deploy")
            && (!d["dedicated_ip"].is_boolean()
                || !d["tags"].is_array()
                || !d["port_range"].is_array())
        {
            return Err("Deploy needs dedicated_ip, tags and port_range".into());
        }
    }
    if key == "server.create" || body.get("limits").is_some() {
        for field in ["memory", "disk", "io", "swap", "cpu"] {
            if key == "server.updateBuild" && body["limits"].get(field).is_none() {
                continue;
            }
            if !body["limits"][field].as_i64().is_some_and(|v| match field {
                "swap" => v >= -1,
                "io" => (0..=1000).contains(&v),
                _ => v >= 0,
            }) {
                return Err(format!("Supply limits.{field}"));
            }
        }
    }
    if matches!(key, "server.create" | "server.updateBuild") {
        for field in ["databases", "allocations", "backups"] {
            if !body["feature_limits"]
                .get(field)
                .is_some_and(|v| v.is_u64() || v.is_null())
            {
                return Err(format!("Supply feature_limits.{field}"));
            }
        }
    }
    if matches!(key, "user.assignRoles" | "user.removeRoles") && body.get("roles").is_none() {
        return Err("Choose a role or enter role IDs".into());
    }
    for name in [
        "roles",
        "eggs",
        "servers",
        "nodes",
        "node_ids",
        "allocation_additional",
        "add_allocations",
        "remove_allocations",
    ] {
        if let Some(ids) = body[name].as_array()
            && (ids.is_empty() || ids.iter().any(|id| id.as_u64().unwrap_or(0) == 0))
        {
            return Err(format!("Expected positive IDs in {name}"));
        }
    }
    if key.starts_with("task.")
        && key != "task.delete"
        && body["action"] != "backup"
        && !body["payload"].is_string()
    {
        return Err("This task requires a payload".into());
    }
    if let Some(files) = body["files"].as_array()
        && (files.is_empty()
            || files.iter().any(|v| match key {
                "file.rename" => !v["from"].is_string() || !v["to"].is_string(),
                "file.changeMode" => {
                    !v["file"].is_string() || !(v["mode"].is_string() || v["mode"].is_u64())
                }
                _ => v.as_str().is_none_or(|s| s.trim().is_empty()),
            }))
    {
        return Err("Check file names and operation-specific file entries".into());
    }
    if response::sensitive(body) {
        return Err("Secret fields cannot be sent by this operation".into());
    }
    Ok(())
}

impl Action<'_> {
    pub fn prepare(&self, source: &Source) -> Result<Prepared, String> {
        if [
            "password",
            "current_password",
            "api_key",
            "headers",
            "daemon_config",
        ]
        .iter()
        .any(|k| self.config.get(k).is_some())
        {
            return Err("Protected or unsupported fields in the saved configuration".into());
        }
        let path = self.spec["path"]
            .as_str()
            .unwrap()
            .trim_end_matches('/')
            .replace("{force}", "force");
        let mut req = Prepared {
            url: format!("{}{path}", self.root),
            method: self.spec["method"].as_str().unwrap().into(),
            query: vec![],
            body: None,
            mime: "application/json",
            page: 1,
            upload: None,
        };
        let mut body = json!({});
        let mut directory = String::new();
        for field in self.spec["fields"].as_array().unwrap() {
            let name = field[0].as_str().unwrap();
            let wire = field[2].as_str().unwrap();
            let kind = &field[3];
            if (kind.is_array() || matches!(kind.as_str(), Some("boolean" | "boolean?")))
                && self.config["$expressions"].get(name).is_some()
            {
                return Err(format!("{name} must be literal"));
            }
            let raw = match self.config.get(name) {
                Some(v)
                    if kind.is_array()
                        || kind == "boolean"
                        || kind == "boolean?"
                        || name == "pages" =>
                {
                    v.clone()
                }
                Some(v) if v.is_null() => Value::Null,
                Some(_) => {
                    let msg = || format!("Invalid expression or JSON for {name}");
                    let rendered = host::render(name, source).map_err(|_| msg())?;
                    serde_json::from_str(&rendered).map_err(|_| msg())?
                }
                None if name == "page" => json!(1),
                None if name == "perPage" => json!(25),
                None if name == "userExternalId" && self.config.get("externalId").is_some() => {
                    return Err("Re-enter or map the User external ID in its new field".into());
                }
                None if field[4] == true => return Err(format!("Missing {name}")),
                None => continue,
            };
            let value = checked(name, kind, raw)?;
            let text = value
                .as_str()
                .map(str::to_owned)
                .unwrap_or_else(|| value.to_string());
            match field[1].as_str().unwrap() {
                "path" => req.url = req.url.replace(&format!("{{{wire}}}"), &encode(&text)),
                "local" if wire == "directory" => directory = text,
                "query" => {
                    if name == "page" {
                        req.page = value.as_u64().unwrap()
                    }
                    if name == "perPage"
                        && self.key == "backup.list"
                        && value.as_u64().unwrap() > 50
                    {
                        return Err("Backups support up to 50 entries per page".into());
                    }
                    if let Some(list) = value.as_array() {
                        for item in list {
                            req.query.push((
                                wire.into(),
                                item.as_str().ok_or("Expected string tags")?.into(),
                            ))
                        }
                    } else if name == "onlyFree" {
                        if value == true {
                            req.query.push((wire.into(), "0".into()))
                        }
                    } else if name == "filenamePick" {
                        req.query.push((wire.into(), file_path(&directory, text)?))
                    } else {
                        req.query.push((wire.into(), text))
                    }
                }
                "single" => {
                    body[wire] = if matches!(wire, "roles" | "events") {
                        json!([value])
                    } else {
                        json!({"default":value})
                    };
                }
                "body" => {
                    if body.get(wire).is_some() {
                        return Err(format!("Choose a single value or enter {wire}"));
                    }
                    body[wire] = if self.key == "file.copy" && wire == "location" {
                        Value::String(file_path(&directory, text)?)
                    } else {
                        value
                    };
                }
                "raw" => {
                    if response::sensitive(&value) {
                        return Err("Use nonsecret content only".into());
                    }
                    req.mime = if wire == "egg" {
                        "application/yaml"
                    } else {
                        "text/plain; charset=utf-8"
                    };
                    req.body = Some(text.into_bytes());
                }
                "upload" => {
                    let metadata = json!({
                        "format":"form-data", "field":"plugin",
                        "filename":text, "mediaType":"application/zip"
                    });
                    req.upload = Some(metadata.to_string());
                }
                _ => {}
            }
        }
        validate_body(self.key, &body)?;
        if body != json!({}) {
            req.body = Some(body.to_string().into_bytes())
        }
        if req.body.as_ref().is_some_and(|b| b.len() > 2 * 1024 * 1024) {
            return Err("Request exceeds 2 MiB".into());
        }
        Ok(req)
    }
}
