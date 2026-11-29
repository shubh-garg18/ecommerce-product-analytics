-- Raw landing zone. Every source column is TEXT so that no row is rejected at load
-- time; type problems are detected and flagged later instead of silently dropped.

-- name: create_schemas
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS stg;
CREATE SCHEMA IF NOT EXISTS mart;

-- name: create_raw_events
DROP TABLE IF EXISTS raw.events CASCADE;
CREATE TABLE raw.events (
    raw_id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,  -- load order = file order
    source_file   text NOT NULL,
    event_time    text,
    event_type    text,
    product_id    text,
    category_id   text,
    category_code text,
    brand         text,
    price         text,
    user_id       text,
    user_session  text
);
