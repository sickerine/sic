//! Lets Meilisearch's tests talk to an external program as if it were their in-process app.

use std::path::Path;
use std::sync::Arc;
use std::task::{Context, Poll};

use actix_http::body::BoxBody;
use actix_http::{HttpMessage as _, Request};
use actix_web::dev::{Service, ServiceResponse};
use actix_web::http::StatusCode;
use actix_web::HttpResponse;
use futures_util::future::LocalBoxFuture;
use futures_util::StreamExt as _;
use meilisearch::option::{Opt, ScheduleSnapshot};

use super::external::Process;

/// The app that `actix_web::test::call_service` calls: it passes every request on.
pub struct App(pub Arc<Process>);

impl Service<Request> for App {
    type Response = ServiceResponse<BoxBody>;
    type Error = actix_web::Error;
    type Future = LocalBoxFuture<'static, Result<Self::Response, Self::Error>>;

    fn poll_ready(&self, _: &mut Context<'_>) -> Poll<Result<(), Self::Error>> {
        Poll::Ready(Ok(()))
    }

    fn call(&self, mut request: Request) -> Self::Future {
        let process = self.0.clone();
        Box::pin(async move {
            let mut payload = request.take_payload();
            let mut body = Vec::new();
            while let Some(part) = payload.next().await {
                body.extend_from_slice(&part?);
            }
            let headers = request
                .headers()
                .iter()
                .map(|(name, value)| (name.to_string(), value.as_bytes().to_vec()))
                .collect();
            let uri = request.uri().to_string();
            let answer =
                process.request(request.method().as_str(), &uri, headers, Some(body.into())).await;
            let mut response = HttpResponse::build(StatusCode::from_u16(answer.status).unwrap());
            for (name, value) in &answer.headers {
                response.append_header((name.as_str(), value.as_slice()));
            }
            let request = actix_web::test::TestRequest::default().to_http_request();
            Ok(ServiceResponse::new(request, response.body(answer.body.to_vec())))
        })
    }
}

/// The command line that says what `options` says, leaving out what has its usual value.
pub fn arguments(options: &Opt) -> Vec<String> {
    let mut all = Vec::new();
    let mut add = |name: &str, value: Option<String>| {
        if let Some(value) = value {
            all.push(format!("--{name}"));
            all.push(value);
        }
    };
    let file = |path: &Path| std::path::absolute(path).unwrap().to_str().unwrap().to_owned();
    add("db-path", Some(file(&options.db_path)));
    add("dump-dir", Some(file(&options.dump_dir)));
    // The tests' folder is `.`, which would be shared by all servers.
    let own = options.snapshot_dir != Path::new(".");
    add("snapshot-dir", own.then(|| file(&options.snapshot_dir)));
    add("env", (options.env != "development").then(|| options.env.clone()));
    add("master-key", options.master_key.clone());
    add("http-payload-size-limit", Some(options.http_payload_size_limit.as_u64().to_string()));
    let threads = *options.indexer_options.max_indexing_threads;
    add("max-indexing-threads", threads.map(|n| n.to_string()));
    add("experimental-allowed-ip-networks", Some("any".to_owned()));
    add("import-dump", options.import_dump.as_deref().map(file));
    add("import-snapshot", options.import_snapshot.as_deref().map(file));
    add("task-webhook-url", options.task_webhook_url.as_ref().map(|url| url.to_string()));
    add("task-webhook-authorization-header", options.task_webhook_authorization_header.clone());
    add(
        "experimental-config-embedder-failure-modes",
        options.indexer_options.experimental_config_embedder_failure_modes.clone(),
    );
    add("experimental-personalization-api-key", options.experimental_personalization_api_key.clone());
    if let ScheduleSnapshot::Enabled(every) = options.schedule_snapshot {
        add("schedule-snapshot", Some(every.to_string()));
    }
    for (name, on) in [
        ("no-analytics", options.no_analytics),
        ("ignore-missing-dump", options.ignore_missing_dump),
        ("ignore-dump-if-db-exists", options.ignore_dump_if_db_exists),
        ("ignore-missing-snapshot", options.ignore_missing_snapshot),
        ("ignore-snapshot-if-db-exists", options.ignore_snapshot_if_db_exists),
        ("experimental-contains-filter", options.experimental_contains_filter),
        ("experimental-enable-metrics", options.experimental_enable_metrics),
        ("experimental-enable-logs-route", options.experimental_enable_logs_route),
        ("experimental-enable-tasks-streaming-route", options.experimental_enable_tasks_streaming_route),
    ] {
        if on {
            all.push(format!("--{name}"));
        }
    }
    all
}
