"""Run from the repo root after building minos:smoke."""

import subprocess
import time
from urllib.request import urlopen
from uuid import uuid4

name = "minos-" + uuid4().hex[:10]
db = name + "-db"
image = "minos:smoke"
origin = "https://127.0.0.1:3443"
# The app shares the temporary database's network namespace.
url = "postgresql+psycopg://postgres@127.0.0.1:5432/minos_e2e"
env = [
    "-e",
    "DATABASE_URL=" + url,
    "-e",
    "APP_ORIGIN=" + origin,
    "-e",
    "GOOGLE_CLIENT_ID=fixture",
    "-e",
    "GOOGLE_CLIENT_SECRET=fixture",
]


def docker(*args, data=None):
    result = subprocess.run(
        ["docker", *args], input=data, capture_output=True, text=True
    )
    if result.returncode:
        raise RuntimeError(f"Docker {args[0]} failed (exit {result.returncode})")
    return (result.stdout + (result.stderr if args[0] == "logs" else "")).strip()


def ready():
    for _ in range(60):
        try:
            with urlopen("http://127.0.0.1:3101/api/health", timeout=2) as response:
                if response.status == 200:
                    return
        except OSError:
            if docker("inspect", "-f", "{{.State.Running}}", name) != "true":
                raise RuntimeError("Server stopped before readiness") from None
            time.sleep(1)
    raise RuntimeError("Image did not become healthy")


def memory(stage):
    values = docker(
        "exec",
        name,
        "cat",
        "/sys/fs/cgroup/memory.current",
        "/sys/fs/cgroup/memory.peak",
    ).split()
    current, peak = [int(v) / 2**20 for v in values]
    print(f"{stage}: {current:.1f} MiB, peak {peak:.1f} MiB", flush=True)
    if peak > 400:
        raise RuntimeError("Peak above 400 MiB, stop for review")


def check():
    docker(
        "run",
        "--rm",
        image,
        "sh",
        "-ec",
        "test $(id -u) != 0 && test -z \"$(find /srv -name '.env*' "
        "-o -path '*/templates/private' -o -name e2e_app.py)\"",
    )
    for extra in [
        [],
        ["-e", "MINOS_ENV=local"],
        ["-e", "APP_ORIGIN=http://example.org"],
        ["-e", "DATABASE_URL=postgresql+psycopg://ep-pooler.example/test"],
    ]:
        try:
            docker(
                "run",
                "--rm",
                "--network",
                "none",
                *(env if extra else []),
                *extra,
                image,
            )
        except RuntimeError as error:
            if "exit 78" not in str(error):
                raise
        else:
            raise AssertionError("Invalid configuration accepted")
    docker(
        "run",
        "-d",
        "--rm",
        "--name",
        db,
        "-p",
        "127.0.0.1:3101:10000",
        "-e",
        "POSTGRES_HOST_AUTH_METHOD=trust",
        "-e",
        "POSTGRES_DB=minos_e2e",
        "postgres:18-alpine",
        "-c",
        "listen_addresses=127.0.0.1",
    )
    for _ in range(60):
        if (
            subprocess.run(
                ["docker", "exec", db, "pg_isready", "-h", "127.0.0.1"],
                capture_output=True,
            ).returncode
            == 0
        ):
            break
        time.sleep(1)
    # Hold a competing migration lock. The new instance must wait for it.
    sql = ["psql", "-U", "postgres", "-d", "minos_e2e", "-Atq"]
    with subprocess.Popen(
        ["docker", "exec", "-i", db, *sql],
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as holder:
        holder.stdin.write("SELECT pg_try_advisory_lock(731010);\n")
        holder.stdin.flush()
        assert holder.stdout.readline().strip() == "t"
        docker(
            "run",
            "-d",
            "--name",
            name,
            "--network",
            "container:" + db,
            "--memory=512m",
            "--memory-swap=512m",
            *env,
            image,
        )
        for _ in range(30):
            waiting = docker(
                "exec",
                db,
                *sql,
                "-c",
                "SELECT count(*) FROM pg_locks WHERE objid = 731010 AND NOT granted",
            )
            if waiting == "1":
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("Startup did not wait for the migration lock")
    ready()
    memory("idle")
    docker("exec", name, "mkdir", "/tmp/demo")
    docker("cp", "templates/demo-seed-library.json", name + ":/tmp/demo/")
    docker("exec", name, "python", "-m", "app.template_import", "/tmp/demo")
    token = docker(
        "exec",
        "-i",
        name,
        "python",
        "-",
        data="""
from app.auth import login
from app.clock import now
from app.db import engine
from app.tables import Account
from sqlalchemy.orm import Session
with Session(engine()) as db:
    chief = Account(email="chief@example.org", subject="fixture", role="Chief")
    db.add(chief)
    db.flush()
    token = login(db, chief, now())
    db.commit()
    print(token)
""",
    )
    with subprocess.Popen(
        ["node", "e2e/image.mjs"],
        cwd="apps/web",
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as browser:
        browser.stdin.write(token + "\n")
        browser.stdin.flush()
        if browser.stdout.readline().strip() != "live":
            raise RuntimeError("Browser setup failed")
        try:
            memory("two rooms")
            docker("restart", "-t", "5", name)
            ready()
            browser.stdin.write("ready\n")
            browser.stdin.flush()
            if browser.wait(timeout=90):
                raise RuntimeError("Browser recovery failed")
            memory("reconnected")
        finally:
            if browser.poll() is None:
                browser.kill()
    logs = docker("logs", name)
    assert not any(
        value in logs for value in [token, "callback-marker", "chief@example.org"]
    )
    # Next changes its process title. Identify it by executable instead.
    docker(
        "exec",
        name,
        "sh",
        "-ec",
        "for p in /proc/[0-9]*; do "
        'if [ "$(readlink "$p/exe")" = /usr/local/bin/node ]; '
        'then kill "${p##*/}"; exit 0; fi; done; exit 1',
    )
    assert docker("wait", name) != "0"


if __name__ == "__main__":
    try:
        check()
    finally:
        for container in [name, db]:
            if docker("ps", "-aq", "--filter", "name=^/" + container + "$"):
                docker("rm", "-fv", container)
