-- Why an analysis failed: the fixed cause that code wrote. Null for the ones
-- that failed before it was saved.

ALTER TABLE trend_analyses ADD COLUMN failure_reason text;
