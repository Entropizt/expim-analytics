# Архитектура EXPIM (Задание 1)

Целевая система учёта маржинальности селлера Ozon и Wildberries. Прототип из `README.md` —
облегчённая модель этих же слоёв на SQLite; здесь зафиксирована схема роста до боевой системы.

## 1. Контур системы

```mermaid
flowchart LR
    subgraph SRC["Источники данных"]
        OZ["Ozon Seller API<br/>postings, transactions, stocks"]
        WB["WB Statistics API<br/>orders, finances, warehouses"]
        MAN["Ручной ввод / CSV<br/>закупки, себестоимость"]
    end
    subgraph ETL["ETL и идемпотентный буфер"]
        JOB["Планировщик выгрузок<br/>watermark, ретраи, rate-limit"]
        RAW[("raw_events<br/>сырой payload + хэш")]
        NORM["Нормализация<br/>маппинг внешних SKU, единиц, валют"]
        BUF[("staging_buffer<br/>UNIQUE по внешнему id")]
    end
    subgraph CORE["Ядро учёта и БД"]
        FIFO["Движок FIFO<br/>списание партий по received_at"]
        POST["Менеджер проводок<br/>версионирование задним числом"]
        DB[("PostgreSQL<br/>products, mappings, batches,<br/>sales, financial_ledger")]
    end
    subgraph MARTS["Аналитические витрины"]
        MV_PNL["mv_pnl_by_product"]
        MV_MKT["mv_pnl_by_marketplace"]
        MV_STOCK["mv_stock_valuation"]
    end
    subgraph CONS["Потребители"]
        UI["Web UI дашборд"]
        AI["ИИ-ассистенты<br/>NL-вопросы по витринам"]
    end
    OZ --> JOB
    WB --> JOB
    MAN --> BUF
    JOB --> RAW --> NORM --> BUF --> FIFO --> POST --> DB
    DB --> MV_PNL --> UI
    DB --> MV_MKT --> UI
    DB --> MV_STOCK --> UI
    MV_PNL --> AI
    DB -. "события sale.posted / restock.posted" .-> AI
```

## 2. Схема БД (SQL DDL)

