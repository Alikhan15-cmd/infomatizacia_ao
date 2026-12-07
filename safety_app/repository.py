from pathlib import Path

import psycopg
from flask import current_app, g
from psycopg.rows import dict_row


class InputError(ValueError):
    pass


def db():
    if "db" not in g:
        g.db = psycopg.connect(
            current_app.config["DATABASE_URL"], row_factory=dict_row, autocommit=True
        )
    return g.db


def close_db(error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def init_db():
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    with db().transaction():
        db().execute(schema)


def rows(query, params=()):
    return db().execute(query, params).fetchall()


def row(query, params=()):
    return db().execute(query, params).fetchone()


def write(query, params=()):
    db().execute(query, params)


def save_row(table, key, values, item_id=None):
    # Имена таблиц и полей поступают из кода, значения передаются отдельными параметрами.
    if item_id is None:
        columns = ", ".join(values)
        placeholders = ", ".join(["%s"] * len(values))
        return row(
            f"INSERT INTO {table} ({columns}) VALUES ({placeholders}) RETURNING {key}",
            tuple(values.values()),
        )[key]
    assignments = ", ".join(f"{column} = %s" for column in values)
    result = row(
        f"UPDATE {table} SET {assignments} WHERE {key} = %s RETURNING {key}",
        (*values.values(), item_id),
    )
    return result[key] if result else None


def delete_row(table, key, item_id):
    return row(f"DELETE FROM {table} WHERE {key} = %s RETURNING {key}", (item_id,))
