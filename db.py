"""Слой доступа к данным на стандартном sqlite3.

Содержит схему аналитической базы, наполнение тестовыми данными и функции
добавления/чтения поступлений и продаж.
"""

import sqlite3
from typing import Any, Dict, List

DEFAULT_DB = "analytics.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY, sku TEXT UNIQUE, name TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS marketplace_mappings (
    id INTEGER PRIMARY KEY, product_id INTEGER, marketplace TEXT, external_sku TEXT);
CREATE TABLE IF NOT EXISTS purchases (
    id INTEGER PRIMARY KEY, purchase_date TEXT, product_id INTEGER, qty INTEGER, unit_cost REAL);
CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY, sale_date TEXT, marketplace TEXT, product_id INTEGER,
    qty INTEGER, unit_price REAL, commission REAL, logistics REAL, ads REAL);
"""

_PRODUCTS = (("SKU-A", "Товар А"), ("SKU-B", "Товар Б"))
_PURCHASES = (
    ("Товар А", "2026-12-01", 1, 800.0),
    ("Товар А", "2026-12-03", 3, 1000.0),
    ("Товар Б", "2026-12-04", 5, 600.0),
)
_SALES = (
    ("Товар А", "2026-12-05", "Ozon", 2, 1500.0, 300.0, 100.0, 150.0),
    ("Товар А", "2026-12-06", "WB", 1, 1500.0, 150.0, 50.0, 100.0),
    ("Товар Б", "2026-12-07", "Ozon", 2, 1200.0, 240.0, 120.0, 80.0),
)


def _connect(db_path: str) -> sqlite3.Connection:
    """Открывает соединение со словареподобными строками."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str = DEFAULT_DB) -> None:
    """Создаёт все таблицы, если они ещё не созданы."""
    conn = _connect(db_path)
    try:
        conn.executescript(_SCHEMA)
        conn.commit()
    finally:
        conn.close()


def _get_or_create_product(conn: sqlite3.Connection, product_name: str) -> int:
    """Ищет товар по name; при отсутствии создаёт с уникальным sku."""
    row = conn.execute("SELECT id FROM products WHERE name = ?", (product_name,)).fetchone()
    if row is not None:
        return int(row["id"])
    nxt = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM products").fetchone()[0]
    cur = conn.execute("INSERT INTO products (sku, name) VALUES (?, ?)",
                       ("SKU-NEW-%d" % nxt, product_name))
    return int(cur.lastrowid)


def seed_if_empty(db_path: str = DEFAULT_DB) -> None:
    """Заполняет базу тестовыми данными, если таблица products пуста."""
    conn = _connect(db_path)
    try:
        conn.executescript(_SCHEMA)
        if conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] > 0:
            return
        ids: Dict[str, int] = {}
        for sku, name in _PRODUCTS:
            ids[name] = int(conn.execute("INSERT INTO products (sku, name) VALUES (?, ?)",
                                         (sku, name)).lastrowid)
        conn.executemany("INSERT INTO purchases (purchase_date, product_id, qty, unit_cost)"
                         " VALUES (?, ?, ?, ?)",
                         [(d, ids[n], q, c) for n, d, q, c in _PURCHASES])
        conn.executemany("INSERT INTO sales (sale_date, marketplace, product_id, qty,"
                         " unit_price, commission, logistics, ads) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         [(d, m, ids[n], q, p, cm, lg, ad)
                          for n, d, m, q, p, cm, lg, ad in _SALES])
        conn.commit()
    finally:
        conn.close()


def add_purchase(purchase_date: str, product_name: str, qty: int, unit_cost: float,
                 db_path: str = DEFAULT_DB) -> int:
    """Добавляет поступление, возвращает id записи."""
    conn = _connect(db_path)
    try:
        conn.executescript(_SCHEMA)
        cur = conn.execute("INSERT INTO purchases (purchase_date, product_id, qty, unit_cost)"
                           " VALUES (?, ?, ?, ?)",
                           (purchase_date, _get_or_create_product(conn, product_name),
                            int(qty), float(unit_cost)))
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def add_sale(sale_date: str, marketplace: str, product_name: str, qty: int, unit_price: float,
             commission: float, logistics: float, ads: float,
             db_path: str = DEFAULT_DB) -> int:
    """Добавляет продажу, возвращает id записи."""
    conn = _connect(db_path)
    try:
        conn.executescript(_SCHEMA)
        cur = conn.execute("INSERT INTO sales (sale_date, marketplace, product_id, qty,"
                           " unit_price, commission, logistics, ads) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                           (sale_date, marketplace, _get_or_create_product(conn, product_name),
                            int(qty), float(unit_price), float(commission),
                            float(logistics), float(ads)))
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def fetch_all_data(db_path: str = DEFAULT_DB) -> Dict[str, List[Dict[str, Any]]]:
    """Возвращает продукты, поступления и продажи списками словарей."""
    conn = _connect(db_path)
    try:
        conn.executescript(_SCHEMA)
        data: Dict[str, List[Dict[str, Any]]] = {}
        for key, sql in (("products", "SELECT * FROM products ORDER BY id"),
                         ("purchases", "SELECT * FROM purchases ORDER BY id"),
                         ("sales", "SELECT * FROM sales ORDER BY id")):
            data[key] = [dict(r) for r in conn.execute(sql).fetchall()]
        return data
    finally:
        conn.close()
