"""
app.py - start Lexora with one command, from this folder:

    python app.py              set up what is missing, then run backend + frontend at http://127.0.0.1:8000
    python app.py --rebuild    also rebuild the frontend (after changing frontend code)
    python app.py --port 8001  another port

What it does, each step only when needed:
  1. backend/.venv      created with Python 3.12+ and the packages installed (first run: several minutes)
  2. backend/.env       created from .env.example with a fresh random JWT_SECRET
  3. frontend/dist      the React app built once (needs Node.js); the backend serves it, so one window is enough
  4. database           migrated to the latest schema (existing data is kept)
  5. server             started; the browser opens at the app

It never deletes anything. Press Ctrl+C to stop the server.
"""
import argparse
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND, FRONTEND = ROOT / "backend", ROOT / "frontend"
VENV = BACKEND / ".venv"
WINDOWS = os.name == "nt"
VPY = VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")


def step(msg):
    print(f"\n==> {msg}", flush=True)


def run(cmd, cwd=BACKEND, env=None):
    print("    $ " + " ".join(str(c) for c in cmd), flush=True)
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, env={**os.environ, **(env or {})})
    if r.returncode:
        sys.exit(f"\nStopped: the command above failed (exit code {r.returncode}). Fix the message above and run "
                 f"'python app.py' again; finished steps are skipped.")


def base_python() -> list[str]:
    """A Python 3.12+ to create the venv with (numpy 2.5 needs 3.12 or newer)."""
    if sys.version_info >= (3, 12) and not os.environ.get("VIRTUAL_ENV"):
        return [sys.executable]
    if WINDOWS and shutil.which("py"):
        for v in ("3.14", "3.13", "3.12"):
            if subprocess.run(["py", f"-{v}", "-c", "1"], capture_output=True).returncode == 0:
                return ["py", f"-{v}"]
    if sys.version_info >= (3, 12):
        return [sys.executable]
    sys.exit("Python 3.12 or newer is needed. Install it from python.org, then run 'python app.py' again.")


def venv_ready() -> bool:
    """The venv exists, is Python 3.12+, and its packages import (an earlier install may have stopped halfway)."""
    if not VPY.exists():
        return False
    check = "import sys; assert sys.version_info >= (3, 12); import fastapi, sqlalchemy, sklearn, numpy, fitz, docx"
    return subprocess.run([str(VPY), "-c", check], cwd=BACKEND, capture_output=True).returncode == 0


def ensure_venv():
    if venv_ready():
        return
    if VPY.exists():
        old = subprocess.run([str(VPY), "-c", "import sys; print(sys.version_info >= (3, 12))"],
                             capture_output=True, text=True).stdout.strip()
        if old == "False":
            sys.exit("backend/.venv uses Python older than 3.12. Delete the backend\\.venv folder and run "
                     "'py app.py' again; it will be created with a newer Python.")
        step("Finishing the package install in backend/.venv (an earlier install did not complete)")
    else:
        step("Creating backend/.venv and installing packages (first run only, a few minutes)")
        run([*base_python(), "-m", "venv", VENV])
    run([VPY, "-m", "pip", "install", "--upgrade", "pip"])
    run([VPY, "-m", "pip", "install", "-r", "requirements.txt"])
    if WINDOWS:
        # Windows Smart App Control blocks SQLAlchemy's compiled parts: use its plain-Python version instead
        run([VPY, "-m", "pip", "install", "--no-binary", "sqlalchemy", "--force-reinstall", "--no-deps", "sqlalchemy"],
            env={"DISABLE_SQLALCHEMY_CEXT": "1"})


def ensure_env():
    env = BACKEND / ".env"
    if env.exists():
        return
    step("Creating backend/.env with a new random JWT_SECRET")
    text = (BACKEND / ".env.example").read_text(encoding="utf-8")
    lines = [f"JWT_SECRET={secrets.token_urlsafe(48)}" if l.startswith("JWT_SECRET=") else l for l in text.splitlines()]
    env.write_text("\n".join(lines) + "\n", encoding="utf-8")


def newest(folder: Path) -> float:
    return max((p.stat().st_mtime for p in folder.rglob("*") if p.is_file()), default=0)


def ensure_frontend(rebuild: bool):
    dist = FRONTEND / "dist" / "index.html"
    stale = dist.exists() and newest(FRONTEND / "src") > dist.stat().st_mtime
    if dist.exists() and not rebuild and not stale:
        return
    npm = shutil.which("npm.cmd" if WINDOWS else "npm") or shutil.which("npm")
    if npm is None:
        if dist.exists():
            print("    Node.js not found: using the existing build.")
            return
        sys.exit("Node.js is needed once to build the frontend. Install the LTS version from nodejs.org, "
                 "then run 'python app.py' again.")
    step("Building the frontend" + (" (source changed)" if stale else ""))
    if not (FRONTEND / "node_modules").is_dir():
        run([npm, "ci" if (FRONTEND / "package-lock.json").exists() else "install"], cwd=FRONTEND)
    run([npm, "run", "build"], cwd=FRONTEND)


def main():
    ap = argparse.ArgumentParser(description="Set up and start Lexora")
    ap.add_argument("--rebuild", action="store_true", help="rebuild the frontend")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()

    ensure_venv()
    ensure_env()
    ensure_frontend(a.rebuild)
    step("Bringing the database up to date")
    run([VPY, "-m", "app.cli", "migrate"])
    admins = subprocess.run([str(VPY), "-m", "app.cli", "list-admins"], cwd=BACKEND, capture_output=True, text=True)
    if "No administrator accounts" in admins.stdout:
        print("\n    No administrator yet. In another window, from the backend folder, run:\n"
              "    .venv\\Scripts\\python -m app.cli create-admin --role senior_admin "
              "--email you@example.com --name \"Your Name\" --password \"Choose@Password1\"")

    url = f"http://127.0.0.1:{a.port}"
    step(f"Starting Lexora at {url}   (Ctrl+C to stop)")
    if not a.no_browser:
        threading.Thread(target=lambda: (time.sleep(3), webbrowser.open(url)), daemon=True).start()
    try:
        subprocess.run([str(VPY), "run.py", "--port", str(a.port)], cwd=BACKEND)
    except KeyboardInterrupt:
        pass
    print("Lexora stopped.")


if __name__ == "__main__":
    main()
