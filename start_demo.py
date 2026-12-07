import json
import os
from pathlib import Path
import socket
import subprocess
import sys

import psycopg
from waitress import create_server

from safety_app import create_app


PROJECT = Path(__file__).resolve().parent
CONFIG = PROJECT / ".atomka-demo.json"
HOST = "127.0.0.1"
WEB_PORT = 8000


def port_open(port):
    try:
        with socket.create_connection((HOST, port), timeout=1):
            return True
    except OSError:
        return False


def run():
    if port_open(WEB_PORT):
        print(f"Порт {WEB_PORT} уже используется. Проверьте http://{HOST}:{WEB_PORT}/.")
        return 1
    if not CONFIG.exists():
        print("Локальная демонстрационная база не настроена. См. README.md.")
        return 1

    data = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    pg_ctl = Path(data["pg_bin"]) / "pg_ctl.exe"
    pg_data = Path(data["pg_data"])
    pg_port = data["pg_port"]
    pg_log = Path(data["pg_log"])
    hba_file = Path(data["pg_hba"]).as_posix()
    pg_command = [str(pg_ctl), "-D", str(pg_data)]
    started_database = False
    try:
        if not port_open(pg_port):
            print("Запускаю PostgreSQL…", flush=True)
            options = (
                f'-c listen_addresses={HOST} -c unix_socket_directories= '
                f'-c "hba_file={hba_file}" -p {pg_port}'
            )
            result = subprocess.run(
                [*pg_command, "-l", str(pg_log), "-o", options, "-w", "-t", "45", "start"],
                check=False,
            )
            if result.returncode:
                print(f"PostgreSQL не запустился. Журнал запуска: {pg_log}")
                return 1
            started_database = True

        # Проверяем нужную базу до запуска сайта, чтобы сразу сообщить об ошибке подключения.
        try:
            with psycopg.connect(data["database_url"], connect_timeout=4) as connection:
                if connection.execute("SELECT to_regclass('public.users')").fetchone()[0] is None:
                    print("Таблицы демонстрационной базы отсутствуют. См. README.md.")
                    return 1
        except psycopg.OperationalError as error:
            detail = error.diag.message_primary if error.diag else None
            print("Не удалось подключиться к демонстрационной базе.")
            if detail:
                print(f"PostgreSQL: {detail}")
            else:
                print(f"Причина: {str(error).splitlines()[0]}")
            return 1

        os.environ["DATABASE_URL"] = data["database_url"]
        os.environ["SECRET_KEY"] = data["secret_key"]
        os.environ.pop("SESSION_COOKIE_SECURE", None)
        server = create_server(create_app(), host=HOST, port=WEB_PORT)
        try:
            print(f"Журнал готов: http://{HOST}:{WEB_PORT}/", flush=True)
            print("Оставьте это окно открытым. Для штатной остановки нажмите Ctrl+C.", flush=True)
            server.run()
        finally:
            server.close()
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        if started_database:
            subprocess.run([*pg_command, "-m", "fast", "-w", "-t", "15", "stop"], check=False)


if __name__ == "__main__":
    sys.exit(run())
