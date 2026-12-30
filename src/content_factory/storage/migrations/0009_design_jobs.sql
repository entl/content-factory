-- The design jobs: one from a design brief to the owner's approval.

CREATE TABLE design_jobs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id text NOT NULL,
    idea_slug text NOT NULL,
    name text NOT NULL, -- of the design; its id once published
    brief jsonb NOT NULL, -- the job's own copy
    step text NOT NULL CHECK (
        step IN ('specification', 'review', 'kit', 'demo', 'comparison',
            'approval', 'publishing')
    ),
    status text NOT NULL CHECK (
        status IN ('ready', 'running', 'waiting', 'asking', 'approved', 'rejected')
    ),
    round integer NOT NULL CHECK (round > 0),
    set_round integer NOT NULL CHECK (set_round > 0),
    fix_rounds integer NOT NULL CHECK (fix_rounds >= 0),
    instructions text NOT NULL,
    feedback text NOT NULL, -- why the last kit was rejected
    specification text NOT NULL, -- DESIGN.md
    approved_specification text NOT NULL, -- the DESIGN.md the owner approved
    comparison text NOT NULL,
    question text CHECK (question IN ('approval', 'rounds', 'failure')),
    decision_id bigint UNIQUE, -- the open question
    requested_at timestamptz NOT NULL,
    waits_until timestamptz, -- when the last wait for the plan ends
    ended_at timestamptz,
    -- Nothing is built from a text the owner has not approved.
    CHECK (
        step IN ('specification', 'review')
        OR specification = approved_specification
    ),
    CHECK ((ended_at IS NOT NULL) = (status IN ('approved', 'rejected'))),
    CHECK ((decision_id IS NOT NULL) = (status = 'asking')),
    CHECK ((question IS NOT NULL) = (status = 'asking')),
    FOREIGN KEY (decision_id, channel_id) REFERENCES decisions (id, channel_id)
);

-- Two requests at once give one job; a rejected one may be started again.
CREATE UNIQUE INDEX design_jobs_one_per_idea
    ON design_jobs (channel_id, idea_slug) WHERE status <> 'rejected';
