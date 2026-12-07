from datetime import date, timedelta

import click
from psycopg import errors
from werkzeug.security import generate_password_hash

from .briefings import add_months
from .repository import db, init_db, row, save_row, write

ROLE_CHOICES = ("engineer", "instructor", "manager")


def insert_user(username, full_name, role, password, employee_id=None):
    username, full_name = username.strip().lower(), full_name.strip()
    if not (1 <= len(username) <= 100 and 1 <= len(full_name) <= 150):
        raise click.ClickException("Заполните логин и ФИО. Допустимая длина — до 100 и 150 символов.")
    if not 8 <= len(password) <= 256:
        raise click.ClickException("Пароль должен содержать от 8 до 256 символов.")
    role_row = row("SELECT id_role FROM roles WHERE role_name = %s", (role,))
    if not role_row:
        raise click.ClickException("Сначала выполните команду init-db.")
    if role != "engineer" and employee_id is None:
        raise click.ClickException("Для этой роли укажите карточку сотрудника через --employee-id.")
    if role == "instructor" and not row(
        "SELECT 1 FROM instructors WHERE id_employee = %s", (employee_id,),
    ):
        raise click.ClickException("У выбранного сотрудника должно быть назначение инструктирующего.")
    save_row("users", "id_user", {
        "username": username, "full_name": full_name, "id_role": role_row["id_role"],
        "password_hash": generate_password_hash(password), "id_employee": employee_id,
    })


def register_commands(app):
    @app.cli.command("init-db")
    def initialize():
        """Создать таблицы и роли PostgreSQL."""
        init_db()
        click.echo("Таблицы и роли готовы.")

    @app.cli.command("add-user")
    @click.option("--username", prompt="Логин")
    @click.option("--full-name", prompt="ФИО")
    @click.option("--role", type=click.Choice(ROLE_CHOICES), required=True)
    @click.option("--employee-id", type=click.IntRange(1, 2147483647))
    @click.password_option(prompt="Пароль", confirmation_prompt="Повторите пароль")
    def add_user(username, full_name, role, employee_id, password):
        """Создать учётную запись."""
        try:
            with db().transaction():
                insert_user(username, full_name, role, password, employee_id)
        except errors.UniqueViolation as error:
            raise click.ClickException("Логин уже используется.") from error
        except errors.ForeignKeyViolation as error:
            raise click.ClickException("Карточка сотрудника с таким номером не найдена.") from error
        click.echo("Учётная запись создана.")

    @app.cli.command("seed-demo")
    @click.password_option(prompt="Пароль для демонстрационных учётных записей",
                           confirmation_prompt="Повторите пароль")
    def seed_demo(password):
        """Заполнить пустую базу демонстрационными данными."""
        with db().transaction():
            populate_demo(password)
        click.echo("Демонстрационные данные готовы. Логины: engineer, instructor, manager.")


def populate_demo(password):
    # Пока проверяем пустоту базы и добавляем примеры, другая запись не должна вмешаться.
    write("LOCK TABLE departments, positions, briefing_types, users IN SHARE ROW EXCLUSIVE MODE")
    if row("""
        SELECT 1 FROM departments UNION ALL SELECT 1 FROM positions
        UNION ALL SELECT 1 FROM briefing_types UNION ALL SELECT 1 FROM users LIMIT 1
    """):
        raise click.ClickException("Для демонстрации используйте отдельную пустую базу.")
    today = date.today()
    hire_date = today - timedelta(days=400)
    production = save_row("departments", "id_department", {"department_name": "Производственный участок"})
    office = save_row("departments", "id_department", {"department_name": "Технический отдел"})
    master = save_row("positions", "id_position", {"position_name": "Мастер участка"})
    technician = save_row("positions", "id_position", {"position_name": "Техник"})
    manager_position = save_row("positions", "id_position", {"position_name": "Начальник участка"})
    recurring = save_row("briefing_types", "id_briefing_type", {"type_name": "Повторный", "validity_months": 3})
    single = save_row("briefing_types", "id_briefing_type", {"type_name": "Вводный", "validity_months": 0})

    employees = {}
    for number, surname, first_name, patronymic, department, position in (
        ("001", "Крылов", "Андрей", "Викторович", production, master),
        ("002", "Романова", "Ольга", "Игоревна", production, manager_position),
        ("003", "Соколов", "Илья", "Сергеевич", production, technician),
        ("004", "Белова", "Анна", "Павловна", production, technician),
        ("005", "Орлов", "Михаил", "Алексеевич", production, technician),
        ("006", "Зайцева", "Мария", "Денисовна", office, technician),
    ):
        employees[number] = save_row("employees", "id_employee", {
            "tab_number": number, "surname": surname, "first_name": first_name,
            "patronymic": patronymic, "id_department": department,
            "id_position": position, "hire_date": hire_date,
        })

    instructor = save_row("instructors", "id_instructor", {
        "id_employee": employees["001"], "appointment_order": "12-ОТ",
        "appointment_date": today - timedelta(days=300),
    })
    for number, kind, days_ago, status, months in (
        ("003", recurring, 15, "passed", 3),
        ("004", recurring, 150, "passed", 3),
        ("005", recurring, 12, "failed", 0),
        ("006", recurring, 35, "passed", 3),
        ("003", single, 180, "passed", 0),
    ):
        briefing_date = today - timedelta(days=days_ago)
        save_row("briefing_records", "id_record", {
            "id_employee": employees[number], "id_briefing_type": kind, "id_instructor": instructor,
            "briefing_date": briefing_date, "status": status,
            "next_due_date": add_months(briefing_date, months) if months else None,
        })

    insert_user("engineer", "Елена Смирнова", "engineer", password)
    insert_user("instructor", "Андрей Крылов", "instructor", password, employees["001"])
    insert_user("manager", "Ольга Романова", "manager", password, employees["002"])
