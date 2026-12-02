"""The `forge` command. Stage 0: `forge serve` runs the web app.

Kept tiny on purpose; later stages add subcommands (ingest a JD, score, tailor…).
"""

from __future__ import annotations

import argparse
import getpass

from .config import settings


class DateError(ValueError):
    pass


def discover_run(owner: int, date: str | None = None) -> dict:
    """UC-11 S2.4: queue today's source check for one owner. The idempotency key makes a second run on the same
    (UTC) date return the same task. The worker runs it: `python -m forge_resume.workspace_worker run`."""
    from datetime import datetime, timezone

    from . import workspace_handlers, workspace_ops as ops

    workspace_handlers.register_all()
    day = date or datetime.now(timezone.utc).date().isoformat()
    try:
        day = datetime.strptime(day, "%Y-%m-%d").date().isoformat()
    except ValueError as error:
        raise DateError(day) from error
    task, _created = ops.enqueue(owner, "discovery.daily_check", [], f"discover:{owner}:{day}")
    return task


def main() -> None:
    parser = argparse.ArgumentParser(prog="forge", description="forge_resume — tailor a resume, honestly.")
    sub = parser.add_subparsers(dest="command")

    bootstrap = sub.add_parser("bootstrap", help="Provision the first owner locally from a private terminal.")
    bootstrap.add_argument("--username", required=True, help="First owner username (password is prompted, never a CLI argument).")

    serve = sub.add_parser("serve", help="Run the web app.")
    serve.add_argument("--host", default=settings.host)
    serve.add_argument("--port", type=int, default=settings.port)
    serve.add_argument("--reload", action="store_true", help="Auto-reload on code changes (dev).")

    migrate = sub.add_parser("migrate-reviews",
                             help="Migrate one legacy user's review files into Resume Studio drafts (UC-01).")
    migrate.add_argument("--legacy-user", type=int, required=True, help="Legacy user id (folder data/reviews/<id>).")
    migrate.add_argument("--owner", type=int, required=True, help="Workspace owner id that receives the records.")
    migrate.add_argument("--dry-run", action="store_true", help="Report what would happen; write nothing.")

    migrate_profile = sub.add_parser("migrate-profile",
                                     help="Migrate one legacy user's profile and work-graph into staged Career Evidence (UC-02).")
    migrate_profile.add_argument("--legacy-user", type=int, required=True, help="Legacy user id (profiles row / work_graph_<id>.json).")
    migrate_profile.add_argument("--owner", type=int, required=True, help="Workspace owner id that receives the records.")
    migrate_profile.add_argument("--dry-run", action="store_true", help="Report what would happen; write nothing.")

    migrate_proofcv = sub.add_parser("migrate-proofcv",
                                     help="Bring proofcv cards, bullets, tracker and master résumés into the workspace (UC-04).")
    migrate_proofcv.add_argument("--path", required=True, help="proofcv checkout folder.")
    migrate_proofcv.add_argument("--owner", type=int, required=True, help="Workspace owner id that receives the records.")
    migrate_proofcv.add_argument("--exclude-company", action="append", default=[], help="Tracker company to leave out (repeatable).")
    migrate_proofcv.add_argument("--dry-run", action="store_true", help="Report what would happen; write nothing.")

    migrate_skills = sub.add_parser("migrate-skills",
                                    help="Map free-text skills on facts and concepts to the skill registry (UC-13).")
    migrate_skills.add_argument("--owner", type=int, required=True, help="Workspace owner id.")
    migrate_skills.add_argument("--dry-run", action="store_true", help="Report what would happen; write nothing.")

    discover = sub.add_parser("discover-run", help="Queue today's check of your registered job sources (UC-11).")
    discover.add_argument("--owner", type=int, required=True, help="Workspace owner id.")
    discover.add_argument("--date", default=None, help="YYYY-MM-DD (default: today, UTC).")

    args = parser.parse_args()

    if args.command == "discover-run":
        import json

        from . import auth, workspace_store as store
        if auth.get_user(args.owner) is None:
            parser.error(f"no owner with id {args.owner}")
        try:
            task = discover_run(args.owner, args.date)
        except DateError:
            parser.error("--date must be a date written YYYY-MM-DD")
        except store.DomainError as error:
            parser.error(f"the check was not queued: {error.detail}")
        print(json.dumps(task, ensure_ascii=False, indent=2))
    elif args.command == "migrate-skills":
        import json

        from . import workspace_skills
        print(json.dumps(workspace_skills.migrate(args.owner, dry_run=args.dry_run), ensure_ascii=False, indent=2))
    elif args.command == "migrate-proofcv":
        import json

        from . import legacy_proofcv
        report = legacy_proofcv.migrate_proofcv(args.owner, args.path, dry_run=args.dry_run,
                                                exclude_companies=args.exclude_company)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.command == "migrate-profile":
        import json

        from . import legacy_profile
        report = legacy_profile.migrate_profile(args.owner, args.legacy_user, dry_run=args.dry_run)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.command == "migrate-reviews":
        import json

        from . import legacy_reviews
        report = legacy_reviews.migrate_reviews(args.owner, args.legacy_user, dry_run=args.dry_run)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.command == "bootstrap":
        from . import auth
        if auth.count_users():
            parser.error("owner already exists; no second bootstrap allowed")
        password = getpass.getpass("New owner password: ")
        confirmation = getpass.getpass("Confirm password: ")
        if password != confirmation:
            parser.error("passwords do not match")
        try:
            user = auth.bootstrap_owner(args.username, password)
        except ValueError as error:
            parser.error(str(error))
        print(f"Local owner created: {user.username} (id {user.id})")
    elif args.command == "serve":
        import uvicorn

        uvicorn.run("forge_resume.main:app", host=args.host, port=args.port, reload=args.reload, proxy_headers=False)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
