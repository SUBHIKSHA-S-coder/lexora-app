"""
app/cli.py - administration commands

    python -m app.cli migrate                     # bring the database to the latest schema
    python -m app.cli create-admin                # interactive: first (or another) administrator
    python -m app.cli create-admin --email a@b.com --name "Priya" --password '...'
    python -m app.cli create-admin --role senior_admin   # can also grant the senior role and decide every level
    python -m app.cli list-admins                 # emails and roles of the administrator accounts (never passwords)
    python -m app.cli reset-password --email a@b.com    # forgotten password: asks for a new one twice
    python -m app.cli seed-demo --password "..."  # OPTIONAL: demo departments + employee accounts
    python -m app.cli backup                      # consistent copy of the SQLite database
    python -m app.cli status                      # schema revision and row counts
    python -m app.cli embed                       # index documents for semantic search (EMBED_PROVIDER=ollama)
"""
import argparse
import getpass
import sqlite3
import sys

from sqlalchemy import func, select

from app.config import settings
from app.core.logging import configure_logging
from app.database.base import utcnow
from app.database.connection import session_scope
from app.database.migrate import current_revision, upgrade_to_head
from app.database.models import ALL_MODELS, Role
from app.database.schemas import _strong
from app.core.errors import AppError
from app.services.auth_service import console_reset_password, create_user


def cmd_migrate(_):
    upgrade_to_head()
    print(f"Schema at revision {current_revision()}")


def _new_password(given: str | None) -> str:
    """Typed twice and never echoed, unless given on the command line (scripts)."""
    pw = given or getpass.getpass("New password (8+ chars, letters and numbers): ")
    if not given and getpass.getpass("Type it again: ") != pw:
        sys.exit("The two passwords do not match. Nothing was changed.")
    try:
        _strong(pw)
    except ValueError as e:
        sys.exit(f"Password rejected: {e}")
    return pw


def cmd_create_admin(a):
    email = a.email or input("Admin email: ").strip()
    name = a.name or input("Full name: ").strip()
    pw = _new_password(a.password)
    upgrade_to_head()
    try:
        with session_scope() as db:
            # create_user refuses an email that already exists: an account is never silently overwritten.
            u = create_user(db, name=name, email=email, password=pw, role=a.role, department=a.department)
            print(f"{Role.LABEL[a.role]} {u.email} created (id {u.id}).")
    except AppError as e:
        sys.exit(f"Not created: {e.message} To change that account's password use: python -m app.cli reset-password --email {email}")


def cmd_list_admins(_):
    from app.database.models import User
    with session_scope() as db:
        rows = db.scalars(select(User).where(User.role.in_(Role.ADMINS)).order_by(User.id)).all()
        if not rows:
            print("No administrator accounts yet. Create one: python -m app.cli create-admin")
        for u in rows:
            print(f"  {u.email:<36} {Role.LABEL[u.role]:<14} {'active' if u.is_active else 'deactivated'}")


def cmd_reset_password(a):
    pw = _new_password(a.password)
    try:
        with session_scope() as db:
            u = console_reset_password(db, a.email, pw)
            print(f"Password changed for {u.email}. All of its sessions were signed out.")
    except AppError as e:
        sys.exit(f"Not changed: {e.message}")


def cmd_seed_demo(a):
    """Explicit, opt-in demo accounts - never created automatically."""
    upgrade_to_head()
    pw = a.password
    try:
        _strong(pw)
    except ValueError as e:
        sys.exit(f"Password rejected: {e}")
    from app.repositories.users import DepartmentRepository, UserRepository
    people = [("R J Jaya Dharshani", "jaya@lexora-demo.in", "Finance"), ("S Subhiksha", "subhiksha@lexora-demo.in", "Human Resources")]
    with session_scope() as db:
        for dep in ("Finance", "Human Resources", "Legal", "Operations", "Procurement"):
            DepartmentRepository(db).get_or_create(dep)
        for name, email, dep in people:
            if UserRepository(db).by_email(email) is None:
                create_user(db, name=name, email=email, password=pw, role=Role.EMPLOYEE, department=dep)
                print(f"Employee {email} created")
    print("Done. These are demo accounts: deactivate or delete them before real use.")


def cmd_backup(_):
    if not settings.is_sqlite:
        sys.exit("For PostgreSQL use pg_dump.")
    src = settings.db_url.replace("sqlite:///", "")
    dest = settings.backup_dir / f"lexora_{utcnow():%Y%m%d_%H%M%S}.db"
    with sqlite3.connect(src) as s, sqlite3.connect(dest) as d:
        s.backup(d)                     # online, consistent copy even while the app is running
    print(f"Backup written to {dest}")


def cmd_embed(a):
    """Index documents for the assistant's semantic search (EMBED_PROVIDER=ollama)."""
    from sqlalchemy import select
    from app.database.connection import session_scope
    from app.database.models import Document
    from app.services.assistant import embeddings
    from app.services.assistant.retrieval import index_documents
    if not embeddings.enabled():
        print("EMBED_PROVIDER is not set to 'ollama' in .env; nothing to do.")
        return
    done = 0
    with session_scope() as db:
        ids = db.scalars(select(Document.id).where(Document.deleted_at.is_(None)).order_by(Document.id)).all()
        for i in range(0, len(ids), 32):
            batch = db.scalars(select(Document).where(Document.id.in_(ids[i:i + 32]))).unique().all()
            done += index_documents(db, list(batch))
            db.commit()
            print(f"  {min(i + 32, len(ids))}/{len(ids)} checked, {done} embedded")
    print(f"Done: {done} document(s) embedded with {settings.embed_model}.")


def cmd_status(_):
    print(f"Database: {settings.db_url}")
    print(f"Schema revision: {current_revision() or 'not migrated'}")
    with session_scope() as db:
        for m in ALL_MODELS:
            print(f"  {m.__tablename__:<24} {db.scalar(select(func.count()).select_from(m)):>8}")


def main():
    configure_logging()
    p = argparse.ArgumentParser(prog="python -m app.cli", description="Lexora administration")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate").set_defaults(fn=cmd_migrate)
    c = sub.add_parser("create-admin")
    for flag in ("--email", "--name", "--password"):
        c.add_argument(flag)
    c.add_argument("--department", default="Administration")
    c.add_argument("--role", choices=list(Role.ADMINS), default=Role.ADMIN)
    c.set_defaults(fn=cmd_create_admin)
    sub.add_parser("list-admins").set_defaults(fn=cmd_list_admins)
    r = sub.add_parser("reset-password", help="set a new password for an account (server console only)")
    r.add_argument("--email", required=True)
    r.add_argument("--password", help="omit to be asked (recommended: keeps it out of shell history)")
    r.set_defaults(fn=cmd_reset_password)
    s = sub.add_parser("seed-demo")
    s.add_argument("--password", required=True, help="password for the demo employee accounts")
    s.set_defaults(fn=cmd_seed_demo)
    sub.add_parser("backup").set_defaults(fn=cmd_backup)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("embed", help="index documents for the assistant's semantic search").set_defaults(fn=cmd_embed)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
