CREATE TABLE scores (
  bucket timestamptz PRIMARY KEY REFERENCES activity(bucket) ON DELETE CASCADE,
  model_version integer NOT NULL, score real NOT NULL, cutoff real NOT NULL,
  baseline real NOT NULL, baseline_cutoff real NOT NULL,
  created timestamptz NOT NULL DEFAULT now()
);
