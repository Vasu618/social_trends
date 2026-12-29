CREATE TABLE events (
  n bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
  id text PRIMARY KEY, record_id text NOT NULL,
  kind text NOT NULL CHECK(kind IN ('like','repost','reply','follow','post')),
  op text NOT NULL CHECK(op IN ('create','update','delete')),
  ts timestamptz NOT NULL, received timestamptz NOT NULL,
  stored timestamptz NOT NULL DEFAULT clock_timestamp(),
  source text NOT NULL, seq bigint NOT NULL,
  topic text NOT NULL, part smallint NOT NULL, off_k bigint NOT NULL,
  UNIQUE (topic,part,off_k)
);
CREATE INDEX events_time ON events(ts);
CREATE INDEX events_trace ON events(record_id);
-- One current version per AT URI. Tombstones prevent stale replay resurrection.
CREATE TABLE records (
  record_id text PRIMARY KEY,
  version bigint UNIQUE NOT NULL REFERENCES events(n) ON DELETE CASCADE,
  actor text, target text, parent text, body text, lang text
);
CREATE INDEX records_target ON records(target) WHERE target IS NOT NULL;
CREATE INDEX records_parent ON records(parent) WHERE parent IS NOT NULL;
CREATE TABLE rejected (
  topic text, part smallint, off_k bigint, reason text NOT NULL,
  noticed timestamptz DEFAULT now(), PRIMARY KEY(topic,part,off_k)
);
CREATE TABLE pipeline (
  service text PRIMARY KEY, updated timestamptz NOT NULL DEFAULT now(), detail jsonb NOT NULL
);
