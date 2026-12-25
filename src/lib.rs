//! Pelican Panel. The host resolves the connection, authentication and item mappings.
use serde_json::{Value, json};
use wormation_plugin_sdk::guest_v3::{
    self, Capability, Context, Descriptor, NodeError, NodeResult, Outcome, OutputItem, Source,
    exports::wormation::node::node::Guest,
    host::{self, HttpRequest, HttpResponse},
    wormation::node::types::ItemError,
};

mod request;
mod response;

struct Pelican;
const APPLICATION: &str = "pelican.application";
const CLIENT: &str = "pelican.client";
const APP_FORM: &str = include_str!("application.json");
const CLIENT_FORM: &str = include_str!("client.json");

struct Action<'a> {
    key: &'a str,
    root: String,
    spec: Value,
    config: &'a Value,
    raw: bool,
    page: bool,
    pages: u64,
}

fn flag(config: &Value, name: &str) -> Result<bool, String> {
    config.get(name).map_or(Ok(false), |v| {
        v.as_bool()
            .ok_or_else(|| format!("{name} must be a boolean"))
    })
}

impl<'a> Action<'a> {
    fn new(kind: &str, config: &'a Value, total: usize) -> Result<Self, String> {
        let (api, routes, default) = match kind {
            APPLICATION => (
                "application",
                include_str!("application.routes"),
                "node.list",
            ),
            CLIENT => ("client", include_str!("client.routes"), "account.get"),
            _ => return Err("Unknown Pelican kind".into()),
        };
        let key = config
            .get("operation")
            .map_or(Some(default), Value::as_str)
            .ok_or("Select an operation")?;
        let spec: Value = routes
            .lines()
            .filter_map(|line| line.split_once('\t'))
            .find(|(name, _)| *name == key)
            .and_then(|(_, row)| serde_json::from_str(row).ok())
            .ok_or("Unavailable Pelican operation")?;
        let resource = config
            .get("resource")
            .map_or(Some(default.split_once('.').unwrap().0), Value::as_str);
        if resource != spec["resource"].as_str() {
            return Err("Select an operation for this resource".into());
        }
        let confirm = format!("confirm_{}", key.replace('.', "_"));
        if spec["confirm"] == true
            && (config[&confirm] != true || config["$expressions"].get(&confirm).is_some())
        {
            return Err(format!("Confirm {key} before running"));
        }
        for field in [
            "resource",
            "operation",
            "confirm",
            "pages",
            "keepPage",
            "useRawData",
        ] {
            if config["$expressions"].get(field).is_some() {
                return Err(format!("{field} must be literal"));
            }
        }
        let root = request::root(&config["credential"], api)?;
        let raw = spec["raw"] == true && flag(config, "useRawData")?;
        let page = spec["paged"] == true && flag(config, "keepPage")?;
        let pages = if api == "client" && spec["paged"] == true {
            config
                .get("pages")
                .map_or(Some(1), Value::as_u64)
                .filter(|n| (1..=10).contains(n))
                .ok_or("Maximum pages must be 1–10")?
        } else {
            1
        };
        if kind == APPLICATION && total > 16 {
            return Err("Split Application inputs into groups of at most 16".into());
        }
        if total.saturating_mul(pages as usize) > 1024 {
            return Err("Split inputs: execution would exceed 1024 requests".into());
        }
        Ok(Self {
            key,
            root,
            spec,
            config,
            raw,
            page,
            pages,
        })
    }

    fn run(&self, source: &Source, item: &Value) -> Result<Vec<Value>, String> {
        let mut prepared = self.prepare(source)?;
        let mut rows = Vec::new();
        for index in 1..=self.pages {
            let req = prepared.request();
            let reply = if let Some(metadata) = &prepared.upload {
                let id = item
                    .pointer("/binary/id")
                    .and_then(Value::as_str)
                    .ok_or("Connect a file containing binary.id")?;
                host::upload(&req, source, id, metadata)
            } else {
                host::http_fetch(&req)
            }
            .map_err(|_| {
                response::uncertain(
                    &req.method,
                    "Transport failed; check the network grant, TLS and response size",
                )
            })?;
            let (items, next) = self.output(reply, prepared.page)?;
            rows.extend(items);
            if !next {
                break;
            }
            if index == self.pages {
                return Err(
                    "More pages remain; increase Maximum pages or request one page with metadata"
                        .into(),
                );
            }
            prepared.page += 1;
        }
        Ok(rows)
    }
}

