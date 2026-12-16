"""Local operator commands; never exposed through an unauthenticated endpoint."""
import argparse
import getpass
import json
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import select, update

from app.auth import normalize_email
from app.config import Settings, env
from app.db import make_engine, make_session_factory
from app.models import AuditEvent, AuthSession, User, now
from app.rewards import audit_ledger
from app.security import hash_password


def migrate(engine=None):
    config = Config()
    directory = Path(env("MIGRATIONS_DIR", str(Path(__file__).resolve().parent.parent / "migrations")))
    if not directory.exists():
        directory = Path.cwd() / "migrations"
    config.set_main_option("script_location", str(directory).replace("%", "%%"))
    if engine is not None:
        config.attributes["engine"] = engine
    command.upgrade(config, "head")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="Apply versioned schema migrations")
    commands.add_parser("seed-public-content", help="Import the bundled public catalog and original quant mentoring material")
    admin = commands.add_parser("create-admin", help="Create operator account; refuses an existing email")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    admin.add_argument("--organization", default="platform-operators")
    role = commands.add_parser("grant-role", help="Grant role after operator verifies identity and organization")
    role.add_argument("--email", required=True)
    role.add_argument("--role", required=True, choices=["learner", "teacher", "reviewer", "admin"])
    role.add_argument("--organization", required=True)
    reset = commands.add_parser("reset-password", help="Verified operator recovery; revokes all sessions")
    reset.add_argument("--email", required=True)
    commands.add_parser("audit", help="Reconcile ledger and issuance caps")
    catalog = commands.add_parser("import-curriculum", help="Import pinned public course references and state source directories")
    catalog.add_argument("--directory", type=Path, default=Path("data/curriculum"))
    graph = commands.add_parser("sync-curriculum-ceg", help="Synchronize the imported public catalog with a dedicated CEG database")
    graph.add_argument("--graph", type=Path, required=True)
    graph.add_argument("--ceg-source", type=Path, default=Path("../../CEG"))
    graph.add_argument("--release", default="nces-sced-13.0")
    mentor = commands.add_parser("import-mentoring", help="Import original statistics, CFA-oriented and CQF-oriented learning material")
    mentor.add_argument("--directory", type=Path, default=Path("data/quant"))
    mentor_graph = commands.add_parser("sync-mentoring-ceg", help="Record original quant knowledge points and source hashes in CEG")
    mentor_graph.add_argument("--graph", type=Path, required=True)
    mentor_graph.add_argument("--ceg-source", type=Path, default=Path("../../CEG"))
    pathway_graph = commands.add_parser("sync-pathways-ceg", help="Publish School and Quant content in one public CEG; no learner records")
    pathway_graph.add_argument("--graph", type=Path, default=Path("data/ceg/pathways.sqlite3"))
    pathway_graph.add_argument("--ceg-source", type=Path, default=Path("../../CEG"))
    args = parser.parse_args()
    settings = Settings()
    settings.validate()
    engine = make_engine(settings.database_url)
    if args.command == "migrate":
        migrate(engine)
        print("Database migrations applied.")
        return
    with make_session_factory(engine).begin() as db:
        if args.command == "seed-public-content":
            from app.curriculum import import_catalog
            from app.k12 import load_guidance, validate_catalog_links
            from app.mentor import import_mentoring
            from app.socratic import load_bank
            directory = Path(env("CONTENT_DIRECTORY", "data")).resolve()
            catalog = import_catalog(db, directory / "curriculum")
            mentoring = import_mentoring(db, directory / "quant")
            guidance = load_guidance(directory)
            validate_catalog_links(db, guidance)
            socratic = load_bank(directory)
            print(json.dumps({"catalog": catalog, "mentoring": mentoring,
                              "k12_guidance": {"grades": len(guidance["grades"]), "units": len(guidance["units"]),
                                               "questions": sum(len(unit["questions"]) for unit in guidance["units"]),
                                               "content_hash": guidance["content_hash"]},
                              "socratic_practice": {"skills": len(socratic["skills"]), "questions": len(socratic["questions"]),
                                                     "content_hash": socratic["content_hash"]}}, indent=2))
            return
        if args.command == "import-mentoring":
            from app.mentor import import_mentoring
            print(json.dumps(import_mentoring(db, args.directory), indent=2))
            return
        if args.command == "import-curriculum":
            from app.curriculum import import_catalog
            print(json.dumps(import_catalog(db, args.directory), indent=2))
            return
        if args.command in {"sync-curriculum-ceg", "sync-mentoring-ceg", "sync-pathways-ceg"}:
            import runpy
            import sys

            from app.curriculum import sync_graph
            source = args.ceg_source.resolve()
            bootstrap = source / "scripts" / "bootstrap.py"
            if not bootstrap.is_file():
                parser.error("CEG source checkout required; set --ceg-source to its local path")
            for module in runpy.run_path(str(bootstrap))["MODULE_PATHS"]:
                sys.path.insert(0, str(source / module))
            sys.path.insert(0, str(source))
            if args.command == "sync-pathways-ceg":
                from app.pathway_graph import sync_pathways_graph
                result = sync_pathways_graph(db, args.graph)
            elif args.command == "sync-mentoring-ceg":
                from app.mentor_graph import sync_mentoring_graph
                result = sync_mentoring_graph(db, args.graph)
            else:
                result = sync_graph(db, args.graph, args.release)
            print(json.dumps(result, indent=2))
            return
        if args.command == "audit":
            print(json.dumps(audit_ledger(db), indent=2))
            return
        email = normalize_email(args.email)
        user = db.scalar(select(User).where(User.email == email).with_for_update())
        if args.command == "create-admin":
            if user is not None:
                parser.error("Account already exists; use grant-role after identity verification")
            password = env("ADMIN_PASSWORD", "") or getpass.getpass("New admin password (15–128 characters): ")
            if not 15 <= len(password) <= 128:
                parser.error("Password must have 15–128 characters")
            user = User(email=email, display_name=args.name[:100], password_hash=hash_password(password), roles=["learner", "admin"], organization=args.organization.strip().casefold())
            db.add(user)
            db.flush()
        elif user is None:
            parser.error("No account with that email")
        elif args.command == "grant-role":
            if not args.organization.strip() or len(args.organization) > 100:
                parser.error("A verified organization of 1–100 characters is required")
            user.roles = sorted(set(user.roles + [args.role]))
            user.organization = args.organization.strip().casefold()
            db.execute(update(AuthSession).where(AuthSession.user_id == user.id).values(revoked_at=now()))
        elif args.command == "reset-password":
            password = env("ADMIN_PASSWORD", "") or getpass.getpass("New password (15–128 characters): ")
            if not 15 <= len(password) <= 128:
                parser.error("Password must have 15–128 characters")
            user.password_hash = hash_password(password)
            db.execute(update(AuthSession).where(AuthSession.user_id == user.id).values(revoked_at=now()))
        db.add(AuditEvent(actor_id=user.id, action="operator." + args.command, resource_id=user.id,
                          details={"via": "local_cli", "roles": user.roles, "organization": user.organization}))
        print(f"{args.command} completed for {email}; operator action audited.")


if __name__ == "__main__":
    main()
