"""Аналитический слой: FIFO-себестоимость и показатели дашборда.

Модуль строит хронологическую очередь партий по каждому товару, последовательно
списывает quantity продаж в порядке FIFO и агрегирует метрики выбранного периода.
"""

from collections import defaultdict, deque
from typing import Any, Dict, List, Optional, Tuple

import db


def _round(value: float) -> float:
    """Округляет денежное значение до копеек."""
    return round(float(value or 0.0), 2)


def _percent(part: float, whole: float) -> float:
    """Доля в процентах от базы; при пустой базе возвращает 0.0."""
    return round(100.0 * float(part) / float(whole), 2) if whole else 0.0


def _in_range(date_value: str, date_from: str, date_to: str) -> bool:
    """Проверяет попадание даты в непустые границы периода."""
    if date_from and str(date_value) < date_from:
        return False
    if date_to and str(date_value) > date_to:
        return False
    return True


def _product_names(products: List[Dict[str, Any]]) -> Dict[int, str]:
    """Сопоставляет id товара с его названием."""
    return {int(p["id"]): str(p.get("name") or "") for p in products}


def _build_queues(purchases: List[Dict[str, Any]]) -> Dict[int, deque]:
    """Создает FIFO-очереди партий по товарам в хронологическом порядке."""
    queues: Dict[int, deque] = defaultdict(deque)
    for purchase in sorted(purchases, key=lambda p: (str(p.get("purchase_date") or ""), int(p["id"]))):
        qty = int(purchase.get("qty") or 0)
        if qty <= 0:
            continue
        queues[int(purchase["product_id"])].append({
            "date": str(purchase.get("purchase_date") or ""),
            "qty": qty,
            "unit_cost": float(purchase.get("unit_cost") or 0.0),
        })
    return queues


def _consume_fifo(queue: deque, qty: int) -> Tuple[List[Dict[str, Any]], float]:
    """Списывает qty из очереди партий, возвращая партии и себестоимость."""
    batches: List[Dict[str, Any]] = []
    cogs = 0.0
    remaining = int(qty)
    while remaining > 0 and queue:
        batch = queue[0]
        take = min(remaining, int(batch["qty"]))
        batch["qty"] -= take
        remaining -= take
        cogs += take * batch["unit_cost"]
        batches.append({"date": batch["date"], "qty": take, "unit_cost": batch["unit_cost"]})
        if batch["qty"] <= 0:
            queue.popleft()
    return batches, cogs


def calculate_dashboard(db_path: str = db.DEFAULT_DB, date_from: Optional[str] = None,
                        date_to: Optional[str] = None) -> Dict[str, Any]:
    """Считает KPI, остатки и разрезы по товарам/площадкам за период."""
    date_from = str(date_from).strip() if date_from else ""
    date_to = str(date_to).strip() if date_to else ""
    data = db.fetch_all_data(db_path)
    names = _product_names(data.get("products", []))
    purchases = sorted(data.get("purchases", []),
                       key=lambda p: (str(p.get("purchase_date") or ""), int(p["id"])))
    sales = sorted(data.get("sales", []),
                   key=lambda s: (str(s.get("sale_date") or ""), int(s["id"])))

    queues = _build_queues(purchases)
    enriched: List[Dict[str, Any]] = []
    for sale in sales:
        qty = int(sale.get("qty") or 0)
        batches, cogs = _consume_fifo(queues.get(int(sale["product_id"]), deque()), qty)
        revenue = qty * float(sale.get("unit_price") or 0.0)
        expenses = (float(sale.get("commission") or 0.0) + float(sale.get("logistics") or 0.0)
                    + float(sale.get("ads") or 0.0))
        enriched.append({
            "id": int(sale["id"]),
            "sale_date": str(sale.get("sale_date") or ""),
            "marketplace": str(sale.get("marketplace") or ""),
            "product_id": int(sale["product_id"]),
            "product_name": names.get(int(sale["product_id"]), ""),
            "qty": qty,
            "unit_price": float(sale.get("unit_price") or 0.0),
            "revenue": _round(revenue),
            "cogs_fifo": _round(cogs),
            "expenses": _round(expenses),
            "profit": _round(revenue - cogs - expenses),
            "fifo_batches": batches,
        })

    period = [s for s in enriched if _in_range(s["sale_date"], date_from, date_to)]
    stock_value = _round(sum(b["qty"] * b["unit_cost"] for q in queues.values() for b in q))
    revenue = _round(sum(s["revenue"] for s in period))
    cogs = _round(sum(s["cogs_fifo"] for s in period))
    expenses = _round(sum(s["expenses"] for s in period))
    net_profit = _round(revenue - cogs - expenses)

    inventory: Dict[str, Dict[str, Any]] = {}
    for product_id, queue in queues.items():
        name = names.get(product_id, "")
        inventory[name] = {"product_name": name,
                           "qty_left": sum(int(b["qty"]) for b in queue),
                           "stock_value": _round(sum(b["qty"] * b["unit_cost"] for b in queue))}

    by_product: Dict[str, Dict[str, Any]] = {}
    by_market: Dict[str, Dict[str, Any]] = {}
    for sale in period:
        row = by_product.setdefault(sale["product_name"], {
            "product_name": sale["product_name"], "qty_sold": 0, "revenue": 0.0,
            "cogs_fifo": 0.0, "expenses": 0.0, "net_profit": 0.0})
        row["qty_sold"] += sale["qty"]
        for key in ("revenue", "cogs_fifo", "expenses"):
            row[key] += sale[key]
        market = by_market.setdefault(sale["marketplace"], {
            "marketplace": sale["marketplace"], "revenue": 0.0, "commission": 0.0,
            "logistics": 0.0, "ads": 0.0, "expenses": 0.0, "net_profit": 0.0})
        market["revenue"] += sale["revenue"]
        for key in ("commission", "logistics", "ads", "expenses"):
            market[key] += float(sale.get(key) or 0.0)
        market["net_profit"] += sale["revenue"] - sale["cogs_fifo"] - sale["expenses"]

    for row in by_product.values():
        row["net_profit"] = _round(row["revenue"] - row["cogs_fifo"] - row["expenses"])
        for key in ("revenue", "cogs_fifo", "expenses"):
            row[key] = _round(row[key])
        row["margin_pct"] = _percent(row["net_profit"], row["revenue"])
    for row in by_market.values():
        for key in ("revenue", "commission", "logistics", "ads", "expenses", "net_profit"):
            row[key] = _round(row[key])

    return {
        "period": {"date_from": date_from or None, "date_to": date_to or None},
        "kpi": {"revenue": revenue, "cogs_fifo": cogs, "expenses": expenses,
                "net_profit": net_profit, "margin_pct": _percent(net_profit, revenue),
                "stock_value": stock_value},
        "inventory": sorted(inventory.values(), key=lambda r: r["product_name"]),
        "by_product": sorted(by_product.values(), key=lambda r: r["product_name"]),
        "by_marketplace": sorted(by_market.values(), key=lambda r: r["marketplace"]),
        "sales": period,
        "purchases": [{"id": int(p["id"]), "purchase_date": str(p.get("purchase_date") or ""),
                       "product_name": names.get(int(p["product_id"]), ""),
                       "qty": int(p.get("qty") or 0),
                       "unit_cost": float(p.get("unit_cost") or 0.0),
                       "total_cost": _round(int(p.get("qty") or 0) * float(p.get("unit_cost") or 0.0))}
                      for p in purchases if _in_range(p.get("purchase_date") or "", date_from, date_to)],
    }
