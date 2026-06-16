-- Warehouse BC — its own schema, shaped after the aggregate (not after oc_product).
-- No oc_ prefix, no description (Catalog owns it), name is the projection the
-- aggregate carries, price_cents+currency a snapshot (Pricing is authoritative).
-- Idempotent: safe to apply on every migration run.

CREATE TABLE IF NOT EXISTS articles (
    id          INT          NOT NULL,
    sku         VARCHAR(32)  NOT NULL,
    name        VARCHAR(255) NOT NULL,
    price_cents BIGINT       NOT NULL,
    currency    CHAR(3)      NOT NULL,
    quantity    INT          NOT NULL,
    subtract    TINYINT(1)   NOT NULL,
    minimum     INT          NOT NULL,
    PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS variant_stocks (
    id         INT        NOT NULL,
    article_id INT        NOT NULL,
    quantity   INT        NOT NULL,
    subtract   TINYINT(1) NOT NULL,
    PRIMARY KEY (id),
    INDEX idx_variant_article (article_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
