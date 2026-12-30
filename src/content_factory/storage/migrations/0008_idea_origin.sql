-- Who wrote an idea, and the ideas an analysis keeps before it saves them.

ALTER TABLE ideas ADD COLUMN origin text NOT NULL DEFAULT 'owner'
    CHECK (origin IN ('owner', 'researcher'));
-- The default was for the rows that were there: a new one names its origin.
ALTER TABLE ideas ALTER COLUMN origin DROP DEFAULT;

ALTER TABLE trend_analyses ADD COLUMN ideas jsonb; -- fixed with the changes
