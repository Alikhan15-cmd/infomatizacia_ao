"""Open the local demonstration database in a read-only psql session."""

import json
import os
from pathlib import Path
import subprocess
import sys

import psycopg
from psycopg.conninfo import conninfo_to_dict


PROJECT = Path(__file__).resolve().parent
CONFIG = PROJECT / ".atomka-demo.json"


def main():
    if not CONFIG.is_file():
        print("Демонстрационная база не настроена. См. README.md.")
        return 1

    config = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    psql = Path(config["pg_bin"]) / "psql.exe"
    if not psql.is_file():
        print("Не найден psql.exe в установленном PostgreSQL.")
        return 1

    connection = conninfo_to_dict(config["database_url"])
    try:
        with psycopg.connect(config["database_url"], connect_timeout=3) as db:
            database_name = db.execute("SELECT current_database()").fetchone()[0]
    except psycopg.OperationalError:
        print("База сейчас не запущена. Сначала откройте start-demo.cmd и оставьте его окно открытым.")
        return 1

    env = os.environ.copy()
    for key, value in (
        ("PGHOST", connection.get("host", "127.0.0.1")),
        ("PGPORT", str(connection.get("port", "5432"))),
        ("PGDATABASE", connection["dbname"]),
        ("PGUSER", connection["user"]),
        ("PGPASSWORD", connection["password"]),
    ):
        env[key] = value
    env["PGOPTIONS"] = "-c default_transaction_read_only=on"
    env["PGCLIENTENCODING"] = "UTF8"

    print(f"Открыта база: {database_name}", flush=True)
    print("Таблицы базы:", flush=True)
    options = [str(psql), "-X", "-P", "pager=off"]
    if subprocess.run([*options, "-c", "\\dt"], env=env, check=False).returncode:
        return 1

    print("\nДля показа связей введите: \\d briefing_records", flush=True)
    print("Для просмотра записей введите: SELECT * FROM briefing_records LIMIT 5;", flush=True)
    print("Для выхода введите: \\q\n", flush=True)
    return subprocess.run(options, env=env, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
