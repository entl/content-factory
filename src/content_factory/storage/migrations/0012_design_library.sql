-- The design library: what is stored about a design and its pictures. Whether a
-- design is ready follows from its folder in DATA_DIR/designs.

CREATE TABLE design_entries (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id text NOT NULL,
    design_id text NOT NULL CHECK (design_id ~ '^[A-Za-z0-9][A-Za-z0-9_-]*$'),
    name text CHECK (name <> ''), -- for display; NULL: the design id
    description text,
    status text NOT NULL
        CHECK (status IN ('proposed', 'being_made', 'ready', 'archived')),
    brief jsonb,
    origin text CHECK (origin IN ('researcher', 'owner')),
    CHECK (status <> 'proposed' OR brief IS NOT NULL),
    UNIQUE (channel_id, design_id),
    UNIQUE (id, channel_id)
);

CREATE TABLE design_pictures (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_id text NOT NULL,
    entry_id bigint NOT NULL,
    kind text NOT NULL CHECK (kind IN ('still', 'reference')),
    file_name text NOT NULL,
    position integer NOT NULL CHECK (position >= 1), -- within its kind
    source text, -- the address a reference comes from
    CHECK ((source IS NOT NULL) = (kind = 'reference')),
    UNIQUE (entry_id, kind, file_name),
    FOREIGN KEY (entry_id, channel_id)
        REFERENCES design_entries (id, channel_id)
);
