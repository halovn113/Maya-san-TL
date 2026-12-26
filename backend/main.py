"""
NovelFlow AI — Backend application.

FastAPI server with WebSocket bridge, SQLite persistence,
and modular AI orchestration pipeline.
"""

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from api.router import api_router
from database.connection import Database, get_db
from orchestration.project_manager import get_project_manager
from orchestration.import_service import get_import_service
from director.ai_provider import AiConfig, create_provider

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("novelflow")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown lifecycle."""
    logger.info("Starting Maya-san TL backend...")
    db = await get_db()
    await db.initialize_schema()
    logger.info("Database ready")
    from orchestration.global_config import CONFIG_PATH
    from usage.pricing import set_user_overrides, refresh_fetched_prices
    try:
        # Read the raw JSON directly: pricing_overrides is an extra key that
        # AiConfig.from_dict/to_dict drops, so load_global_config() would lose it.
        if CONFIG_PATH.exists():
            import json as _json
            raw = _json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            set_user_overrides(raw.get("pricing_overrides", {}))
    except Exception as e:
        logger.warning("Failed to load pricing overrides: %s", e)
    # Refresh the auto pricing table in the background (network-safe; falls back
    # to cache/bundle on failure). Don't block startup on it.
    import asyncio as _asyncio
    _asyncio.create_task(refresh_fetched_prices())
    # Auto-load VietPhrase dictionary if available
    try:
        from local_engine.vietphrase.loader import load, _VP_FILE
        if _VP_FILE.exists():
            load()
            from local_engine.vietphrase.loader import entry_count
            logger.info(f"VietPhrase dictionary loaded ({entry_count()} entries)")
    except Exception:
        logger.info("VietPhrase dictionary not available (download in Settings)")
    # Startup check for engine updates (non-blocking)
    try:
        from local_engine.version_checker import check_updates
        result = await check_updates()
        if result.get("pypi_update_available"):
            logger.info(
                f"llama-cpp-python update available: "
                f"{result['installed']} → {result['pypi_latest']}"
            )
    except Exception:
        logger.debug("Engine update check skipped")

    yield
    await db.close()
    # Safety cleanup: remove temp sessions older than 7 days
    import time, shutil
    from orchestration.session_store import _TEMP_DIR
    if _TEMP_DIR.exists():
        for session_dir in _TEMP_DIR.iterdir():
            if session_dir.is_dir():
                age = time.time() - session_dir.stat().st_mtime
                if age > 7 * 86400:
                    shutil.rmtree(session_dir, ignore_errors=True)
    logger.info("Maya-san TL backend stopped")


app = FastAPI(
    title="Maya-san TL",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://tauri.localhost",
        "https://tauri.localhost",
        "tauri://localhost",
        "file://",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Surface unhandled errors with the real message AND CORS headers. Without this, an
# uncaught exception is returned by Starlette's outermost middleware and never passes
# back through CORSMiddleware, so the browser misreports a 500 as a "CORS policy" error.
@app.exception_handler(Exception)
async def _unhandled_exception(request, exc):
    from fastapi.responses import JSONResponse
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    # Error responses bypass CORSMiddleware (they're generated outside it), so the
    # browser masks a real 500 as a CORS error. Echo the request Origin back so the
    # actual error message reaches the frontend.
    origin = request.headers.get("origin")
    headers = {}
    if origin:
        headers["Access-Control-Allow-Origin"] = origin
        headers["Access-Control-Allow-Credentials"] = "true"
        headers["Vary"] = "Origin"
    return JSONResponse(
        status_code=500,
        content={"detail": f"{type(exc).__name__}: {exc}"},
        headers=headers,
    )


app.include_router(api_router)


# ─── WebSocket Message Handler ──────────────────────────────

async def handle_ws_message(websocket: WebSocket, msg: dict, pm, importer) -> dict | None:
    """Route WebSocket messages to appropriate handlers."""
    msg_type = msg.get("type")
    payload = msg.get("payload", {})

    try:
        match msg_type:
            case "project:list":
                projects = await pm.list_projects()
                return {"type": "project:list", "payload": {"projects": projects}}

            case "project:open":
                path = payload.get("path", "")
                project = await pm.open_project(path)
                if project:
                    return {"type": "project:opened", "payload": {"project": project}}
                return {"type": "error", "payload": {"message": "No valid project at path"}}

            case "project:create":
                project = await pm.create_project(
                    name=payload.get("name", "Untitled"),
                    root_path=payload.get("path", ""),
                    source_lang=payload.get("source_lang", ""),
                    target_lang=payload.get("target_lang", "vi"),
                    metadata=payload.get("metadata", {}),
                )
                return {"type": "project:created", "payload": {"project": project}}

            case "memory:read":
                content = await pm.read_memory_file(
                    payload["project_id"], payload["memory_type"]
                )
                return {
                    "type": "memory:content",
                    "payload": {
                        "project_id": payload["project_id"],
                        "memory_type": payload["memory_type"],
                        "content": content or "",
                    },
                }

            case "memory:update":
                await pm.update_memory_file(
                    payload["project_id"],
                    payload["memory_type"],
                    payload.get("content", ""),
                )
                return {
                    "type": "memory:updated",
                    "payload": {
                        "project_id": payload["project_id"],
                        "memory_type": payload["memory_type"],
                    },
                }

            case "session:create":
                session = await pm.create_session(
                    payload["project_id"],
                    payload.get("source_path"),
                )
                return {"type": "session:created", "payload": {"session": session}}

            case "import:file":
                project = await pm.get_project(payload["project_id"])
                if not project:
                    return {"type": "error", "payload": {"message": "Project not found"}}
                result = importer.import_file(
                    payload["file_path"], project["root_path"]
                )
                return {"type": "import:completed", "payload": result}

            case "import:list":
                project = await pm.get_project(payload["project_id"])
                if not project:
                    return {"type": "error", "payload": {"message": "Project not found"}}
                files = importer.list_source_files(project["root_path"])
                return {"type": "import:files", "payload": {"files": files}}

            case "import:chunks":
                project = await pm.get_project(payload["project_id"])
                if not project:
                    return {"type": "error", "payload": {"message": "Project not found"}}
                chunks = importer.load_chunks(
                    project["root_path"], payload["file_id"]
                )
                return {"type": "import:chunks", "payload": chunks}

            case "director:status":
                project = await pm.get_project(payload["project_id"])
                if not project:
                    return {"type": "error", "payload": {"message": "Project not found"}}
                from pathlib import Path
                config_path = Path(project["root_path"]) / "config.json"
                ai_config = AiConfig()
                if config_path.exists():
                    try:
                        import json as _json
                        data = _json.loads(config_path.read_text(encoding="utf-8"))
                        ai_config = AiConfig.from_dict(data.get("ai", {}))
                    except Exception:
                        pass
                provider = create_provider(ai_config)
                connected = await provider.check_connection()
                return {
                    "type": "director:status",
                    "payload": {
                        "connected": connected,
                        "provider": ai_config.provider,
                        "model": ai_config.model,
                    },
                }

            case "translate:progress":
                from orchestration.session_manager import SessionManager as SM
                project = await pm.get_project(payload["project_id"])
                if not project:
                    return {"type": "error", "payload": {"message": "Project not found"}}
                sm = SM(Path(project["root_path"]))
                sessions = sm.list_sessions()
                if sessions:
                    progress = sm.get_progress(sessions[0]["id"])
                    return {"type": "translate:progress", "payload": progress}
                return {"type": "translate:progress", "payload": {"progress": 0, "status": "no_sessions"}}

            case _:
                return {"type": "echo", "payload": msg}

    except Exception as e:
        logger.exception(f"WS handler error for {msg_type}")
        return {"type": "error", "payload": {"message": str(e), "request_type": msg_type}}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    logger.info("WebSocket client connected")

    # Register connection
    connections: set[WebSocket] = getattr(app.state, "ws_connections", set())
    connections.add(websocket)
    app.state.ws_connections = connections

    pm = await get_project_manager()
    importer = get_import_service()

    try:
        while True:
            data = await websocket.receive_text()
            msg = json.loads(data)
            logger.debug(f"WS received: {msg.get('type')}")

            response = await handle_ws_message(websocket, msg, pm, importer)
            if response:
                await websocket.send_text(json.dumps(response))
    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected")
    finally:
        connections.discard(websocket)


# ─── Serve built SPA (web deploy) ───────────────────────────
# When a built frontend is present (copied to backend/static in the Docker
# image), serve it from the same origin as the API — no CORS, relative /api.
# Mounted LAST so /api and /ws routes still take precedence. Dev (Vite on 5173)
# has no static dir, so this is a no-op locally.
_STATIC_DIR = Path(__file__).resolve().parent / "static"
if _STATIC_DIR.exists():
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=str(_STATIC_DIR), html=True), name="spa")
    logger.info("Serving SPA from %s", _STATIC_DIR)


if __name__ == "__main__":
    import os
    import uvicorn

    # Hosts (Render/Fly/HF Spaces) inject the port via env; default 8000 locally.
    port = int(os.environ.get("PORT", "8000"))
    reload = os.environ.get("UVICORN_RELOAD", "0") == "1"
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=reload)
