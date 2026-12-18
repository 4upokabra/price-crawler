CREATE TABLE IF NOT EXISTS products (
    id          bigserial PRIMARY KEY,
    source      text        NOT NULL,
    external_id text        NOT NULL,   -- UPC, product id: stable across URL changes
    url         text        NOT NULL,
    title       text        NOT NULL,
    category    text,
    currency    char(3)     NOT NULL,
    in_stock    integer,
    rating      smallint,
    first_seen  timestamptz NOT NULL DEFAULT now(),
    last_seen   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source, external_id)        -- deduplication across crawls and URLs
);

CREATE TABLE IF NOT EXISTS prices (
    product_id  bigint        NOT NULL REFERENCES products (id) ON DELETE CASCADE,
    price       numeric(12,2) NOT NULL,
    observed_at timestamptz   NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (product_id, observed_at)
);

CREATE TABLE IF NOT EXISTS crawl_runs (
    id            bigserial PRIMARY KEY,
    run_id        text        NOT NULL,
    spider        text        NOT NULL,
    started_at    timestamptz NOT NULL,
    finished_at   timestamptz NOT NULL,
    requests      integer     NOT NULL,
    responses_ok  integer     NOT NULL,
    not_modified  integer     NOT NULL,
    failed        integer     NOT NULL,
    retries       integer     NOT NULL,
    items         integer     NOT NULL,
    price_changes integer     NOT NULL,
    pages_per_min numeric(10,1) NOT NULL,
    success_rate  numeric(6,4)  NOT NULL,
    via_proxies   boolean     NOT NULL,
    stats         jsonb       NOT NULL
);
