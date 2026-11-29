"""Run SEOSled on loopback or restore a backup to a new workspace."""
from __future__ import annotations

import argparse
import secrets
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

from .config import SOURCE, default_workspace, workspace_path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace",type=Path,default=default_workspace())
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--restore",type=Path,help="Restore backup into a new --workspace directory and exit.")
    args=parser.parse_args()
    try:
        if args.restore:
            from .backup import restore_backup
            path=restore_backup(args.restore,args.workspace)
            print("Restored workspace:",path)
            return 0
        if not 1024<=args.port<=65535:
            raise ValueError("port must be between 1024 and 65535")
        from .catalog import Workspace
        from .api import create_app
        import uvicorn
        if not (SOURCE/"ui"/"dist"/"index.html").is_file():
            raise ValueError("UI not built; run npm ci and npm run build in ui/")
        workspace=Workspace(args.workspace)
        token=secrets.token_urlsafe(32)
        app=create_app(workspace,token,args.port)
        config=uvicorn.Config(app,host="127.0.0.1",port=args.port,access_log=False,
                              proxy_headers=False,server_header=False,log_level="warning")
        server=uvicorn.Server(config)
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1",args.port))
            listener.listen(128)
            url=f"http://127.0.0.1:{args.port}/#session={token}"
            print("SEOSled local workspace:",workspace.root,flush=True)
            if args.no_browser:
                print("Open locally (private session URL):",url,flush=True)
            else:
                def open_when_ready():
                    for _ in range(200):
                        if server.started:
                            webbrowser.open(url)
                            return
                        if server.should_exit:
                            return
                        time.sleep(0.1)
                threading.Thread(target=open_when_ready,daemon=True).start()
            server.run(sockets=[listener])
        return 0 if server.started else 1
    except (ValueError,OSError,ImportError) as exc:
        print("SEOSled:",exc,file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
