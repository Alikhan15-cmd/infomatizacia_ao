from flask import abort, g


def require_role(*roles):
    if g.user["role_name"] not in roles:
        abort(403)


def department_scope():
    if g.user["role_name"] == "manager":
        # У руководителя без карточки сотрудника нет доступных подразделений.
        return g.user["id_department"] or 0
    return None
