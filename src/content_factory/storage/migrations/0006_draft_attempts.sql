-- Every try to send a draft, saved before the request goes out.
CREATE TABLE draft_attempts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id text NOT NULL,
    episode_id bigint NOT NULL,
    started_at timestamptz NOT NULL,
    state text NOT NULL CHECK (state IN ('started', 'refused', 'sent', 'unknown')),
    postiz_post_id text,
    FOREIGN KEY (episode_id, channel_id) REFERENCES episodes (id, channel_id)
);
