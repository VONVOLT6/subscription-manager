#!/usr/bin/env python
"""Setup and maintenance commands.

Everything needed to go from a fresh clone to a running application:

    python manage.py doctor          diagnose the connection, step by step
    python manage.py init-db         create the database and apply the schema
    python manage.py init-db --seed  ...and load the demo data
    python manage.py seed            load the demo data on its own
    python manage.py new-secret      print a SECRET_KEY for .env
    python manage.py reset-db        drop everything and rebuild (destructive)

Written as a plain argparse script rather than Flask CLI commands so that
``doctor`` still works when the app itself cannot start, which is exactly when
it is needed.
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
from pathlib import Path

import pymysql
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
SQL_DIR = ROOT / "sql"
ENV_FILE = ROOT / ".env"
ENV_EXAMPLE = ROOT / ".env.example"

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
RESET = "\033[0m"


def _supports_colour() -> bool:
    return sys.stdout.isatty() and os.name != "nt" or os.getenv("FORCE_COLOR") == "1"


def _paint(text: str, colour: str) -> str:
    return f"{colour}{text}{RESET}" if _supports_colour() else text


def ok(message: str) -> None:
    print(f"  {_paint('OK', GREEN)}    {message}")


def fail(message: str) -> None:
    print(f"  {_paint('FAIL', RED)}  {message}")


def warn(message: str) -> None:
    print(f"  {_paint('WARN', YELLOW)}  {message}")


def settings() -> dict:
    """Read connection settings from .env, falling back to sensible defaults."""
    load_dotenv(ENV_FILE)
    return {
        "host": os.getenv("MYSQL_HOST", "localhost"),
        "port": int(os.getenv("MYSQL_PORT", "3306")),
        "user": os.getenv("MYSQL_USER", "root"),
        "password": os.getenv("MYSQL_PASSWORD", ""),
        "database": os.getenv("MYSQL_DB", "subscription_management"),
    }


def connect(with_database: bool = True) -> pymysql.connections.Connection:
    """Connect to MySQL, optionally without selecting a database.

    ``init-db`` has to connect before the database exists, which is why the
    server-only mode is needed.
    """
    config = settings()
    kwargs = {
        "host": config["host"],
        "port": config["port"],
        "user": config["user"],
        "password": config["password"],
        "charset": "utf8mb4",
        "connect_timeout": 5,
        "autocommit": True,
    }
    if with_database:
        kwargs["database"] = config["database"]
    return pymysql.connect(**kwargs)


def run_sql_file(path: Path, with_database: bool = True) -> int:
    """Execute every statement in a .sql file.

    PyMySQL sends one statement per call, so the file is split on semicolons.
    That is fine for these files, which contain no stored routines or triggers
    where a semicolon could appear inside a statement body.
    """
    sql = path.read_text(encoding="utf-8")
    statements = [s.strip() for s in sql.split(";") if s.strip()]

    connection = connect(with_database=with_database)
    executed = 0
    try:
        with connection.cursor() as cursor:
            for statement in statements:
                cursor.execute(statement)
                executed += 1
    finally:
        connection.close()
    return executed


# ------------------------------------------------------------- commands


def cmd_doctor(_args: argparse.Namespace) -> int:
    """Check each part of the setup in order and say what to fix."""
    config = settings()
    print("\nChecking your setup\n")

    if ENV_FILE.exists():
        ok(f".env found at {ENV_FILE}")
    else:
        warn(f"No .env file. Using defaults. Copy {ENV_EXAMPLE.name} to .env to change them.")

    if not os.getenv("SECRET_KEY"):
        warn("SECRET_KEY is not set. A random one is used per run, so sessions "
             "drop on restart. Fix with:  python manage.py new-secret")
    else:
        ok("SECRET_KEY is set")

    print(f"\n  Target: {config['user']}@{config['host']}:{config['port']}"
          f"/{config['database']}\n")

    # Step 1: is the server there at all?
    try:
        connection = connect(with_database=False)
    except pymysql.err.OperationalError as exc:
        code = exc.args[0] if exc.args else 0
        if code in (1044, 1045):
            fail("MySQL is running but refused the login.")
            print("\n  Check MYSQL_USER and MYSQL_PASSWORD in .env.\n")
        else:
            fail(f"Cannot reach MySQL at {config['host']}:{config['port']}.")
            print("\n  Start it with:  docker compose up -d")
            print("  Or start your local MySQL service.\n")
        return 1
    ok("MySQL server is reachable")

    # Step 2: does the database exist?
    with connection.cursor() as cursor:
        cursor.execute("SHOW DATABASES LIKE %s", (config["database"],))
        exists = cursor.fetchone() is not None
    connection.close()

    if not exists:
        fail(f"Database {config['database']!r} does not exist.")
        print("\n  Create it with:  python manage.py init-db --seed\n")
        return 1
    ok(f"Database {config['database']!r} exists")

    # Step 3: are the tables there?
    connection = connect()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT table_name FROM information_schema.tables
                WHERE table_schema = %s
                """,
                (config["database"],),
            )
            tables = {row[0] for row in cursor.fetchall()}
    finally:
        connection.close()

    required = {"users", "categories", "subscriptions", "payments"}
    missing = required - tables
    if missing:
        fail(f"Missing tables: {', '.join(sorted(missing))}")
        print("\n  Apply the schema with:  python manage.py init-db\n")
        return 1
    ok("All four core tables exist")

    # scan_imports arrived after the first release, so a database made
    # before it is not broken - it just needs the migration. Warn rather
    # than fail, and name the file to run.
    if "scan_imports" not in tables:
        warn("No scan_imports table, so screenshot scanning will fail. "
             "Add it with:  mysql -u root -p subscription_management "
             "< sql/migrations/001_add_scan_imports.sql")
    else:
        ok("scan_imports table exists")

    # The first-run tour's column arrived later still; same treatment.
    connection = connect()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM information_schema.columns "
                "WHERE table_schema = DATABASE() AND table_name = 'users' "
                "AND column_name = 'tour_completed_at'"
            )
            has_tour_column = cursor.fetchone()[0] == 1
    finally:
        connection.close()
    if has_tour_column:
        ok("users.tour_completed_at exists")
    else:
        warn("No users.tour_completed_at, so new accounts will not get the "
             "first-run tour. Add it with:  mysql -u root -p "
             "subscription_management < sql/migrations/002_add_tour_completed_at.sql")

    # Step 4: is there anything in it?
    connection = connect()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM categories")
            categories = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM users")
            users = cursor.fetchone()[0]
    finally:
        connection.close()

    if categories == 0:
        warn("No categories. Subscriptions cannot be added without one. "
             "Run:  python manage.py init-db")
    else:
        ok(f"{categories} categories, {users} users")

    # Step 5: screenshot scanning. Entirely optional - Tesseract is a
    # separate program and everything else works without it - so this
    # reports and never fails the check.
    try:
        from subscription_app.ocr import engine_status

        ready, message = engine_status(os.getenv("TESSERACT_CMD", ""))
        if ready:
            ok(message)
        else:
            warn(f"{message} Everything else works; the README says how "
                 "to enable it.")
    except ImportError:
        warn("Pillow or pytesseract is missing, so screenshot scanning is "
             "off. Run:  pip install -r requirements.txt")

    print(f"\n{_paint('Everything checks out.', GREEN)} Start the app with:  python app.py\n")
    return 0


