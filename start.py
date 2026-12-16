"""Install and run the YOG Universe learning library on this computer."""

import argparse
import hashlib
import json
import os
import platform
import socket
import sqlite3
import subprocess
import sys
import threading
import venv
import webbrowser
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
REQUIREMENTS = BACKEND / "requirements.lock"
HOST = "127.0.0.1"
DEFAULT_PORT = 8765


def default_data_directory():
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"]) / "YOG Universe"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "YOG Universe"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "yog-universe"


@contextmanager
def exclusive_lock(path, busy_message):
    # Native locks release automatically after a crash, even if the file remains.
    with path.open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError(busy_message) from exc
        yield


def runtime_directory(data):
    identity = f"{sys.base_prefix}\n{sys.version_info[:3]}\n".encode()
    fingerprint = hashlib.sha256(identity + REQUIREMENTS.read_bytes()).hexdigest()[:16]
    tag = sys.implementation.cache_tag
    return data / "runtime" / f"{tag}-{platform.machine()}-{fingerprint}"


def install_runtime(runtime, wheelhouse):
    python = runtime / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    ready = runtime / "installed"
    if python.is_file() and ready.is_file():
        return python
    print("Installing the YOG Universe runtime. This may take a few minutes.", flush=True)
    venv.EnvBuilder(with_pip=True).create(runtime)
    cmd = [str(python), "-m", "pip", "--disable-pip-version-check", "install", "--only-binary=:all:"]
    if wheelhouse:
        cmd.extend(["--no-index", "--find-links", str(wheelhouse)])
    subprocess.run([*cmd, "-r", str(REQUIREMENTS)], check=True)
    subprocess.run([str(python), "-m", "pip", "--disable-pip-version-check", "check"], check=True)
    ready.touch()
    return python


def backup_before_upgrade(database):
    if not database.is_file():
        return
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config()
    config.set_main_option("script_location", str(BACKEND / "migrations").replace("%", "%%"))
    scripts = ScriptDirectory.from_config(config)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as source:
        table = source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='alembic_version'").fetchone()
        if not table:
            if source.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                raise RuntimeError("This database has tables without a migration history. Choose a separate --data-dir.")
            return
        row = source.execute("SELECT version_num FROM alembic_version").fetchone()
        if not row:
            return
        revision = row[0]
        if revision == scripts.get_current_head():
            return
        if revision not in {item.revision for item in scripts.walk_revisions()}:
            raise RuntimeError("This app cannot read the database revision. Use a compatible YOG Universe release.")
        with NamedTemporaryFile(dir=database.parent, prefix="before-upgrade-", suffix=".sqlite3", delete=False) as temp:
            backup = Path(temp.name)
        try:
            destination = sqlite3.connect(backup)
            try:
                source.backup(destination)
            finally:
                destination.close()
        except BaseException:
            backup.unlink(missing_ok=True)
            raise
        print(f"Saved a database backup before upgrading: {backup}", flush=True)


def database_url(path):
    return "sqlite:///" + path.as_uri() + "?uri=true"


def prepare_library(database):
    from app.cli import migrate
    from app.db import make_engine

    print("Preparing your local learning materials…", flush=True)
    os.environ["YOG_UNIVERSE_DATABASE_URL"] = database_url(database)
    engine = make_engine(database_url(database))
    try:
        migrate(engine)
    finally:
        engine.dispose()
    result = subprocess.run([sys.executable, "-m", "app.cli", "seed-public-content"],
                            cwd=BACKEND, stdout=subprocess.PIPE, text=True, encoding="utf-8", check=True)
    counts = json.loads(result.stdout)
    print(f"Ready: {counts['k12_guidance']['units']} K–12 units and "
          f"{counts['catalog']['courses_total']:,} course references.", flush=True)


def import_library(source, database):
    if database.exists():
        raise RuntimeError("This profile already has a database. Choose an unused --data-dir to import a copy.")
    with NamedTemporaryFile(dir=database.parent, prefix="import-", suffix=".sqlite3", delete=False) as tmp:
        staged = Path(tmp.name)
    try:
        with (
            closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original,
            closing(sqlite3.connect(staged)) as target,
        ):
            original.backup(target)
            if not target.execute("SELECT version_num FROM alembic_version").fetchone():
                raise RuntimeError("The selected database has no migration history.")
            if target.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or target.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("The selected database failed its integrity check.")
        prepare_library(staged)
        # Only a completely prepared import becomes the active profile.
        staged.replace(database)
    finally:
        staged.unlink(missing_ok=True)
    os.environ["YOG_UNIVERSE_DATABASE_URL"] = database_url(database)


