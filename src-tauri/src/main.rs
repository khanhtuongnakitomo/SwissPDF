#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde_json::{json, Value};
use std::collections::{HashMap, HashSet};
use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::Mutex;
use tauri::{Manager, State};

#[derive(Default)]
struct Session {
    outputs: Mutex<HashSet<PathBuf>>,
    active_job: tokio::sync::Mutex<()>,
    preview_dir: Mutex<Option<tempfile::TempDir>>,
}

fn runtime_paths() -> Result<(PathBuf, PathBuf), String> {
    let executable = std::env::current_exe().map_err(|e| e.to_string())?;
    let app = executable.parent().ok_or("Cannot locate the app folder.")?;
    let candidates = [(app.join("runtime/python.exe"), app.join("engine/worker.py"))];
    for (python, worker) in candidates {
        if python.is_file() && worker.is_file() { return Ok((python, worker)); }
    }
    #[cfg(debug_assertions)]
    {
        let project = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..");
        let python = project.join(".venv/Scripts/python.exe");
        let worker = project.join("engine/worker.py");
        if python.is_file() && worker.is_file() { return Ok((python, worker)); }
    }
    Err("Cannot find the local document engine. Keep SwissPDF.exe together with its runtime and engine folders.".into())
}

fn worker(request: Value) -> Result<Value, String> {
    let (python, script) = runtime_paths()?;
    let mut command = Command::new(python);
    command.arg("-I").arg("-B").arg(&script)
        .current_dir(script.parent().ok_or("Missing engine directory.")?)
        .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let mut child = command.spawn().map_err(|e| format!("Could not start the document engine: {e}"))?;
    let input = serde_json::to_vec(&request).map_err(|e| e.to_string())?;
    let written = child.stdin.take().ok_or("Cannot send the job to the document engine.")?.write_all(&input);
    if let Err(error) = written {
        let _ = child.kill();
        let _ = child.wait();
        return Err(format!("Could not send the job: {error}"));
    }
    let output = child.wait_with_output().map_err(|e| e.to_string())?;
    if !output.status.success() {
        return Err(format!("The document engine stopped unexpectedly ({}).", output.status));
    }
    let reply: Value = serde_json::from_slice(&output.stdout).map_err(|_| "The document engine returned an unreadable response.")?;
    if reply.get("ok") == Some(&Value::Bool(true)) { Ok(reply["value"].clone()) }
    else { Err(reply["error"].as_str().unwrap_or("The operation failed.").to_owned()) }
}

async fn run(request: Value) -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(move || worker(request)).await.map_err(|e| e.to_string())?
}

#[tauri::command]
async fn catalog() -> Result<Value, String> { run(json!({"action":"catalog"})).await }

#[tauri::command]
async fn preview_file(state: State<'_, Session>, file: String, page: u32) -> Result<Value, String> {
    let cache = {
        let mut directory = state.preview_dir.lock().map_err(|_| "Cannot access the preview folder.")?;
        if directory.is_none() {
            *directory = Some(tempfile::Builder::new().prefix("swisspdf-preview-").tempdir().map_err(|e| e.to_string())?);
        }
        directory.as_ref().map(|d| d.path().to_path_buf())
    };
    run(json!({"action":"preview", "file":file, "page":page, "cache":cache})).await
}

#[tauri::command]
async fn process_job(state: State<'_, Session>, op: String, files: Vec<String>,
                     opts: HashMap<String, String>, destination: String) -> Result<Value, String> {
    let _job = state.active_job.try_lock().map_err(|_| "A job is already running.")?;
    let response = run(json!({"action":"run","op":op,"files":files,"opts":opts,"destination":destination})).await?;
    let outputs = response["files"].as_array().ok_or("Missing output paths.")?;
    let mut known = state.outputs.lock().map_err(|_| "Unable to access the result list.")?;
    known.extend(outputs.iter().filter_map(Value::as_str).map(PathBuf::from));
    Ok(response)
}

#[tauri::command]
async fn open_path(state: State<'_, Session>, path: String, reveal: bool) -> Result<(), String> {
    let path = PathBuf::from(path);
    if !state.outputs.lock().map_err(|_| "Unable to access the result list.")?.contains(&path) {
        return Err("Choose a result from this session.".into());
    }
    if !path.is_file() { return Err("This result was moved or deleted.".into()); }
    let target = if reveal { path.parent().ok_or("No containing folder.")? } else { path.as_path() };
    open::that_detached(target).map_err(|e| format!("Could not open the result: {e}"))
}

#[tauri::command]
async fn edit_document(path: String) -> Result<Value, String> {
    run(json!({"action":"edit","file":path})).await
}

#[tauri::command]
async fn new_document(kind: String) -> Result<Value, String> {
    run(json!({"action":"new","kind":kind})).await
}

fn main() {
    tauri::Builder::default()
        .manage(Session::default())
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::Destroyed = event {
                if let Ok(mut cache) = window.state::<Session>().preview_dir.lock() { cache.take(); }
            }
        })
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![catalog, process_job, preview_file, open_path, edit_document, new_document])
        .run(tauri::generate_context!())
        .expect("Unable to start SwissPDF");
}

