"""Run SEOSled on loopback or restore a backup to a new workspace."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import errno
import secrets
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

from .config import APP_VERSION, ENGINE_VERSION, SOURCE, default_workspace, workspace_path
from .locks import FileLock, BusyError


@contextmanager
def bind_listener(port):
    """Reserve the real listening socket before touching workspace data."""
    if port != 0 and not 1024 <= port <= 65535:
        raise ValueError("port must be 0 (automatic) or between 1024 and 65535")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        elif sys.platform != "win32":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("127.0.0.1", port))
            listener.listen(128)
        except OSError as exc:
            if exc.errno == errno.EADDRINUSE or getattr(exc, "winerror", None) == 10048:
                raise ValueError(
                    f"Port {port} is already in use. Use the existing browser tab or "
                    "close the existing server. For a different workspace, use "
                    "--port 0 or another unused port. No process was stopped."
                ) from exc
            raise
        yield listener


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"SEOSled {APP_VERSION} (engine {ENGINE_VERSION})")
    parser.add_argument("--workspace", type=Path, default=default_workspace())
    parser.add_argument("--port", type=int, default=8765, help="Loopback port (0 selects an available port).")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--restore", type=Path, help="Restore backup into a new --workspace directory and exit.")
    args = parser.parse_args()
    try:
        if args.restore:
            from .backup import restore_backup
            path = restore_backup(args.restore, args.workspace)
            print("Restored workspace:", path)
            return 0
        with bind_listener(args.port) as listener:
            port = listener.getsockname()[1]
            if not (SOURCE/"ui"/"dist"/"index.html").is_file():
                raise ValueError("UI not built; run npm ci and npm run build in ui/")
            root = workspace_path(args.workspace)
            lock_path = (root/".server.lock").resolve()
            if lock_path.parent != root:
                raise ValueError("workspace owner lock must be inside the workspace")
            # Ownership is acquired before opening or migrating the catalog.
            # The app lifespan borrows the held lock; this context releases it
            # after normal shutdown, startup failure or a Python exception.
            with FileLock(lock_path) as owner_lock:
                from .catalog import Workspace
                from .api import create_app
                import uvicorn
                workspace = Workspace(root)
                token = secrets.token_urlsafe(32)
                app = create_app(workspace, token, port, owner_lock=owner_lock)
                config = uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False,
                                        proxy_headers=False, server_header=False, log_level="warning")
                server = uvicorn.Server(config)
                url = f"http://127.0.0.1:{port}/#session={token}"
                print(f"SEOSled {APP_VERSION} (engine {ENGINE_VERSION})", flush=True)
                print("SEOSled local workspace:", workspace.root, flush=True)
                print(f"Local address: http://127.0.0.1:{port}/", flush=True)
                if args.no_browser:
                    print("Open locally (private session URL):", url, flush=True)
                else:
                    def open_when_ready():
                        for _ in range(200):
                            if server.started:
                                webbrowser.open(url)
                                return
                            if server.should_exit:
                                return
                            time.sleep(0.1)
                    threading.Thread(target=open_when_ready, daemon=True).start()
                server.run(sockets=[listener])
                return 0 if server.started else 1
    except BusyError:
        print("SEOSled: This workspace is already open in another instance. "
              "Close that server before reopening the same workspace, or select "
              "a different --workspace. No process was stopped.", file=sys.stderr)
        return 2
    except (ValueError, OSError, ImportError) as exc:
        print("SEOSled:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
