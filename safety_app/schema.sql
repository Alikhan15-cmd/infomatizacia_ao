CREATE TABLE IF NOT EXISTS departments (
    id_department serial PRIMARY KEY,
    department_name varchar(100) NOT NULL UNIQUE CHECK (btrim(department_name) <> ''),
    id_parent integer REFERENCES departments(id_department),
    CHECK (id_parent <> id_department)
);

CREATE TABLE IF NOT EXISTS positions (
    id_position serial PRIMARY KEY,
    position_name varchar(100) NOT NULL UNIQUE CHECK (btrim(position_name) <> '')
);

CREATE TABLE IF NOT EXISTS employees (
    id_employee serial PRIMARY KEY,
    tab_number varchar(30) NOT NULL UNIQUE CHECK (btrim(tab_number) <> ''),
    surname varchar(50) NOT NULL CHECK (btrim(surname) <> ''),
    first_name varchar(50) NOT NULL CHECK (btrim(first_name) <> ''),
    patronymic varchar(50),
    id_department integer NOT NULL REFERENCES departments(id_department),
    id_position integer NOT NULL REFERENCES positions(id_position),
    is_active boolean NOT NULL DEFAULT true,
    hire_date date NOT NULL
);

CREATE TABLE IF NOT EXISTS briefing_types (
    id_briefing_type serial PRIMARY KEY,
    type_name varchar(100) NOT NULL UNIQUE CHECK (btrim(type_name) <> ''),
    validity_months integer NOT NULL DEFAULT 0 CHECK (validity_months >= 0),
    description varchar(255)
);

CREATE TABLE IF NOT EXISTS instructors (
    id_instructor serial PRIMARY KEY,
    id_employee integer NOT NULL REFERENCES employees(id_employee),
    appointment_order varchar(100) NOT NULL CHECK (btrim(appointment_order) <> ''),
    appointment_date date NOT NULL,
    UNIQUE (id_employee, appointment_order, appointment_date)
);

CREATE TABLE IF NOT EXISTS briefing_records (
    id_record serial PRIMARY KEY,
    id_employee integer NOT NULL REFERENCES employees(id_employee),
    id_briefing_type integer NOT NULL REFERENCES briefing_types(id_briefing_type),
    id_instructor integer NOT NULL REFERENCES instructors(id_instructor),
    briefing_date date NOT NULL,
    status varchar(20) NOT NULL CHECK (status IN ('passed', 'failed')),
    next_due_date date,
    notes varchar(255),
    CHECK (next_due_date IS NULL OR (status = 'passed' AND next_due_date > briefing_date))
);

CREATE TABLE IF NOT EXISTS roles (
    id_role serial PRIMARY KEY,
    role_name varchar(50) NOT NULL UNIQUE,
    description varchar(255)
);

CREATE TABLE IF NOT EXISTS users (
    id_user serial PRIMARY KEY,
    username varchar(100) NOT NULL UNIQUE,
    password_hash varchar(255) NOT NULL,
    full_name varchar(150) NOT NULL,
    id_role integer NOT NULL REFERENCES roles(id_role),
    id_employee integer REFERENCES employees(id_employee),
    created_at timestamp NOT NULL DEFAULT now()
);

-- Приведение русского текста к нижнему регистру и при сортировке базы C.
CREATE OR REPLACE FUNCTION search_text(value text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT translate(lower(value), 'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ',
                                   'абвгдеёжзийклмнопрстуфхцчшщъыьэюя')
$$;

CREATE UNIQUE INDEX IF NOT EXISTS unique_department_name ON departments (search_text(department_name));
CREATE UNIQUE INDEX IF NOT EXISTS unique_position_name ON positions (search_text(position_name));
CREATE UNIQUE INDEX IF NOT EXISTS unique_briefing_type_name ON briefing_types (search_text(type_name));
CREATE INDEX IF NOT EXISTS record_employee_type_date
    ON briefing_records (id_employee, id_briefing_type, briefing_date DESC, id_record DESC);
CREATE INDEX IF NOT EXISTS record_briefing_date ON briefing_records (briefing_date);

INSERT INTO roles (role_name, description) VALUES
    ('engineer', 'Специалист по охране труда'),
    ('instructor', 'Инструктирующий'),
    ('manager', 'Руководитель подразделения')
ON CONFLICT (role_name) DO NOTHING;
