//! The one server that all tests of a run share, each with indexes of its own.

use std::sync::LazyLock;
use std::time::{Duration, Instant};

use serde_json::Value;

use crate::external::{seconds, Process};
use crate::Error;

static SERVER: LazyLock<Process> = LazyLock::new(|| {
    // The program makes its database in its working directory, which goes away with it.
    let arguments = ["--no-analytics", "--max-indexing-threads", "2", "--experimental-contains-filter"];
    Process::start(&arguments.map(str::to_owned)).unwrap()
});

thread_local! {
    static RUNTIME: tokio::runtime::Runtime =
        tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
}

fn request(method: &str, path: &str, body: Option<Value>) -> Result<Value, Error> {
    let headers = vec![("content-type".to_owned(), b"application/json".to_vec())];
    let body = body.map(|body| body.to_string().into());
    let request = SERVER.request(method, path, headers, body);
    let answer = RUNTIME.with(|runtime| runtime.block_on(request));
    let value = serde_json::from_slice(&answer.body).unwrap_or_default();
    match answer.status {
        200..300 => Ok(value),
        _ => Err(Error::from_answer(&value)),
    }
}

pub fn get(path: &str) -> Result<Value, Error> {
    request("GET", path, None)
}

pub fn post(path: &str, body: Value) -> Result<Value, Error> {
    request("POST", path, Some(body))
}

pub fn patch(path: &str, body: Value) -> Result<Value, Error> {
    request("PATCH", path, Some(body))
}

/// Waits for the task in an answer.
pub fn run(answer: Result<Value, Error>) -> Result<(), Error> {
    let answer = answer?;
    let path = format!("/tasks/{}", answer["taskUid"]);
    let deadline = Instant::now() + seconds("SIC_TASK_SECONDS", 60);
    let mut pause = Duration::from_millis(2);
    while Instant::now() < deadline {
        let task = get(&path)?;
        match task["status"].as_str() {
            Some("succeeded") => return Ok(()),
            Some("failed") => return Err(Error::from_answer(&task["error"])),
            _ => std::thread::sleep(pause),
        }
        pause = (pause * 2).min(Duration::from_millis(100));
    }
    panic!("{path} doesn't finish");
}
