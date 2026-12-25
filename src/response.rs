use super::*;

pub fn uncertain(method: &str, reason: &str) -> String {
    if method == "GET" {
        reason.into()
    } else {
        format!("{reason}. Outcome unknown; check Pelican before repeating this write.")
    }
}

pub fn private_key(key: &str) -> bool {
    let k = key.to_ascii_lowercase().replace('-', "_");
    [
        "token",
        "password",
        "secret",
        "api_key",
        "authorization",
        "private_key",
        "access_key",
        "cookie",
        "passwd",
        "apikey",
        "privatekey",
        "clientsecret",
        "accesstoken",
    ]
    .iter()
    .any(|part| {
        k.strip_suffix(part)
            .is_some_and(|s| s.is_empty() || s.ends_with('_'))
    })
}

pub fn sensitive(v: &Value) -> bool {
    match v {
        Value::Array(a) => a.iter().any(sensitive),
        Value::Object(m) => m.iter().any(|(k, v)| private_key(k) || sensitive(v)),
        Value::String(s) => {
            let lower = s.to_ascii_lowercase();
            [
                "private key-----",
                "?token=",
                "&token=",
                "?signature=",
                "&signature=",
                "authorization: bearer ",
                "password=",
            ]
            .iter()
            .any(|marker| lower.contains(marker))
        }
        _ => false,
    }
}

fn project(v: &mut Value) {
    match v {
        Value::Array(rows) => rows.iter_mut().for_each(project),
        Value::Object(map) => {
            map.retain(|key, _| {
                !matches!(
                    key.as_str(),
                    "environment"
                        | "invocation"
                        | "startup_command"
                        | "raw_startup_command"
                        | "variables"
                        | "server_value"
                        | "default_value"
                        | "endpoint"
                        | "headers"
                        | "payload"
                        | "properties"
                )
            });
            map.values_mut().for_each(project);
        }
        _ => {}
    }
}

// Only descend through Pelican's relationship slots. Arbitrary business
// objects (egg configuration, plugin metadata, etc.) may use the same keys.
fn relationship(mut value: Value) -> Value {
    if value["object"] == "null_resource" && value["attributes"].is_null() {
        return Value::Null;
    }
    if (value["object"] == "list" || value.get("object").is_none())
        && let Some(Value::Array(rows)) = value.get_mut("data")
    {
        return Value::Array(std::mem::take(rows).into_iter().map(resource).collect());
    }
    resource(value)
}

fn resource(mut row: Value) -> Value {
    let Some(fields) = row.as_object_mut() else {
        return row;
    };
    if (fields.len() == 1
        || fields.get("object").is_some_and(Value::is_string)
        || fields.get("type").is_some_and(Value::is_string))
        && let Some(attributes) = fields.get_mut("attributes").filter(|v| v.is_object())
    {
        let mut record = attributes.take();
        let fields = record.as_object_mut().unwrap();
        if fields.get("relationships").is_some_and(Value::is_object)
            && let Some(Value::Object(relations)) = fields.remove("relationships")
        {
            let mut collisions = serde_json::Map::new();
            for (name, value) in relations {
                if name == "relationships" || fields.contains_key(&name) {
                    collisions.insert(name, relationship(value));
                } else {
                    fields.insert(name, relationship(value));
                }
            }
            if !collisions.is_empty() {
                fields.insert("relationships".into(), Value::Object(collisions));
            }
        }
        return record;
    }
    row
}

fn item(row: Value) -> Value {
    if row.is_object() {
        resource(row)
    } else {
        json!({"value":row})
    }
}

fn permissions(mut body: Value) -> Result<Vec<Value>, String> {
    let Some(Value::Array(names)) = body.pointer_mut("/attributes/permissions") else {
        return Err("Missing permission list".into());
    };
    if names.len() > 100_000 || !names.iter().all(Value::is_string) {
        return Err("Invalid permission list".into());
    }
    Ok(std::mem::take(names)
        .into_iter()
        .map(|name| json!({"permission":name}))
        .collect())
}

fn failure(response: &HttpResponse) -> String {
    let hint = match response.status {
        400 | 422 => "Check required fields and their formats",
        401 => "Check the selected API type and key",
        403 => "Check key permissions, server membership and allowed IPs",
        404 => "Check the ID, Pelican Panel URL and Panel version",
        409 | 423 => "Check the current state and locks in Pelican",
        429 => "Rate limited; wait before making another request",
        500..=599 => "Panel unavailable; check the target before repeating a write",
        _ => "Check the Pelican Panel URL",
    };
    let mut result = format!("HTTP {}. {hint}", response.status);
    if response.status == 429
        && let Some(seconds) = response
            .headers
            .iter()
            .find(|(k, _)| k.eq_ignore_ascii_case("retry-after"))
            .and_then(|(_, v)| v.parse::<u32>().ok())
    {
        result.push_str(&format!(" ({seconds} seconds)"));
    }
    result
}