def cmd_init_db(args: argparse.Namespace) -> int:
    """Create the database and apply the schema."""
    schema = SQL_DIR / "schema.sql"
    if not schema.exists():
        fail(f"{schema} is missing.")
        return 1

    print("\nApplying the schema...")
    try:
        # schema.sql begins with CREATE DATABASE, so it connects server-only.
        count = run_sql_file(schema, with_database=False)
    except pymysql.err.OperationalError as exc:
        fail(f"Could not apply the schema: {exc}")
        print("\n  Run  python manage.py doctor  to find out why.\n")
        return 1

    ok(f"{count} statements executed")

    if args.seed:
        return cmd_seed(args)

    print(f"\n{_paint('Database ready.', GREEN)} "
          f"Load demo data with:  python manage.py seed\n")
    return 0


def cmd_seed(_args: argparse.Namespace) -> int:
    """Load the demo categories, users and subscriptions."""
    seed = SQL_DIR / "seed.sql"
    if not seed.exists():
        fail(f"{seed} is missing.")
        return 1

    print("\nLoading demo data...")
    try:
        count = run_sql_file(seed)
    except pymysql.err.OperationalError as exc:
        fail(f"Could not load the seed data: {exc}")
        return 1

    ok(f"{count} statements executed")
    print(f"\n{_paint('Done.', GREEN)} Sign in with the demo account:")
    print("    email:    student@example.com")
    print("    password: password123\n")
    print("  (Every seeded account uses the same password. They are sample")
    print("   data for a marked assignment, not credentials worth guarding.)\n")
    return 0


