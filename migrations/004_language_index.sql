CREATE INDEX records_language ON records(version DESC) INCLUDE(lang) WHERE lang IS NOT NULL;
