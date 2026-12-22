"""Single-instance production entry point."""

import os
import re
import signal
import subprocess
import sys
import time


def migrate():
    from alembic import command
    from alembic.config import Config
    from sqlalchemy.engine import make_url

    env = os.environ
    try:
        url = make_url(env["DATABASE_URL"])
        if (
            env["MINOS_ENV"] != "production"
            or not re.fullmatch(r"https://[a-zA-Z0-9.-]+(:[0-9]+)?", env["APP_ORIGIN"])
            or not env["GOOGLE_CLIENT_ID"].strip()
            or not env["GOOGLE_CLIENT_SECRET"].strip()
            or url.drivername != "postgresql+psycopg"
            or not url.host
            or "-pooler" in url.host.lower()
            or "host" in url.query
            or "service" in url.query
        ):
            raise ValueError
    except Exception:
        sys.exit("Invalid production configuration")

    config = Config("alembic.ini")
    config.attributes["startup"] = True
    try:
        command.upgrade(config, "head")
    except Exception as error:
        # Driver exceptions can include connection details.
        sys.exit(f"Migration failed ({type(error).__name__})")


def stop(*_):
    raise SystemExit(0)


def serve():
    signal.signal(signal.SIGTERM, stop)
    children = []
    try:
        api = subprocess.Popen(
            [
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
                "--workers",
                "1",
                "--no-access-log",
                # Next's proxy keeps idle connections for 5 s (Node's agent
                # default). Uvicorn also closed them after 5 s, so the proxy
                # could reuse one Uvicorn was closing. Outlive the proxy.
                "--timeout-keep-alive",
                "65",
            ]
        )
        children.append(api)
        web = subprocess.Popen(
            ["/usr/local/bin/node", "server.js"],
            cwd="/srv/web",
            env={
                "HOSTNAME": "0.0.0.0",
                "PORT": os.environ["PORT"],
                "NODE_ENV": "production",
                "NEXT_TELEMETRY_DISABLED": "1",
            },
        )
        children.append(web)
        while all(child.poll() is None for child in children):
            time.sleep(0.25)
        sys.exit("A server exited unexpectedly")
    finally:
        for child in children:
            child.terminate()
        for child in children:
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    if sys.argv[1:] == ["migrate"]:
        migrate()
    elif subprocess.call([sys.executable, __file__, "migrate"]):
        sys.exit(78)
    else:
        serve()
