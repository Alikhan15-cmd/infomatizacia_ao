import csv
from datetime import date
from io import StringIO

from flask import Blueprint, Response, jsonify, render_template, request, url_for

from . import validation
from .access import require_role
from .briefings import MARK_OPTIONS, STATUSES, journal_rows, visible_departments
from .monitoring import control_rows
from .references import type_options
from .report_pdf import build_report_pdf
from .repository import InputError

blueprint = Blueprint("reports", __name__)
REPORTS = {
    "period": {
        "title": "Журнал за период",
        "pdf_widths": (70, 100, 103, 83, 78, 116, 65, 77, 89),
        "columns": {
            "tab_number": "Табельный №", "employee_name": "Сотрудник", "department_name": "Подразделение",
            "type_name": "Вид инструктажа", "briefing_date": "Дата проведения",
            "instructor_name": "Инструктирующий", "status": "Отметка",
            "next_due_date": "Следующий срок", "notes": "Примечание",
        },
    },
    "problems": {
        "title": "Задолженности по инструктажу",
        "pdf_widths": (70, 151, 136, 117, 105, 89, 113),
        "columns": {
            "tab_number": "Табельный №", "employee_name": "Сотрудник", "department_name": "Подразделение",
            "type_name": "Вид инструктажа", "last_passed": "Последнее прохождение",
            "next_due_date": "Следующий срок", "control_status": "Статус контроля",
        },
    },
}


def report_rows(kind, filters):
    if kind == "period":
        validation.date_range(filters, required=True)
        return journal_rows(filters)
    return control_rows(filters, problems_only=True)


def cell_value(item, column, *, for_csv=False):
    value = item[column]
    if column in {"status", "control_status"}:
        return STATUSES[value]
    if isinstance(value, date):
        formatted_date = f"{value.day:02d}.{value.month:02d}.{value.year:04d}"
        # CSV не хранит тип и ширину столбца. Суффикс оставляет дату текстом в Excel.
        return formatted_date + " г." if for_csv else formatted_date
    return "" if value is None else value


def table_values(kind, filters, *, for_csv=False):
    return [
        [cell_value(item, column, for_csv=for_csv) for column in REPORTS[kind]["columns"]]
        for item in report_rows(kind, filters)
    ]


def csv_value(value):
    # Строка из справочника не должна превращаться в формулу таблицы.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


@blueprint.get("/reports")
def index():
    require_role("engineer", "manager")
    filters = request.args
    kind = filters.get("kind", "period")
    if kind not in REPORTS:
        raise InputError("Выберите существующий отчёт.")
    values = error = csv_url = pdf_url = None
    if filters.get("show") == "1":
        try:
            values = table_values(kind, filters)
            download_filters = {
                key: filters[key]
                for key in ("name", "department", "type", "employee", "start", "end", "status")
                if key in filters
            }
            csv_url = url_for("reports.api", kind=kind, **download_filters, download="csv")
            pdf_url = url_for("reports.api", kind=kind, **download_filters, download="pdf")
        except InputError as problem:
            error = str(problem)
    return render_template(
        "reports.html", title="Отчёты", reports=REPORTS, kind=kind, filters=filters, values=values,
        columns=REPORTS[kind]["columns"], csv_url=csv_url, pdf_url=pdf_url, error=error,
        departments=visible_departments(),
        types=type_options(), marks=MARK_OPTIONS,
    ), (400 if error else 200)


@blueprint.get("/api/reports/<kind>")
def api(kind):
    require_role("engineer", "manager")
    if kind not in REPORTS:
        raise InputError("Выберите существующий отчёт.")
    download = request.args.get("download")
    report = REPORTS[kind]
    values = table_values(kind, request.args, for_csv=download == "csv")
    headers = list(report["columns"].values())
    if download == "pdf":
        return Response(
            build_report_pdf(report["title"], headers, values, report["pdf_widths"]),
            content_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="briefings-{kind}.pdf"'},
        )
    if download != "csv":
        return jsonify(headers=headers, rows=values)
    stream = StringIO(newline="")
    writer = csv.writer(stream, delimiter=";")
    writer.writerow(headers)
    writer.writerows([csv_value(value) for value in values_row] for values_row in values)
    return Response(
        stream.getvalue().encode("utf-8-sig"), content_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="briefings-{kind}.csv"'},
    )
