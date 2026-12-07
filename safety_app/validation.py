import re
from datetime import date

from .repository import InputError


def text(data, field, label, limit, required=True):
    value = data.get(field, "")
    if not isinstance(value, str):
        raise InputError(f"Проверьте поле «{label}».")
    if "\x00" in value:
        raise InputError(f"Поле «{label}» содержит недопустимый символ.")
    value = value.strip()
    if not value and required:
        raise InputError(f"Заполните поле «{label}».")
    if len(value) > limit:
        raise InputError(f"Поле «{label}» допускает до {limit} символов.")
    return value or None


def number(data, field, label, minimum=1, required=True):
    value = data.get(field)
    if value is None or value == "":
        if required:
            raise InputError(f"Укажите значение поля «{label}».")
        return None
    if isinstance(value, bool) or not re.fullmatch(r"[0-9]{1,10}", str(value)):
        raise InputError(f"Проверьте поле «{label}».")
    result = int(value)
    if not minimum <= result <= 2147483647:
        raise InputError(f"Проверьте поле «{label}».")
    return result


def calendar_date(data, field, label, required=True):
    value = data.get(field)
    if value is None or value == "":
        if required:
            raise InputError(f"Укажите поле «{label}».")
        return None
    try:
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError
        return date.fromisoformat(value)
    except ValueError as error:
        raise InputError(f"Укажите корректную дату в поле «{label}».") from error


def date_range(data, required=False):
    start = calendar_date(data, "start", "Дата с", required)
    end = calendar_date(data, "end", "Дата по", required)
    if start and end and start > end:
        raise InputError("Дата начала должна быть раньше даты окончания или совпадать с ней.")
    return start, end
