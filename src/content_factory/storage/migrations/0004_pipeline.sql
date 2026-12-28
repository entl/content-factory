-- What the pipeline needs: the ideas, what a step run produced and until when it
-- waits, and which step run a decision came from. The checkpoint saver's own
-- tables are not here: `migrate` creates them outside this transaction.

CREATE TABLE ideas (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id text NOT NULL,
    slug text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9][a-z0-9-]*$'),
    path text NOT NULL, -- relative to DATA_DIR
    status text NOT NULL CHECK (status IN ('inbox', 'started', 'dropped')),
    serial_id bigint,
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    UNIQUE (id, channel_id),
    FOREIGN KEY (serial_id, channel_id) REFERENCES serials (id, channel_id)
);

ALTER TABLE step_runs
    ADD COLUMN idea_id bigint,
    ADD COLUMN result jsonb,
    ADD COLUMN waits_until timestamptz,
    ADD FOREIGN KEY (idea_id, channel_id) REFERENCES ideas (id, channel_id),
    -- One run for the same work, step and round, also when an id is null.
    ADD CONSTRAINT step_runs_work_key
        UNIQUE NULLS NOT DISTINCT (idea_id, serial_id, episode_id, step, round);

ALTER TABLE decisions
    ADD COLUMN step_run_id bigint UNIQUE,
    ADD FOREIGN KEY (step_run_id, channel_id) REFERENCES step_runs (id, channel_id);
