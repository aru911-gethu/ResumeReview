"""The `forge` command. Stage 0: `forge serve` runs the web app.

Kept tiny on purpose; later stages add subcommands (ingest a JD, score, tailor…).
"""

from __future__ import annotations

import argparse

from .config import settings


def main() -> None:
    parser = argparse.ArgumentParser(prog="forge", description="forge_resume — tailor a resume, honestly.")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="Run the web app.")
    serve.add_argument("--host", default=settings.host)
    serve.add_argument("--port", type=int, default=settings.port)
    serve.add_argument("--reload", action="store_true", help="Auto-reload on code changes (dev).")

    args = parser.parse_args()

    if args.command == "serve":
        import uvicorn

        uvicorn.run("forge_resume.main:app", host=args.host, port=args.port, reload=args.reload)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
