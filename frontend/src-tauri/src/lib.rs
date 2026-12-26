use std::net::TcpStream;
use std::path::{Path, PathBuf};
use std::process::{Child, Command};
use std::sync::Mutex;
use tauri::{AppHandle, Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

struct BackendProcess(Mutex<Option<Child>>);

fn is_port_open(port: u16) -> bool {
    TcpStream::connect(("127.0.0.1", port)).is_ok()
}

fn find_backend_main() -> Option<PathBuf> {
    let mut candidates = Vec::new();
    if let Ok(cwd) = std::env::current_dir() {
        candidates.push(cwd.join("backend").join("main.py"));
        if let Some(parent) = cwd.parent() {
            candidates.push(parent.join("backend").join("main.py"));
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            candidates.push(dir.join("backend").join("main.py"));
            candidates.push(dir.join("..").join("backend").join("main.py"));
            candidates.push(dir.join("..").join("..").join("backend").join("main.py"));
            candidates.push(dir.join("..").join("..").join("..").join("backend").join("main.py"));
        }
    }
    candidates.into_iter().find(|p| p.is_file())
}

fn spawn_backend_if_needed() -> Option<Child> {
    if is_port_open(8000) {
        return None;
    }
    let main_py = find_backend_main()?;
    let backend_dir = main_py.parent()?;

    let mut cmd = Command::new("python");
    cmd.arg("main.py").current_dir(backend_dir);

    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x08000000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }

    cmd.spawn().ok()
}

#[tauri::command]
fn trash_project_folder(folder: String) -> Result<(), String> {
    let resolved = PathBuf::from(&folder)
        .canonicalize()
        .map_err(|e| format!("Invalid folder path: {e}"))?;
    if resolved.parent().is_none() {
        return Err("Cannot remove a drive root".into());
    }
    if !resolved.is_dir() {
        return Err("Invalid project folder".into());
    }
    let config_path = resolved.join("config.json");
    let source_dir = resolved.join("source");
    if !config_path.is_file() || !source_dir.is_dir() {
        return Err("Invalid project folder (missing config.json or source/)".into());
    }
    trash::delete(&resolved).map_err(|e| format!("Failed to move folder to Trash: {e}"))
}

#[tauri::command]
fn copy_file_safe(source: String, destination: String) -> Result<(), String> {
    let src = Path::new(&source);
    let dst = Path::new(&destination);
    if let (Ok(s_canon), Ok(d_canon)) = (src.canonicalize(), dst.canonicalize()) {
        if s_canon == d_canon {
            return Ok(());
        }
    }
    if let Some(parent) = dst.parent() {
        std::fs::create_dir_all(parent).map_err(|e| format!("Failed to create directory: {e}"))?;
    }
    std::fs::copy(src, dst)
        .map(|_| ())
        .map_err(|e| format!("Failed to copy file: {e}"))
}

#[tauri::command]
fn open_live_overlay(app: AppHandle) -> Result<bool, String> {
    if let Some(win) = app.get_webview_window("live-overlay") {
        let _ = win.set_focus();
        return Ok(true);
    }
    WebviewWindowBuilder::new(&app, "live-overlay", WebviewUrl::App("overlay.html".into()))
        .title("Maya-san Live OCR")
        .inner_size(680.0, 220.0)
        .decorations(false)
        .transparent(true)
        .always_on_top(true)
        .resizable(true)
        .shadow(false)
        .build()
        .map_err(|e| format!("Failed to open overlay window: {e}"))?;
    Ok(true)
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let child = spawn_backend_if_needed();

    let app = tauri::Builder::default()
        .manage(BackendProcess(Mutex::new(child)))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![
            trash_project_folder,
            copy_file_safe,
            open_live_overlay,
        ])
        .build(tauri::generate_context!())
        .expect("error while building Maya-san TL Tauri application");

    app.run(|app_handle, event| {
        if matches!(event, RunEvent::Exit) {
            if let Some(state) = app_handle.try_state::<BackendProcess>() {
                if let Ok(mut guard) = state.0.lock() {
                    if let Some(mut proc) = guard.take() {
                        let _ = proc.kill();
                    }
                }
            }
        }
    });
}