impl Guest for Pelican {
    fn descriptors() -> Vec<Descriptor> {
        [
            (
                APPLICATION,
                "Application",
                "Manage nodes, users and server infrastructure.",
                APP_FORM,
                Capability::BinaryUpload,
            ),
            (
                CLIENT,
                "Client",
                "Operate servers, files, schedules and backups.",
                CLIENT_FORM,
                Capability::Batch,
            ),
        ]
        .into_iter()
        .map(|(kind, label, description, form, cap)| Descriptor {
            kind: kind.into(),
            display_name: format!("Pelican · {label} API"),
            category: "Integrations".into(),
            description: description.into(),
            icon: "plugin:pelican".into(),
            inputs: vec!["main".into()],
            outputs: vec!["main".into()],
            dynamic_outputs: false,
            config_schema: form.into(),
            automatic_retry: false,
            requires: vec![Capability::Http, Capability::Expressions, cap],
        })
        .collect()
    }

    fn output_ports(_: String, _: String) -> Vec<String> {
        vec!["main".into()]
    }

    fn execute(kind: String, context: Context) -> Result<NodeResult, NodeError> {
        let config: Value = serde_json::from_str(&context.config)
            .map_err(|_| NodeError::Config("Invalid Pelican settings".into()))?;
        let items: Vec<Value> = context
            .inputs
            .iter()
            .find(|i| i.port == "main")
            .map_or(Ok(Vec::new()), |i| serde_json::from_str(&i.items))
            .map_err(|_| NodeError::Execution("Invalid input".into()))?;
        let (offset, total) = context
            .batch
            .map_or((0, items.len()), |b| (b.offset, b.total as usize));
        let action = Action::new(&kind, &config, total).map_err(NodeError::Config)?;
        let mut results = vec![];
        for (index, item) in items.iter().enumerate() {
            let origin = Source {
                port: "main".into(),
                index: offset + index as u32,
            };
            match action.run(&origin, item) {
                Ok(rows) => results.extend(rows.into_iter().map(|v| {
                    Outcome::Item(OutputItem {
                        port: "main".into(),
                        item: v.to_string(),
                        origin: Some(origin.clone()),
                    })
                })),
                Err(reason) => {
                    let message = format!("Pelican {}: {reason}", action.key);
                    if !context.collect_item_errors {
                        return Err(NodeError::Execution(message));
                    }
                    results.push(Outcome::Failure(ItemError { origin, message }));
                }
            }
        }
        Ok(NodeResult::Output(results))
    }
}
guest_v3::export_v3!(Pelican with_types_in guest_v3);

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn protected_routes_are_unreachable_even_in_saved_configs() {
        for (kind, keys) in [
            (
                APPLICATION,
                "node.configuration plugin.configureHub webhook.list webhook.get webhook.update webhook.test",
            ),
            (
                CLIENT,
                "account.changeEmail account.changePassword account.changeUsername apiKey.create server.websocket backup.download file.upload file.download database.create database.rotatePassword",
            ),
        ] {
            for key in keys.split_whitespace() {
                let config = json!({"resource":key.split_once('.').unwrap().0,"operation":key,
                    "credential":{"type":kind.split_once('.').unwrap().1,"url":"https://panel.example.org","origin":"https://panel.example.org"}});
                assert!(
                    matches!(Action::new(kind,&config,1),Err(msg) if msg=="Unavailable Pelican operation")
                );
            }
        }
    }
    #[test]
    fn checked_descriptors() {
        for d in Pelican::descriptors() {
            let original: Value = serde_json::from_str(&d.config_schema).unwrap();
            let mut form = original.clone();
            let routes = form.as_object_mut().unwrap().remove("lookups").unwrap();
            for (name, lookup) in routes.as_object().unwrap() {
                form =
                    wormation_plugin_sdk::forms::with_lookup(form, name, lookup.clone()).unwrap();
            }
            assert_eq!(form, original);
        }
    }
}