def cmd_reset_db(args: argparse.Namespace) -> int:
    """Drop everything and rebuild. Asks first, because it destroys data."""
    config = settings()
    if not args.yes:
        print(f"\nThis deletes every table in {config['database']!r}, "
              f"including any accounts and subscriptions in it.")
        answer = input("Type the database name to confirm: ").strip()
        if answer != config["database"]:
            print("Cancelled.")
            return 1

    connection = connect(with_database=False)
    try:
        with connection.cursor() as cursor:
            cursor.execute(f"DROP DATABASE IF EXISTS `{config['database']}`")
    finally:
        connection.close()
    ok("Database dropped")

    return cmd_init_db(args)


def cmd_new_secret(_args: argparse.Namespace) -> int:
    """Print a SECRET_KEY, and write it into .env if there is not one there."""
    key = secrets.token_hex(32)

    if not ENV_FILE.exists() and ENV_EXAMPLE.exists():
        ENV_FILE.write_text(ENV_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
        ok(f"Created .env from {ENV_EXAMPLE.name}")

    if ENV_FILE.exists():
        lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
        replaced = False
        for i, line in enumerate(lines):
            if line.startswith("SECRET_KEY="):
                current = line.split("=", 1)[1].strip()
                if current and current != "change-this-secret-key":
                    warn("SECRET_KEY is already set in .env; leaving it alone.")
                    print(f"\n  A new one, if you want it:\n  SECRET_KEY={key}\n")
                    return 0
                lines[i] = f"SECRET_KEY={key}"
                replaced = True
                break
        if replaced:
            ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
            ok("SECRET_KEY written to .env")
            return 0

    print(f"\nSECRET_KEY={key}\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="manage.py",
        description="Setup and maintenance for the Subscription Management System.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Typical first run:\n"
            "  docker compose up -d\n"
            "  python manage.py init-db --seed\n"
            "  python app.py\n"
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    doctor = subparsers.add_parser("doctor", help="diagnose the setup")
    doctor.set_defaults(func=cmd_doctor)

    init_db = subparsers.add_parser("init-db", help="create the database and tables")
    init_db.add_argument("--seed", action="store_true", help="also load demo data")
    init_db.set_defaults(func=cmd_init_db)

    seed = subparsers.add_parser("seed", help="load demo data")
    seed.set_defaults(func=cmd_seed)

    reset = subparsers.add_parser("reset-db", help="drop and rebuild (destructive)")
    reset.add_argument("--yes", action="store_true", help="skip the confirmation")
    reset.add_argument("--seed", action="store_true", help="also load demo data")
    reset.set_defaults(func=cmd_reset_db)

    new_secret = subparsers.add_parser("new-secret", help="generate a SECRET_KEY")
    new_secret.set_defaults(func=cmd_new_secret)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
