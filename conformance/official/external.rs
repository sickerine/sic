//! Runs a search engine as a separate process and talks to it over HTTP.
//!
//! `SIC_BINARY` names the program. Each [`Process`] has a port and a folder of its own and is
//! killed when it's dropped, or when the test process ends in any way at all.
//!
//! Every request and its answer is printed, so that a failing test shows them.

use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::fs::{File, OpenOptions};
use std::io::Read as _;
use std::net::{Ipv4Addr, SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use http_body_util::{BodyExt as _, Full};
use hyper::body::Bytes;
use hyper::client::conn::http1::{handshake, SendRequest};
use hyper_util::rt::TokioIo;
use tempfile::TempDir;

/// How much of a body is printed.
const PRINTED: usize = 20_000;

/// Reads a number of seconds from the environment.
pub fn seconds(name: &str, default: u64) -> Duration {
    Duration::from_secs(std::env::var(name).ok().and_then(|s| s.parse().ok()).unwrap_or(default))
}

pub struct Process {
    child: Mutex<Child>,
    // The watcher in `start` waits for this to close.
    lifeline: Option<ChildStdin>,
    log: PathBuf,
    pub address: SocketAddr,
    _port: Port,
    _dir: TempDir,
}

impl Process {
    /// Starts the program and waits until `/health` answers. The error is what the program said.
    pub fn start(arguments: &[String]) -> Result<Process, String> {
        let binary = std::env::var("SIC_BINARY").expect("SIC_BINARY must name the program to test");
        let mut last = String::new();
        for _ in 0..3 {
            match Self::start_once(&binary, arguments) {
                Err(error) if error.contains("in use") => last = error,
                other => return other,
            }
        }
        Err(last)
    }

    fn start_once(binary: &str, arguments: &[String]) -> Result<Process, String> {
        let port = Port::take();
        let dir = TempDir::new().unwrap();
        let log = dir.path().join("log");
        let output = File::create(&log).unwrap();
        // The shell turns into the program, after leaving a watcher behind that kills it once our
        // end of the pipe closes.
        let mut command = Command::new("/bin/sh");
        command
            .arg("-c")
            .arg(r#"exec 3<&0; (exec >/dev/null 2>&1; read x <&3; kill -9 $$) & exec "$@" 3<&- </dev/null"#)
            .arg("sh")
            .arg(binary)
            .args(arguments)
            .arg("--http-addr")
            .arg(format!("127.0.0.1:{}", port.number))
            .current_dir(dir.path())
            .env("TMPDIR", dir.path())
            .stdin(Stdio::piped())
            .stdout(output.try_clone().unwrap())
            .stderr(output);
        for (name, _) in std::env::vars_os() {
            if name.to_string_lossy().starts_with("MEILI_") {
                command.env_remove(name);
            }
        }
        if let Ok(strategy) = std::env::var("SIC_MATCHING") {
            if !strategy.is_empty() {
                command.arg(strategy);
            }
        }
        // One at a time, or else another server would inherit our end of the pipe.
        static SPAWN: Mutex<()> = Mutex::new(());
        let mut child = {
            let _turn = SPAWN.lock().unwrap();
            command.spawn().unwrap()
        };
        let process = Process {
            lifeline: child.stdin.take(),
            child: Mutex::new(child),
            log,
            address: SocketAddr::from((Ipv4Addr::LOCALHOST, port.number)),
            _port: port,
            _dir: dir,
        };
        let deadline = Instant::now() + seconds("SIC_START_SECONDS", 20);
        while !process.healthy() {
            if let Some(status) = process.child.lock().unwrap().try_wait().unwrap() {
                return Err(format!("the server stopped ({status}): {}", process.log_tail()));
            }
            if Instant::now() > deadline {
                return Err(format!("the server doesn't answer /health: {}", process.log_tail()));
            }
            std::thread::sleep(Duration::from_millis(3));
        }
        println!("=== started 127.0.0.1:{} {}", process.address.port(), arguments.join(" "));
        Ok(process)
    }

    fn healthy(&self) -> bool {
        use std::io::Write as _;
        let Ok(mut stream) = TcpStream::connect(self.address) else { return false };
        stream.set_read_timeout(Some(Duration::from_secs(5))).unwrap();
        let request = b"GET /health HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n";
        let mut answer = [0; 12];
        stream.write_all(request).is_ok()
            && stream.read_exact(&mut answer).is_ok()
            && answer.ends_with(b"200")
    }

    fn log_tail(&self) -> String {
        let log = String::from_utf8_lossy(&std::fs::read(&self.log).unwrap_or_default()).into_owned();
        let lines: Vec<_> = log.lines().collect();
        lines[lines.len().saturating_sub(15)..].join("\n")
    }

    /// Sends a request as it is and returns the whole answer. Panics when there is none.
    pub async fn request(
        &self,
        method: &str,
        uri: &str,
        headers: Vec<(String, Vec<u8>)>,
        body: Option<Bytes>,
    ) -> Answer {
        check_time();
        let shown = body.clone().unwrap_or_default();
        let limit = seconds("SIC_REQUEST_SECONDS", 60);
        let answer = tokio::time::timeout(limit, self.send(method, uri, &headers, body)).await;
        let answer = match answer {
            Ok(Ok(answer)) => answer,
            failed => {
                println!(">>> {method} {uri}\n{}", printable(&shown));
                let why = match failed {
                    Ok(Err(error)) => error,
                    _ => format!("no answer in {} seconds", limit.as_secs()),
                };
                let status = self.child.lock().unwrap().try_wait().unwrap();
                let state = status.map_or("still runs".into(), |status| format!("stopped, {status}"));
                panic!("{method} {uri} got no answer: {why}\nthe server {state}: {}", self.log_tail());
            }
        };
        if !still_waiting(method, uri, &answer) {
            println!(">>> {method} {uri}\n{}", printable(&shown));
            println!("<<< {}\n{}", answer.status, printable(&answer.body));
        }
        answer
    }

    async fn send(
        &self,
        method: &str,
        uri: &str,
        headers: &[(String, Vec<u8>)],
        body: Option<Bytes>,
    ) -> Result<Answer, String> {
        // A kept connection can have been closed by the other side since. Nothing was read from it
        // then, and we try once more on a new one.
        let kept = CONNECTIONS.with_borrow_mut(|all| all.get_mut(&self.address)?.pop());
        if let Some(mut connection) = kept {
            if connection.ready().await.is_ok() {
                if let Ok(answer) = self.send_on(connection, method, uri, headers, body.clone()).await {
                    return Ok(answer);
                }
            }
        }
        let stream = tokio::net::TcpStream::connect(self.address).await.map_err(|e| e.to_string())?;
        stream.set_nodelay(true).unwrap();
        let (connection, driver) =
            handshake::<_, Full<Bytes>>(TokioIo::new(stream)).await.map_err(|e| e.to_string())?;
        tokio::spawn(driver);
        self.send_on(connection, method, uri, headers, body).await
    }

    async fn send_on(
        &self,
        mut connection: SendRequest<Full<Bytes>>,
        method: &str,
        uri: &str,
        headers: &[(String, Vec<u8>)],
        body: Option<Bytes>,
    ) -> Result<Answer, String> {
        let mut request = hyper::Request::builder()
            .method(method)
            .uri(uri)
            .header("host", self.address.to_string());
        for (name, value) in headers {
            if !name.eq_ignore_ascii_case("content-length") && !name.eq_ignore_ascii_case("host") {
                request = request.header(name.as_str(), value.as_slice());
            }
        }
        let request = request.body(Full::new(body.unwrap_or_default())).map_err(|e| e.to_string())?;
        let response = connection.send_request(request).await.map_err(|e| format!("{e:?}"))?;
        let (head, body) = response.into_parts();
        let body = body.collect().await.map_err(|e| format!("{e:?}"))?.to_bytes();
        CONNECTIONS.with_borrow_mut(|all| all.entry(self.address).or_default().push(connection));
        let headers = head
            .headers
            .iter()
            .map(|(name, value)| (name.to_string(), value.as_bytes().to_vec()))
            .collect();
        Ok(Answer { status: head.status.as_u16(), headers, body })
    }
}

impl Drop for Process {
    fn drop(&mut self) {
        let child = self.child.get_mut().unwrap();
        let _ = child.kill();
        drop(self.lifeline.take());
        let _ = child.wait();
    }
}

#[derive(Debug, Clone)]
pub struct Answer {
    pub status: u16,
    #[allow(dead_code)] // milli's tests don't look at them
    pub headers: Vec<(String, Vec<u8>)>,
    pub body: Bytes,
}

thread_local! {
    // A test is a thread with a runtime of its own, and so connections can't be shared by tests.
    static CONNECTIONS: RefCell<HashMap<SocketAddr, Vec<SendRequest<Full<Bytes>>>>> = RefCell::default();
    static STARTED: Cell<Option<Instant>> = const { Cell::new(None) };
}

/// Ends a test that waits for something that never happens.
#[allow(dead_code)] // milli's tests only wait for answers
pub async fn in_time(test: impl std::future::Future<Output = ()>) {
    let limit = seconds("SIC_TEST_SECONDS", 120);
    // On the heap, because some tests are too large for the stack.
    if tokio::time::timeout(limit, Box::pin(test)).await.is_err() {
        panic!("the test took more than {} seconds", limit.as_secs());
    }
}

/// The same for tests that wait in a loop and aren't asynchronous.
fn check_time() {
    let started = STARTED.get().unwrap_or_else(Instant::now);
    STARTED.set(Some(started));
    let limit = seconds("SIC_TEST_SECONDS", 120);
    assert!(started.elapsed() < limit, "the test took more than {} seconds", limit.as_secs());
}

/// Whether this is the answer to a question about a task that isn't done, asked in a loop.
fn still_waiting(method: &str, uri: &str, answer: &Answer) -> bool {
    method == "GET"
        && uri.starts_with("/tasks/")
        && [&b"\"status\":\"enqueued\""[..], b"\"status\":\"processing\""]
            .iter()
            .any(|status| answer.body.windows(status.len()).any(|part| part == *status))
}

fn printable(body: &[u8]) -> String {
    match std::str::from_utf8(body) {
        Ok(text) if text.len() <= PRINTED => text.to_owned(),
        Ok(text) => {
            let end = (0..=PRINTED).rev().find(|&i| text.is_char_boundary(i)).unwrap();
            format!("{}... ({} bytes)", &text[..end], text.len())
        }
        Err(_) => format!("({} bytes that aren't text)", body.len()),
    }
}

/// A port nobody else has: a lock on a file named after it keeps other test runs away, and the
/// range is below the one that the system picks from.
struct Port {
    number: u16,
    _lock: File,
}

impl Port {
    fn take() -> Port {
        let locks = Path::new("/tmp/sic-ports");
        std::fs::create_dir_all(locks).unwrap();
        loop {
            let random = uuid::Uuid::new_v4().as_u128();
            let number = 20_000 + (random % 25_000) as u16;
            let path = locks.join(number.to_string());
            let Ok(lock) = OpenOptions::new().create(true).append(true).open(path) else { continue };
            if lock.try_lock().is_ok() && TcpListener::bind((Ipv4Addr::LOCALHOST, number)).is_ok() {
                return Port { number, _lock: lock };
            }
        }
    }
}
