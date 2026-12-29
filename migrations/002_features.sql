CREATE INDEX IF NOT EXISTS events_recent ON events(ts DESC,n DESC);
CREATE TABLE language_features(
  version bigint PRIMARY KEY REFERENCES events(n) ON DELETE CASCADE,
  terms text[] NOT NULL, sentiment text CHECK(sentiment IN ('positive','negative')),
  scored_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX features_words ON language_features USING gin(terms);
CREATE FUNCTION erase_features() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 DELETE FROM language_features WHERE version=OLD.version;
 RETURN NEW;
END $$;
CREATE TRIGGER erase_on_update AFTER UPDATE OF version ON records
FOR EACH ROW EXECUTE FUNCTION erase_features();
CREATE TABLE activity (
  bucket timestamptz PRIMARY KEY, volume int NOT NULL,
  posts int NOT NULL, likes int NOT NULL, replies int NOT NULL,
  reposts int NOT NULL, follows int NOT NULL, deleted int NOT NULL
);
