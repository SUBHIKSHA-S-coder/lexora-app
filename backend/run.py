"""
Start the Lexora API.

    python run.py              # http://127.0.0.1:8000
    python run.py --reload     # restart on code changes (needs the 'watchfiles' package to be loadable)
    python run.py --port 8001

Uses uvicorn's pure-Python HTTP parser and event loop, so it also runs on machines where
Windows Smart App Control blocks compiled extensions such as httptools or watchfiles.
"""
import argparse

import uvicorn

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Run the Lexora API")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--reload", action="store_true")
    a = ap.parse_args()
    uvicorn.run("app.main:app", host=a.host, port=a.port, reload=a.reload,
                http="h11", loop="asyncio", ws="none", log_level="info")
