# Back up through `COPY` into a checked zip

The database is copied over the existing `psycopg` connection with `COPY`, in one
read-only `REPEATABLE READ` transaction, into the same zip file as the factory's
files. `pg_dump` is not used: the host has no Postgres client, the one bundled
with the test server is version 16 and cannot dump the real version 17 server,
and running it in the container would need Docker access. This way the tests copy
the database as the factory does.

The dump holds data only. A restore rebuilds the schema from the numbered
migrations of the backup and the saver's own setup, loads the rows and sequence
positions in one transaction, and applies newer migrations afterwards. So the
schema must come from migrations alone: a change made to a database by hand is
not restored.

A backup gets its name only after the zip has been read back against its
manifest of sizes and SHA-256 sums.
