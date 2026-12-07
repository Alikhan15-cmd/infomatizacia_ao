from calendar import monthrange
from datetime import date

from flask import Blueprint, abort, g, jsonify, render_template, request, url_for
from psycopg import errors

from . import validation
from .access import department_scope, require_role
from .references import department_options, employee_options, field, instructor_options, type_options
from .repository import InputError, db, delete_row, row, rows, save_row

blueprint = Blueprint("briefings", __name__)
STATUSES = {"passed": "Пройден", "failed": "Не пройден", "overdue": "Просрочен"}
MARK_OPTIONS = [{"value": status, "label": STATUSES[status]} for status in ("passed", "failed")]

JOURNAL_QUERY = """
    SELECT b.*, e.tab_number, e.id_department, d.department_name, t.type_name,
           concat_ws(' ', e.surname, e.first_name, e.patronymic) AS employee_name,
           concat_ws(' ', ie.surname, ie.first_name, ie.patronymic) AS instructor_name,
           p.position_name AS instructor_position, i.appointment_order,
           CASE WHEN b.status = 'passed' AND b.next_due_date < %s
                  AND NOT EXISTS (
                      SELECT 1 FROM briefing_records later
                      WHERE later.id_employee = b.id_employee
                        AND later.id_briefing_type = b.id_briefing_type
                        AND later.status = 'passed' AND later.briefing_date <= %s
                        AND (later.briefing_date, later.id_record) > (b.briefing_date, b.id_record)
                  ) THEN 'overdue' ELSE b.status END AS control_status
    FROM briefing_records b
    JOIN employees e ON e.id_employee = b.id_employee
    JOIN departments d ON d.id_department = e.id_department
    JOIN briefing_types t ON t.id_briefing_type = b.id_briefing_type
    JOIN instructors i ON i.id_instructor = b.id_instructor
    JOIN employees ie ON ie.id_employee = i.id_employee
    JOIN positions p ON p.id_position = ie.id_position
"""


def journal_rows(filters, record_id=None):
    as_of = date.today()
    conditions = []
    params = [as_of, as_of]
    scope = department_scope()
    if scope is not None:
        conditions.append("e.id_department = %s")
        params.append(scope)
    if g.user["role_name"] == "instructor":
        conditions.append("i.id_employee = %s")
        params.append(g.user["id_employee"] or 0)
    if record_id is not None:
        conditions.append("b.id_record = %s")
        params.append(record_id)

    name = validation.text(filters, "name", "ФИО сотрудника", 150, required=False)
    if name:
        conditions.append("strpos(search_text(concat_ws(' ', e.surname, e.first_name, e.patronymic)), search_text(%s)) > 0")
        params.append(" ".join(name.split()))

    for parameter, label, column in (
        ("department", "Подразделение", "e.id_department"),
        ("type", "Вид инструктажа", "b.id_briefing_type"),
        ("employee", "Сотрудник", "b.id_employee"),
    ):
        value = validation.number(filters, parameter, label, required=False)
        if value is not None:
            conditions.append(f"{column} = %s")
            params.append(value)

    start, end = validation.date_range(filters)
    if start:
        conditions.append("b.briefing_date >= %s")
        params.append(start)
    if end:
        conditions.append("b.briefing_date <= %s")
        params.append(end)

    status = filters.get("status")
    if status:
        if status not in {"passed", "failed"}:
            raise InputError("Выберите допустимую отметку о прохождении.")
        conditions.append("b.status = %s")
        params.append(status)

    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    return rows(JOURNAL_QUERY + where + " ORDER BY b.briefing_date DESC, b.id_record DESC", params)


def record_for_user(record_id):
    items = journal_rows({}, record_id)
    if not items:
        abort(404)
    return items[0]


def visible_departments():
    scope = department_scope()
    return [option for option in department_options() if scope is None or option["value"] == scope]


def add_months(day, months):
    # Например, 31 января + 1 месяц даёт последний день февраля.
    year, month_index = divmod(day.year * 12 + day.month - 1 + months, 12)
    if year > 9999:
        raise InputError("Расчётный срок выходит за пределы поддерживаемых дат.")
    month = month_index + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


@blueprint.get("/journal")
def journal():
    filters = request.args
    error = None
    try:
        items = journal_rows(filters)
    except InputError as problem:
        items = []
        error = str(problem)
    return render_template(
        "journal.html", title="Журнал инструктажей", items=items, filters=filters, error=error,
        departments=visible_departments(), types=type_options(), statuses=STATUSES, marks=MARK_OPTIONS,
        can_edit=g.user["role_name"] in {"engineer", "instructor"},
    ), (400 if error else 200)


@blueprint.get("/journal/<int:record_id>")
def detail(record_id):
    item = record_for_user(record_id)
    return render_template(
        "detail.html", title="Карточка инструктажа", item=item, statuses=STATUSES,
        can_edit=g.user["role_name"] in {"engineer", "instructor"},
    )