def create_admin():
    print("Choose a new email identifier and name for the administrator of this copy.")
    email = input("Email: ").strip()
    name = input("Display name: ").strip()
    if not name or not email:
        raise RuntimeError("Enter an email and display name to create an administrator.")
    subprocess.run([sys.executable, "-m", "app.cli", "create-admin", "--email", email, "--name", name],
                   cwd=BACKEND, check=True)


def launch_server(listener, port, open_browser):
    import uvicorn

    url = f"http://{HOST}:{port}/k12/"

    class LocalServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets)
            if self.started:
                print(f"Open {url}\nKeep this window open while learning. Press Ctrl+C to stop.", flush=True)
                if open_browser:
                    threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()

    config = uvicorn.Config("app.main:create_app", factory=True, host=HOST, port=port,
                            proxy_headers=False, access_log=False, log_level="warning")
    server = LocalServer(config)
    server.run(sockets=[listener])
    if not server.started:
        raise RuntimeError("The local learning server could not start.")


def run_local(args, data):
    # The downloaded app always serves its own files and private, per-user database.
    os.chdir(BACKEND)
    sys.path.insert(0, str(BACKEND))
    database = data / "learning.sqlite3"
    os.environ.update({
        "YOG_UNIVERSE_ENV": "development",
        "YOG_UNIVERSE_ALLOW_SELF_REGISTRATION": "1" if args.allow_registration else "0",
        "YOG_UNIVERSE_CONTENT_DIRECTORY": str(BACKEND / "data"),
        "YOG_UNIVERSE_MIGRATIONS_DIR": str(BACKEND / "migrations"),
        "YOG_UNIVERSE_LEARNING_APP_DIRECTORY": str(ROOT / "frontend" / "dist"),
        "YOG_UNIVERSE_TRUSTED_HOSTS": "localhost,127.0.0.1",
        "YOG_UNIVERSE_ALLOWED_ORIGINS": f"http://{HOST}:{args.port}",
    })
    busy = "YOG Universe is already open for this profile. Close its launcher before restarting."
    with exclusive_lock(data / "app.lock", busy), socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if not args.setup_only:
            opt = socket.SO_EXCLUSIVEADDRUSE if os.name == "nt" else socket.SO_REUSEADDR
            listener.setsockopt(socket.SOL_SOCKET, opt, 1)
            try:
                listener.bind((HOST, args.port))
            except OSError as exc:
                raise RuntimeError(f"Could not use {HOST}:{args.port}. Close the other service or choose --port.") from exc
        if args.import_db:
            import_library(args.import_db, database)
        else:
            backup_before_upgrade(database)
            prepare_library(database)
        if args.create_admin:
            create_admin()
        print(f"Local profile: {data}", flush=True)
        if not args.setup_only:
            launch_server(listener, args.port, not args.no_browser)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=default_data_directory(),
                        help="Location for this user's SQLite database and private runtime")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Loopback port (default 8765)")
    parser.add_argument("--no-browser", action="store_true", help="Print the local URL without opening a browser")
    parser.add_argument("--setup-only", action="store_true", help="Install the runtime and prepare the library, then exit")
    parser.add_argument("--allow-registration", action="store_true",
                        help="Allow new learners to create accounts on this installation for this run")
    parser.add_argument("--create-admin", action="store_true", help="Create a local administrator before opening the library")
    parser.add_argument("--import-db", type=Path, help="Copy and upgrade an existing school SQLite database into an empty profile")
    parser.add_argument("--wheelhouse", type=Path, help="Install from local dependency wheels for an offline first setup")
    args = parser.parse_args()
    if not (3, 12) <= sys.version_info[:2] <= (3, 14):
        parser.exit(2, "Install CPython 3.12, 3.13 or 3.14, then start YOG Universe again.\n")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    data = args.data_dir.expanduser().resolve()
    if args.import_db:
        args.import_db = args.import_db.expanduser().resolve()
    os.umask(0o077)
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    runtime = runtime_directory(data)
    if Path(sys.prefix).resolve() == runtime:
        run_local(args, data)
        return 0
    with exclusive_lock(data / "install.lock", "Another launcher is preparing this profile. Try again after setup finishes."):
        python = install_runtime(runtime, args.wheelhouse)
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONNOUSERSITE": "1"}
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    argv = [str(python), str(Path(__file__).resolve()), *sys.argv[1:]]
    if os.name == "posix":
        os.execve(python, argv, env)
    return subprocess.call(argv, env=env)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, sqlite3.Error, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"YOG Universe could not finish: {exc}")
    except KeyboardInterrupt:
        sys.exit(0)
