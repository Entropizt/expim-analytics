-- Аналитический отчёт: выручка, расходы и маржинальный доход до FIFO
-- по товарам в разрезе маркетплейсов (SQLite). Период: :date_from / :date_to.

WITH period_sales AS (
    -- Продажи периода с выручкой и разбивкой расходов.
    SELECT COALESCE(s.marketplace, 'N/A') AS marketplace,
           COALESCE(p.name, 'Без названия') AS product_name,
           CAST(s.qty AS INTEGER) AS qty,
           CAST(s.qty AS REAL) * s.unit_price AS revenue,
           COALESCE(s.commission, 0.0) AS commission,
           COALESCE(s.logistics, 0.0) AS logistics,
           COALESCE(s.ads, 0.0) AS ads
    FROM sales AS s
    JOIN products AS p ON p.id = s.product_id
    WHERE (:date_from = '' OR s.sale_date >= :date_from)
      AND (:date_to = '' OR s.sale_date <= :date_to)
),
aggregated AS (
    -- Агрегация по связке «товар + маркетплейс».
    SELECT product_name, marketplace,
           SUM(qty) AS qty_sold,
           SUM(revenue) AS revenue,
           SUM(commission) AS commission,
           SUM(logistics) AS logistics,
           SUM(ads) AS ads,
           SUM(commission + logistics + ads) AS total_expenses
    FROM period_sales
    GROUP BY product_name, marketplace
)
SELECT product_name, marketplace, qty_sold,
       ROUND(revenue, 2) AS revenue,
       ROUND(commission, 2) AS commission,
       ROUND(logistics, 2) AS logistics,
       ROUND(ads, 2) AS ads,
       ROUND(total_expenses, 2) AS total_expenses,
       -- Маржинальный доход до FIFO: выручка минус расходы маркетплейса.
       ROUND(revenue - total_expenses, 2) AS margin_income_before_fifo,
       ROUND(CASE WHEN revenue > 0
                  THEN 100.0 * (revenue - total_expenses) / revenue ELSE 0.0 END, 2) AS margin_pct
FROM aggregated
ORDER BY product_name, marketplace;