impl Action<'_> {
    pub fn output(&self, reply: HttpResponse, page: u64) -> Result<(Vec<Value>, bool), String> {
        if !(200..300).contains(&reply.status) {
            return Err(failure(&reply));
        }
        let bad = |reason: &str| uncertain(self.spec["method"].as_str().unwrap(), reason);
        let empty = reply.body.is_empty();
        let mut body = if self.key == "file.readText"
            || (self.key == "egg.export" && self.config["format"] != "json")
        {
            Value::String(String::from_utf8(reply.body).map_err(|_| bad("Expected UTF-8 content"))?)
        } else if empty {
            Value::Null
        } else {
            serde_json::from_slice(&reply.body).map_err(|_| bad("Invalid JSON response"))?
        };
        if body["errors"].as_array().is_some_and(|e| !e.is_empty()) {
            return Err(bad(
                "Panel reported errors; check the operation and permissions",
            ));
        }
        if !self.raw
            && (self.key.starts_with("server.")
                || self.key.starts_with("startup.")
                || self.key.starts_with("webhook.")
                || self.key.starts_with("task.")
                || self.key.starts_with("schedule.")
                || self.key.starts_with("settings.")
                || self.key.ends_with(".activity")
                || self.key == "mount.listServers")
        {
            project(&mut body);
        }
        if sensitive(&body) {
            return Err(bad("Unexpected sensitive response withheld"));
        }
        let next = if self.pages > 1 {
            let p = &body["meta"]["pagination"];
            if p["current_page"] != page || !body["data"].is_array() {
                return Err("Missing or stalled pagination".into());
            }
            p["total_pages"].as_u64().ok_or("Missing total_pages")? > page
        } else {
            false
        };
        if self.raw {
            let headers: serde_json::Map<String, Value> = reply
                .headers
                .into_iter()
                .filter(|(k, _)| {
                    matches!(
                        k.to_ascii_lowercase().as_str(),
                        "content-type"
                            | "date"
                            | "retry-after"
                            | "x-ratelimit-remaining"
                            | "x-ratelimit-limit"
                    )
                })
                .map(|(k, v)| (k, v.into()))
                .collect();
            return Ok((
                vec![json!({"status":reply.status,"headers":headers,"body":body})],
                next,
            ));
        }
        if reply.status == 202 {
            return Ok((
                vec![json!({"status":202,"accepted":true,"body":body})],
                false,
            ));
        }
        if reply.status == 204 || (reply.status == 201 && empty) {
            return Ok((vec![json!({"success":true,"status":reply.status})], false));
        }
        if self.key == "permission.list" {
            return Ok((permissions(body)?, false));
        }
        // Only these metadata fields are useful and safe on normal items.
        // In particular, never merge arbitrary meta, headers or startup commands.
        let extra = match self.key {
            "server.get" if self.config["credential"]["type"] == "client" => {
                Some("user_permissions")
            }
            "startup.listVariables" => Some("docker_images"),
            "backup.list" => Some("backup_count"),
            "webhook.listEvents" => Some("scope"),
            _ => None,
        };
        if self.page && body["data"].is_array() {
            return Ok((vec![body], next));
        }
        let metadata = extra.and_then(|key| {
            body.get_mut("meta")?
                .as_object_mut()?
                .remove(key)
                .map(|v| (key, v))
        });
        if body["data"].is_array() {
            body = body["data"].take();
        }
        let mut rows = match body {
            Value::Null => vec![json!({})],
            Value::Array(rows) => rows.into_iter().map(item).collect(),
            row => vec![item(row)],
        };
        if let Some((key, value)) = metadata {
            // A small response can include a large image map and many variables.
            // Bound the replication before allocating copies in the guest.
            if rows.len() > 1
                && value.to_string().len().saturating_mul(rows.len()) > 2 * 1024 * 1024
            {
                return Err("Response metadata is too large to repeat across items".into());
            }
            for row in &mut rows {
                if row.get(key).is_none() {
                    row[key] = value.clone();
                }
            }
        }
        Ok((rows, next))
    }
}
