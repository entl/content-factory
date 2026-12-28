-- When every notifier was last told of the decision. NULL: still to be asked.
ALTER TABLE decisions ADD COLUMN asked_at timestamptz;
