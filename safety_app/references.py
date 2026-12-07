from datetime import date

from flask import Blueprint, abort, jsonify, redirect, render_template, request, url_for
from psycopg import errors

from . import validation
from .access import require_role
from .repository import InputError, db, delete_row, row, rows, save_row, write

blueprint = Blueprint("references", __name__)

# Настройки пяти похожих справочников: подписи, поля таблицы и основной запрос.
DIRECTORIES = {
    "employees": {
        "title": "Сотрудники", "key": "id_employee",
        "headers": ("Табельный №", "ФИО", "Подразделение", "Должность", "Состояние"),
        "columns": ("tab_number", "full_name", "department_name", "position_name", "activity"),
        "query": """
            SELECT e.*, concat_ws(' ', e.surname, e.first_name, e.patronymic) AS full_name,
                   d.department_name, p.position_name,
                   CASE WHEN e.is_active THEN 'Работает' ELSE 'Не работает' END AS activity
            FROM employees e JOIN departments d USING (id_department)
            JOIN positions p USING (id_position)
        """,
        "sort": "e.surname, e.first_name, e.patronymic, e.tab_number",
        "unique_error": "Сотрудник с таким табельным номером уже существует.",
    },
    "departments": {
        "title": "Подразделения", "key": "id_department",
        "headers": ("Подразделение", "Вышестоящее подразделение"),
        "columns": ("department_name", "parent_name"),
        "query": """
            SELECT d.*, parent.department_name AS parent_name
            FROM departments d LEFT JOIN departments parent ON parent.id_department = d.id_parent
        """,
        "sort": "d.department_name",
        "unique_error": "Подразделение с таким названием уже существует.",
    },
    "positions": {
        "title": "Должности", "key": "id_position",
        "headers": ("Должность",), "columns": ("position_name",),
        "query": "SELECT * FROM positions", "sort": "position_name",
        "unique_error": "Должность с таким названием уже существует.",
    },
    "briefing_types": {
        "title": "Виды инструктажей", "key": "id_briefing_type",
        "headers": ("Вид инструктажа", "Периодичность, мес.", "Описание"),
        "columns": ("type_name", "validity_months", "description"),
        "query": "SELECT * FROM briefing_types", "sort": "type_name",
        "unique_error": "Вид инструктажа с таким названием уже существует.",
    },
    "instructors": {
        "title": "Инструктирующие", "key": "id_instructor",
        "headers": ("ФИО", "Должность", "Приказ", "Дата назначения"),
        "columns": ("full_name", "position_name", "appointment_order", "appointment_date"),
        "query": """
            SELECT i.*, concat_ws(' ', e.surname, e.first_name, e.patronymic) AS full_name,
                   p.position_name
            FROM instructors i JOIN employees e USING (id_employee) JOIN positions p USING (id_position)
        """,
        "sort": "e.surname, e.first_name, e.patronymic, i.appointment_date DESC, i.id_instructor",
        "unique_error": "Такое назначение инструктирующего уже существует.",
    },
}


def directory(name):
    require_role("engineer")
    if name not in DIRECTORIES:
        abort(404)
    return DIRECTORIES[name]


def directory_rows(name):
    catalog = DIRECTORIES[name]
    return rows(f"{catalog['query']} ORDER BY {catalog['sort']}")


def department_options():
    return rows("SELECT id_department AS value, department_name AS label FROM departments ORDER BY 2")


def type_options():
    return rows("SELECT id_briefing_type AS value, type_name AS label FROM briefing_types ORDER BY 2")


def employee_options():
    return rows(
        """
        SELECT id_employee AS value,
               concat_ws(' ', surname, first_name, patronymic) || ' · ' || tab_number
                   || CASE WHEN is_active THEN '' ELSE ' · не работает' END AS label
        FROM employees ORDER BY surname, first_name, patronymic, tab_number
        """
    )


def instructor_options(employee_id=None):
    query = """
        SELECT i.id_instructor AS value,
               concat_ws(' ', e.surname, e.first_name, e.patronymic)
                   || ' · приказ ' || i.appointment_order || ' от '
                   || to_char(i.appointment_date, 'DD.MM.YYYY') AS label
        FROM instructors i JOIN employees e USING (id_employee)
    """
    if employee_id is not None:
        return rows(query + " WHERE i.id_employee = %s ORDER BY 2", (employee_id,))
    return rows(query + " ORDER BY 2")


def field(name, label, kind="text", required=True, limit=None, options=None, minimum=None):
    return dict(name=name, label=label, kind=kind, required=required,
                limit=limit, options=options, minimum=minimum)


def directory_fields(name, item_id, load_options=True):
    if name == "departments":
        return [
            field("department_name", "Название подразделения", limit=100),
            field("id_parent", "Вышестоящее подразделение", "select", required=False,
                  options=[item for item in department_options() if item["value"] != item_id]
                  if load_options else None),
        ]
    if name == "positions":
        return [field("position_name", "Название должности", limit=100)]
    if name == "briefing_types":
        return [
            field("type_name", "Название вида инструктажа", limit=100),
            field("validity_months", "Периодичность в месяцах (0 — разовый)", "number", minimum=0),
            field("description", "Описание", "textarea", required=False, limit=255),
        ]
    if name == "instructors":
        return [
            field("id_employee", "Сотрудник", "select", options=employee_options() if load_options else None),
            field("appointment_order", "Номер приказа", limit=100),
            field("appointment_date", "Дата назначения", "date"),
        ]
    return [
        field("surname", "Фамилия", limit=50),
        field("first_name", "Имя", limit=50),
        field("patronymic", "Отчество", limit=50),
        field("tab_number", "Табельный номер", limit=30),
        field("id_department", "Подразделение", "select", options=department_options() if load_options else None),
        field("id_position", "Должность", "select",
              options=rows("SELECT id_position AS value, position_name AS label FROM positions ORDER BY 2")
              if load_options else None),
        field("hire_date", "Дата приёма", "date"),
        field("is_active", "Сотрудник работает", "checkbox", required=False),
    ]