@blueprint.get("/journal/new")
@blueprint.get("/journal/<int:record_id>/edit")
def record_form(record_id=None):
    require_role("engineer", "instructor")
    engineer = g.user["role_name"] == "engineer"
    instructors = instructor_options(None if engineer else g.user["id_employee"] or 0)
    employees, types = employee_options(), type_options()
    item = {"briefing_date": date.today()}
    if record_id is not None:
        item = record_for_user(record_id)
    elif len(instructors) == 1:
        item["id_instructor"] = instructors[0]["value"]
    return render_template(
        "form.html", title="Регистрация инструктажа" if record_id is None else "Редактирование инструктажа",
        subtitle="Журнал инструктажей", item=item, fields=[
            field("id_employee", "Сотрудник", "select", options=employees),
            field("id_briefing_type", "Вид инструктажа", "select", options=types),
            field("id_instructor", "Инструктирующий", "select", options=instructors),
            field("briefing_date", "Дата проведения", "date"),
            field("status", "Отметка о прохождении", "select", options=MARK_OPTIONS),
            field("notes", "Примечание", "textarea", required=False, limit=255),
        ],
        save_url=url_for("briefings.collection") if record_id is None else url_for("briefings.item", record_id=record_id),
        method="POST" if record_id is None else "PUT", back_url=url_for("briefings.journal"),
        can_delete=record_id is not None,
        hint="Для регистрации нужны сотрудник, вид инструктажа и назначенный инструктирующий."
             if not (employees and types and instructors) else None,
    )


@blueprint.route("/api/journal", methods=["GET", "POST"])
def collection():
    if request.method == "GET":
        return jsonify(journal_rows(request.args))
    return change_record()


@blueprint.route("/api/journal/<int:record_id>", methods=["GET", "PUT", "DELETE"])
def item(record_id):
    if request.method == "GET":
        return jsonify(record_for_user(record_id))
    return change_record(record_id)


def change_record(record_id=None):
    require_role("engineer", "instructor")
    try:
        with db().transaction():
            current = None
            if record_id is not None:
                locked = row("SELECT id_record FROM briefing_records WHERE id_record = %s FOR UPDATE", (record_id,))
                if not locked:
                    abort(404)
                current = record_for_user(record_id)
            if request.method == "DELETE":
                delete_row("briefing_records", "id_record", record_id)
                return "", 204
            values = read_record_values(request.get_json(), current)
            saved_id = save_row("briefing_records", "id_record", values, record_id)
    except errors.ForeignKeyViolation as error:
        raise InputError("Одна из выбранных записей справочника отсутствует.") from error
    return jsonify(id=saved_id), (201 if record_id is None else 200)


def read_record_values(data, current):
    if not isinstance(data, dict):
        raise InputError("Передайте поля записи.")
    employee_id = validation.number(data, "id_employee", "Сотрудник")
    briefing_type_id = validation.number(data, "id_briefing_type", "Вид инструктажа")
    instructor_id = validation.number(data, "id_instructor", "Инструктирующий")
    briefing_date = validation.calendar_date(data, "briefing_date", "Дата проведения")
    status = validation.text(data, "status", "Отметка о прохождении", 20)
    if status not in {"passed", "failed"}:
        raise InputError("Отметка должна быть «Пройден» или «Не пройден».")
    if briefing_date > date.today():
        raise InputError("Дата проведения не может быть позже сегодняшнего дня.")

    employee = row("SELECT hire_date FROM employees WHERE id_employee = %s", (employee_id,))
    kind = row("SELECT validity_months FROM briefing_types WHERE id_briefing_type = %s", (briefing_type_id,))
    instructor = row(
        "SELECT id_employee, appointment_date FROM instructors WHERE id_instructor = %s FOR SHARE",
        (instructor_id,),
    )
    if not (employee and kind and instructor):
        raise InputError("Одна из выбранных записей справочника отсутствует.")
    if g.user["role_name"] == "instructor" and instructor["id_employee"] != g.user["id_employee"]:
        abort(403)
    if briefing_date < max(employee["hire_date"], instructor["appointment_date"]):
        raise InputError("Дата проведения должна быть не раньше приёма сотрудника и назначения инструктирующего.")

    due_date = None
    if status == "passed":
        # При правке примечания сохраняем срок, установленный в день регистрации.
        if current and all((
            current["status"] == status,
            current["briefing_date"] == briefing_date,
            current["id_briefing_type"] == briefing_type_id,
            current["id_employee"] == employee_id,
        )):
            due_date = current["next_due_date"]
        elif kind["validity_months"]:
            due_date = add_months(briefing_date, kind["validity_months"])
    return dict(
        id_employee=employee_id, id_briefing_type=briefing_type_id, id_instructor=instructor_id,
        briefing_date=briefing_date, status=status, next_due_date=due_date,
        notes=validation.text(data, "notes", "Примечание", 255, required=False),
    )