```sql
-- Внутренний справочник товаров: один SKU = одна строка независимо от площадок.
CREATE TABLE products (
    product_id  BIGSERIAL   PRIMARY KEY,
    sku         TEXT        NOT NULL UNIQUE,           -- внутренний артикул
    name        TEXT        NOT NULL,
    category    TEXT,
    is_active   BOOLEAN     NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Один товар продаётся под разными артикулами: Ozon offer_id, WB nm-id.
CREATE TABLE marketplace_mappings (
    mapping_id   BIGSERIAL   PRIMARY KEY,
    product_id   BIGINT      NOT NULL REFERENCES products(product_id),
    marketplace  TEXT        NOT NULL CHECK (marketplace IN ('ozon','wb','yandex','other')),
    external_sku TEXT        NOT NULL,                 -- offer_id / nm-id площадки
    seller_id    TEXT,                                 -- магазин в личном кабинете
    variant      TEXT,                                 -- размер, цвет, комплектация
    valid_from   DATE        NOT NULL DEFAULT CURRENT_DATE,
    valid_to     DATE,                                 -- смена артикула без потери истории
    UNIQUE (marketplace, external_sku, valid_from)
);
-- Активный маппинг на внешнюю позицию может быть только один.
CREATE UNIQUE INDEX uq_mapping_active ON marketplace_mappings (marketplace, external_sku) WHERE valid_to IS NULL;
-- Партии поступлений — носители себестоимости для FIFO.
CREATE TABLE stock_batches (
    batch_id      BIGSERIAL     PRIMARY KEY,
    product_id    BIGINT        NOT NULL REFERENCES products(product_id),
    warehouse     TEXT          NOT NULL DEFAULT 'main',
    source        TEXT          NOT NULL CHECK (source IN ('purchase','transfer','return')),
    received_at   TIMESTAMPTZ   NOT NULL,
    qty_received  NUMERIC(12,3) NOT NULL CHECK (qty_received > 0),
    qty_remaining NUMERIC(12,3) NOT NULL CHECK (qty_remaining >= 0),
    unit_cost     NUMERIC(12,2) NOT NULL CHECK (unit_cost >= 0),
    currency      CHAR(3)       NOT NULL DEFAULT 'RUB',
    fx_rate       NUMERIC(10,4) NOT NULL DEFAULT 1,
    external_doc  TEXT,                                -- id документа поставки из API
    UNIQUE (source, external_doc, product_id)          -- повторная выгрузка не удваивает партию
);
CREATE INDEX ix_batches_fifo ON stock_batches (product_id, warehouse, received_at) WHERE qty_remaining > 0;
-- Продажи: одна строка = одна отгрузка площадки; покрытие партиями — в fifo_postings.
CREATE TABLE sales (
    sale_id      BIGSERIAL     PRIMARY KEY,
    product_id   BIGINT        NOT NULL REFERENCES products(product_id),
    marketplace  TEXT          NOT NULL CHECK (marketplace IN ('ozon','wb','yandex','other')),
    mapping_id   BIGINT        REFERENCES marketplace_mappings(mapping_id),
    external_id  TEXT          NOT NULL,               -- posting / order id площадки
    sold_at      TIMESTAMPTZ   NOT NULL,
    warehouse    TEXT          NOT NULL DEFAULT 'main',
    qty          NUMERIC(12,3) NOT NULL CHECK (qty > 0),
    unit_price   NUMERIC(12,2) NOT NULL,
    fees         JSONB         NOT NULL DEFAULT '{}', -- commission, logistics, advertising
    status       TEXT          NOT NULL DEFAULT 'posted',
    UNIQUE (marketplace, external_id)                  -- идемпотентность приёма продаж
);
-- Финансовый регистр с версионированием задним числом: корректировка не переписывает
-- историю, а закрывает старую версию и добавляет новую с версией на 1 больше.
CREATE TABLE financial_ledger (
    ledger_id     BIGSERIAL     PRIMARY KEY,
    entity_type   TEXT          NOT NULL CHECK (entity_type IN ('sale','purchase','return','fee','correction')),
    entity_id     BIGINT        NOT NULL,
    product_id    BIGINT        NOT NULL REFERENCES products(product_id),
    marketplace   TEXT,
    posted_at     TIMESTAMPTZ   NOT NULL,              -- дата хозяйственного факта
    component     TEXT          NOT NULL DEFAULT 'other',
    amount        NUMERIC(14,2) NOT NULL,              -- знаковая проводка
    version       INTEGER       NOT NULL DEFAULT 1,
    valid_from    TIMESTAMPTZ   NOT NULL DEFAULT now(),-- версия действует с этого момента
    valid_to      TIMESTAMPTZ,                         -- NULL = актуальная версия
    is_current    BOOLEAN       NOT NULL DEFAULT TRUE,
    changed_by    TEXT          NOT NULL DEFAULT 'etl',
    change_reason TEXT,
    superseded_at TIMESTAMPTZ                          -- момент закрытия предыдущей версии
);
CREATE UNIQUE INDEX uq_ledger_version ON financial_ledger (entity_type, entity_id, component, version);
CREATE INDEX ix_ledger_period ON financial_ledger (posted_at, product_id) WHERE is_current;
```

## 3. Обоснование решений

- **Идемпотентный буфер.** Площадки отдают одни операции повторно и меняют суммы задним числом,
  а `UNIQUE`-ограничения в `sales` и `stock_batches` делают повтор выгрузки пустой операцией.
- **Слой маппинга.** `marketplace_mappings` с `valid_from/valid_to` привязывает `offer_id` и
  `nm-id` к внутреннему SKU, не заставляя переписывать уже закрытые периоды.
- **FIFO по `received_at`.** Себестоимость списывается детерминированно, а отчёт за закрытый
  месяц не меняется из-за новых поступлений и внесённых позже правок.
- **Версионирование вместо UPDATE.** Правка закрывает старую проводку (`valid_to`, `superseded_at`)
  и создаёт `version + 1`: витрины читают `is_current`, ретроспективный отчёт — версию на дату.
- **Витрины вместо тяжёлых запросов к OLTP.** Агрегаты обновляются батчами, поэтому дашборд и
  ИИ-ассистенты читают готовые числа и не мешают приёму новых данных.

## 4. Новые модули без переработки ядра

Ядро знает только о фактах (партия, продажа, проводка) и публикует события `sale.posted`,
`restock.posted`, `ledger.revised`. Новый модуль — юнит-экономика, прогноз спроса, чат-бот или
коннектор «Яндекс.Маркета» — подписывается на события либо читает витрины и добавляет свою
таблицу-надстройку со ссылкой на `product_id`/`sale_id`: схема ядра остаётся неизменной.
