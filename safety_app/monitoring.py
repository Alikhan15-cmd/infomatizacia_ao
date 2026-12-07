from datetime import date

from flask import Blueprint, jsonify, render_template, request

from . import validation
from .access import department_scope, require_role
from .briefings import STATUSES, visible_departments
from .references import type_options
from .repository import InputError, row, rows

blueprint = Blueprint("monitoring", __name__)


def control_rows(filters, problems_only=False, as_of=None):
    kind_id = validation.number(filters, "type", "Вид инструктажа")
    if not row("SELECT 1 FROM briefing_types WHERE id_briefing_type = %s", (kind_id,)):
        raise InputError("Выбранный вид инструктажа отсутствует.")
    chosen_department = validation.number(filters, "department", "Подразделение", required=False)
    scope = department_scope()
    as_of = as_of or date.today()

    # LEFT JOIN сохраняет сотрудника даже при отсутствии успешных записей.
    # При совпадении дат выбирается последняя по номеру запись.
    query = """
        SELECT e.id_employee, e.tab_number,
               concat_ws(' ', e.surname, e.first_name, e.patronymic) AS employee_name,
               d.department_name, t.type_name, latest.briefing_date AS last_passed,
               latest.next_due_date,
               CASE
                   WHEN latest.id_record IS NULL THEN 'failed'
                   WHEN latest.next_due_date < %s THEN 'overdue'
                   ELSE 'passed'
               END AS control_status
        FROM employees e
        JOIN departments d USING (id_department)
        JOIN briefing_types t ON t.id_briefing_type = %s
        LEFT JOIN LATERAL (
            SELECT b.id_record, b.briefing_date, b.next_due_date
            FROM briefing_records b
            WHERE b.id_employee = e.id_employee AND b.id_briefing_type = t.id_briefing_type
              AND b.status = 'passed' AND b.briefing_date <= %s
            ORDER BY b.briefing_date DESC, b.id_record DESC
            LIMIT 1
        ) latest ON true
        WHERE e.is_active AND e.hire_date <= %s
    """
    params = [as_of, kind_id, as_of, as_of]
    for department in (scope, chosen_department):
        if department is not None:
            query += " AND e.id_department = %s"
            params.append(department)
    if problems_only:
        query += " AND (latest.id_record IS NULL OR latest.next_due_date < %s)"
        params.append(as_of)
    return rows(query + " ORDER BY e.surname, e.first_name, e.patronymic, e.tab_number", params)


@blueprint.get("/monitoring")
def index():
    require_role("engineer", "manager")
    items = None
    error = None
    if request.args:
        try:
            items = control_rows(request.args, request.args.get("problems") == "1")
        except InputError as problem:
            error = str(problem)
    return render_template(
        "monitoring.html", title="Контроль сроков", filters=request.args, items=items,
        statuses=STATUSES, departments=visible_departments(), types=type_options(), error=error,
        counts={key: sum(item["control_status"] == key for item in items or []) for key in STATUSES},
    ), (400 if error else 200)


@blueprint.get("/api/monitoring")
def api():
    require_role("engineer", "manager")
    return jsonify(control_rows(request.args, request.args.get("problems") == "1"))