def read_directory_values(name, data, item_id):
    values = {}
    for item in directory_fields(name, item_id, load_options=False):
        key, label, kind = item["name"], item["label"], item["kind"]
        if kind in {"text", "textarea"}:
            values[key] = validation.text(data, key, label, item["limit"], item["required"])
        elif kind == "select":
            values[key] = validation.number(data, key, label, required=item["required"])
        elif kind == "number":
            values[key] = validation.number(data, key, label, minimum=item["minimum"])
        elif kind == "date":
            values[key] = validation.calendar_date(data, key, label)
        elif kind == "checkbox":
            if not isinstance(data.get(key), bool):
                raise InputError(f"Проверьте поле «{label}».")
            values[key] = data[key]
    return values


def check_parent(item_id, parent_id):
    # Блокировка не даёт двум параллельным правкам создать цикл подразделений.
    write("LOCK TABLE departments IN SHARE ROW EXCLUSIVE MODE")
    if parent_id and row(
        """
        WITH RECURSIVE parents(id_department, id_parent) AS (
            SELECT id_department, id_parent FROM departments WHERE id_department = %s
            UNION
            SELECT d.id_department, d.id_parent FROM departments d
            JOIN parents p ON d.id_department = p.id_parent
        )
        SELECT 1 FROM parents WHERE id_department = %s
        """,
        (parent_id, item_id),
    ):
        raise InputError("Эта связь образует цикл в иерархии подразделений.")


@blueprint.get("/references")
def start():
    require_role("engineer")
    return redirect(url_for("references.catalog", name="employees"))


@blueprint.get("/references/<name>")
def catalog(name):
    settings = directory(name)
    return render_template(
        "references.html", title=settings["title"], directories=DIRECTORIES,
        name=name, settings=settings, items=directory_rows(name),
    )


@blueprint.get("/references/<name>/new")
@blueprint.get("/references/<name>/<int:item_id>/edit")
def catalog_form(name, item_id=None):
    settings = directory(name)
    item = {"is_active": True, "validity_months": 0}
    if item_id is not None:
        item = row(f"SELECT * FROM {name} WHERE {settings['key']} = %s", (item_id,))
        if item is None:
            abort(404)
    endpoint = "references.collection" if item_id is None else "references.item"
    params = {"name": name} if item_id is None else {"name": name, "item_id": item_id}
    title = "Новая запись" if item_id is None else "Редактирование записи"
    if name == "employees" and item_id is None:
        title = "Добавить сотрудника"
    return render_template(
        "form.html", title=title,
        subtitle=settings["title"], item=item, fields=directory_fields(name, item_id),
        save_url=url_for(endpoint, **params), method="POST" if item_id is None else "PUT",
        back_url=url_for("references.catalog", name=name), can_delete=item_id is not None,
    )


@blueprint.route("/api/references/<name>", methods=["GET", "POST"])
def collection(name):
    settings = directory(name)
    if request.method == "GET":
        return jsonify(directory_rows(name))
    return update_directory(name, settings)


@blueprint.route("/api/references/<name>/<int:item_id>", methods=["PUT", "DELETE"])
def item(name, item_id):
    return update_directory(name, directory(name), item_id)


def update_directory(name, settings, item_id=None):
    try:
        with db().transaction():
            if request.method == "DELETE":
                if not delete_row(name, settings["key"], item_id):
                    abort(404)
                return "", 204
            data = request.get_json()
            if not isinstance(data, dict):
                raise InputError("Передайте поля записи.")
            values = read_directory_values(name, data, item_id)
            if name == "departments":
                check_parent(item_id, values["id_parent"])
            if name == "instructors":
                employee = row(
                    "SELECT hire_date FROM employees WHERE id_employee = %s", (values["id_employee"],)
                )
                if employee and values["appointment_date"] < employee["hire_date"]:
                    raise InputError("Дата назначения не может предшествовать дате приёма.")
                if item_id is not None:
                    check_appointment_history(item_id, values)
            if name == "employees" and values["hire_date"] > date.today():
                raise InputError("Дата приёма не может быть позже сегодняшнего дня.")
            saved_id = save_row(name, settings["key"], values, item_id)
            if saved_id is None:
                abort(404)
    except errors.UniqueViolation as error:
        raise InputError(settings["unique_error"]) from error
    except errors.ForeignKeyViolation as error:
        message = (
            "Запись используется в журнале или в другом справочнике. Удаление невозможно."
            if request.method == "DELETE" else "Выбранная связанная запись отсутствует."
        )
        raise InputError(message) from error
    return jsonify(id=saved_id), (201 if item_id is None else 200)


def check_appointment_history(item_id, values):
    # Назначение с историей остаётся привязано к тому же инструктирующему.
    appointment = row(
        "SELECT id_employee FROM instructors WHERE id_instructor = %s FOR UPDATE",
        (item_id,),
    )
    first_record = row(
        "SELECT min(briefing_date) AS date FROM briefing_records WHERE id_instructor = %s",
        (item_id,),
    )
    if not appointment or not first_record["date"]:
        return
    if values["id_employee"] != appointment["id_employee"]:
        raise InputError("У назначения есть записи журнала. Сотрудника в нём изменить нельзя.")
    if values["appointment_date"] > first_record["date"]:
        raise InputError("Дата назначения не может быть позже первого связанного инструктажа.")
