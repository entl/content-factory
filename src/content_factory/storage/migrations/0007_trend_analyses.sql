-- The analyses of the trends: the one that is requested, running or waiting, and
-- the ended ones, which say when the next is due and what was read.

ALTER TABLE decisions ADD UNIQUE (id, channel_id);

CREATE TABLE trend_analyses (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id text NOT NULL,
    origin text NOT NULL CHECK (origin IN ('schedule', 'owner')),
    status text NOT NULL CHECK (
        status IN ('requested', 'running', 'waiting', 'succeeded', 'failed')
    ),
    instructions text NOT NULL, -- the owner's, blank without any
    requested_at timestamptz NOT NULL,
    waits_until timestamptz, -- when the last wait for the plan ends
    ended_at timestamptz,
    result jsonb, -- the accepted result
    changes jsonb, -- what it writes, fixed before the first write
    read_until jsonb, -- by source, the newest collection that was read
    decision_id bigint UNIQUE, -- the question its failure opened
    answered_at timestamptz, -- when that answer was acted on
    CHECK ((ended_at IS NULL) = (status IN ('requested', 'running', 'waiting'))),
    FOREIGN KEY (decision_id, channel_id) REFERENCES decisions (id, channel_id)
);

-- Two requests at once give one analysis.
CREATE UNIQUE INDEX trend_analyses_one_unfinished
    ON trend_analyses (channel_id) WHERE ended_at IS NULL;
