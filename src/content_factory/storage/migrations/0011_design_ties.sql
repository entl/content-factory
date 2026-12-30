-- A serial and the design job of its idea, from the serial's start until it
-- starts production or gives the design up.

ALTER TABLE design_jobs ADD UNIQUE (id, channel_id);

CREATE TABLE design_ties (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id text NOT NULL,
    serial_id bigint NOT NULL UNIQUE,
    design_job_id bigint NOT NULL,
    -- `waiting`: the vision is approved and production waits for the design.
    state text NOT NULL CHECK (state IN ('tied', 'waiting', 'ended')),
    decision_id bigint UNIQUE, -- the question after a job that was rejected
    UNIQUE (id, channel_id),
    FOREIGN KEY (serial_id, channel_id) REFERENCES serials (id, channel_id),
    FOREIGN KEY (design_job_id, channel_id)
        REFERENCES design_jobs (id, channel_id),
    FOREIGN KEY (decision_id, channel_id) REFERENCES decisions (id, channel_id)
);

-- The Telegram bot also tells once that a wait has started.
ALTER TABLE telegram_messages
    ADD COLUMN design_tie_id bigint REFERENCES design_ties (id),
    DROP CONSTRAINT telegram_messages_check,
    ADD CHECK (num_nonnulls(decision_id, publication_id, design_tie_id) = 1);
