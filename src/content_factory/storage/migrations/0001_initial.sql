-- Children reference their parent together with its channel_id, so a child
-- cannot be in another channel. No foreign key cascades.

CREATE TABLE serials (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id text NOT NULL,
    slug text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9][a-z0-9-]*$'),
    design_id text,
    status text NOT NULL
        CHECK (status IN ('vision', 'production', 'finished', 'dropped')),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    UNIQUE (id, channel_id)
);

CREATE TABLE episodes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id text NOT NULL,
    serial_id bigint NOT NULL,
    number integer NOT NULL CHECK (number >= 1),
    status text NOT NULL CHECK (status IN (
        'pending', 'production', 'approved', 'draft_sent', 'published', 'dropped'
    )),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    UNIQUE (serial_id, number),
    UNIQUE (id, channel_id),
    UNIQUE (id, serial_id, channel_id),
    FOREIGN KEY (serial_id, channel_id) REFERENCES serials (id, channel_id)
);

-- A foreign key with a null column is not checked, hence the CHECK that an
-- episode always comes with its serial.
CREATE TABLE step_runs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id text NOT NULL,
    serial_id bigint,
    episode_id bigint,
    step text NOT NULL CHECK (step IN (
        'idea', 'safety_check', 'vision', 'script', 'voice', 'sfx', 'animation',
        'post_production', 'final_review', 'publishing'
    )),
    round integer NOT NULL CHECK (round >= 1),
    status text NOT NULL
        CHECK (status IN ('running', 'waiting', 'succeeded', 'failed')),
    waiting_reason text,
    started_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    finished_at timestamptz,
    CHECK ((finished_at IS NULL) = (status IN ('running', 'waiting'))),
    CHECK (episode_id IS NULL OR serial_id IS NOT NULL),
    UNIQUE (id, channel_id),
    FOREIGN KEY (serial_id, channel_id) REFERENCES serials (id, channel_id),
    FOREIGN KEY (episode_id, serial_id, channel_id)
        REFERENCES episodes (id, serial_id, channel_id)
);

CREATE TABLE agent_runs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id text NOT NULL,
    step_run_id bigint,
    started_at timestamptz NOT NULL,
    role text NOT NULL,
    attempt integer NOT NULL CHECK (attempt >= 1),
    model text NOT NULL,
    duration_seconds double precision NOT NULL CHECK (duration_seconds >= 0),
    usage jsonb,
    model_usage jsonb,
    outcome text NOT NULL CHECK (outcome IN (
        'success', 'invalid_result', 'timeout', 'plan_limit', 'not_signed_in',
        'other_error'
    )),
    FOREIGN KEY (step_run_id, channel_id) REFERENCES step_runs (id, channel_id)
);

CREATE TABLE decisions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id text NOT NULL,
    serial_id bigint,
    episode_id bigint,
    kind text NOT NULL CHECK (kind IN ('approval', 'escalation')),
    subject text NOT NULL,
    reason text NOT NULL,
    material text,
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    answer text CHECK (answer IN ('approve', 'reject', 'request_changes')),
    instructions text,
    answered_via text CHECK (answered_via IN ('telegram', 'ui')),
    answered_at timestamptz,
    CHECK ((answer IS NULL) = (answered_via IS NULL)),
    CHECK ((answer IS NULL) = (answered_at IS NULL)),
    CHECK (instructions IS NULL OR answer IS NOT NULL),
    CHECK (episode_id IS NULL OR serial_id IS NOT NULL),
    FOREIGN KEY (serial_id, channel_id) REFERENCES serials (id, channel_id),
    FOREIGN KEY (episode_id, serial_id, channel_id)
        REFERENCES episodes (id, serial_id, channel_id)
);

CREATE TABLE usage (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id text NOT NULL,
    provider text NOT NULL,
    request_id text NOT NULL,
    requested_at timestamptz NOT NULL,
    key text NOT NULL,
    estimate bigint NOT NULL CHECK (estimate >= 0),
    outcome text
        CHECK (outcome IN ('bought', 'not sent', 'rejected', 'unknown')),
    credits bigint CHECK (credits >= 0),
    CHECK ((outcome IS NULL) = (credits IS NULL)),
    UNIQUE (provider, request_id)
);

CREATE TABLE publications (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id text NOT NULL,
    episode_id bigint NOT NULL,
    platform text NOT NULL,
    postiz_post_id text,
    draft_sent_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    published_at timestamptz,
    UNIQUE (episode_id, platform),
    FOREIGN KEY (episode_id, channel_id) REFERENCES episodes (id, channel_id)
);
