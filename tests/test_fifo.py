"""Тесты FIFO-аналитики: дашборд, фильтр по датам и пересчёт остатков.

Кейсы работают с изолированной БД во временной директории: база создаётся
через db.init_db и наполняется демо-данными db.seed_if_empty, поэтому
ожидаемые суммы фиксированы и не зависят от боевого analytics.db.
"""

import os
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import analytics  # noqa: E402
import db  # noqa: E402


class BaseFifoTestCase(unittest.TestCase):
    """Общая инфраструктура: временная БД, инициализация и сидинг данных."""

    @classmethod
    def setUpClass(cls):
        """Создаёт временный каталог и инициализирует БД с демо-данными."""
        cls._tmp = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls._tmp.name, "test_analytics.db")
        db.init_db(cls.db_path)
        db.seed_if_empty(cls.db_path)

    @classmethod
    def tearDownClass(cls):
        """Удаляет временный каталог после завершения кейсов класса."""
        cls._tmp.cleanup()

    def kpi(self, date_from=None, date_to=None):
        """Возвращает блок kpi дашборда для переданного периода."""
        return analytics.calculate_dashboard(self.db_path, date_from=date_from,
                                             date_to=date_to)["kpi"]


class TestDashboardTotals(BaseFifoTestCase):
    """Проверка итоговых показателей по всему объёму демо-данных."""

    def test_dashboard_totals(self):
        """Полный период даёт ожидаемую выручку, себестоимость и прибыль."""
        kpi = self.kpi()
        self.assertEqual(kpi["revenue"], 6900)
        self.assertEqual(kpi["cogs_fifo"], 4000)
        self.assertEqual(kpi["expenses"], 1290)
        self.assertEqual(kpi["net_profit"], 1610)
        self.assertEqual(kpi["stock_value"], 2800)

    def test_net_profit_matches_components(self):
        """Чистая прибыль равна выручка минус себестоимость минус расходы."""
        kpi = self.kpi()
        self.assertEqual(kpi["net_profit"],
                         kpi["revenue"] - kpi["cogs_fifo"] - kpi["expenses"])


class TestDateFilter(BaseFifoTestCase):
    """Проверка ограничения периода параметрами date_from / date_to."""

    def test_filtered_period(self):
        """Окно 06-07 декабря 2026 считает только попавшие в него продажи."""
        kpi = self.kpi(date_from="2026-12-06", date_to="2026-12-07")
        self.assertEqual(kpi["revenue"], 3900)
        self.assertEqual(kpi["cogs_fifo"], 2200)
        self.assertEqual(kpi["expenses"], 740)
        self.assertEqual(kpi["net_profit"], 960)

    def test_period_dates_returned(self):
        """Дашборд возвращает переданные границы периода без изменений."""
        dash = analytics.calculate_dashboard(self.db_path, date_from="2026-12-06",
                                             date_to="2026-12-07")
        self.assertEqual(dash["period"]["date_from"], "2026-12-06")
        self.assertEqual(dash["period"]["date_to"], "2026-12-07")


class TestNewSaleRecalculation(BaseFifoTestCase):
    """Проверка добавления продажи и пересчёта складского остатка."""

    def test_add_sale_updates_stock_value(self):
        """Продажа 1 шт «Товар А» уменьшает стоимость остатка до 1800."""
        before = self.kpi()["stock_value"]
        self.assertEqual(before, 2800)

        sale_id = db.add_sale("2026-12-08", "Ozon", "Товар А", 1, 1000.0,
                              0.0, 0.0, 0.0, db_path=self.db_path)
        self.assertGreater(sale_id, 0)

        kpi = self.kpi()
        self.assertEqual(kpi["stock_value"], 1800)
        self.assertEqual(kpi["revenue"], 7900)
        self.assertEqual(kpi["cogs_fifo"], 5000)

        inventory = {row["product_name"]: row
                     for row in analytics.calculate_dashboard(self.db_path)["inventory"]}
        self.assertEqual(inventory["Товар А"]["stock_value"], 0)
        self.assertEqual(inventory["Товар А"]["qty_left"], 0)
        self.assertEqual(inventory["Товар Б"]["stock_value"], 1800)


if __name__ == "__main__":
    unittest.main(verbosity=2)
