# Plain SQL with psycopg, and a pip-installed Postgres for tests

Pipeline state is stored through psycopg 3 with hand-written SQL and numbered SQL migration files, not through an ORM with Alembic. LangGraph's Postgres saver already needs psycopg 3, and seven tables do not justify a second model of them. The record types and repository interfaces hold no SQL, so callers do not depend on the choice.

Tests run against a real Postgres that `uv sync` installs from the `pixeltable-pgserver` package. The constraints, locking and time zone handling are what the tests are about, and `factory/checks.sh` needs no extra step for it.

## Considered Options

- **SQLAlchemy with Alembic**: rejected because of the size of what it adds for seven tables. There are no down migrations either way.
- **SQLite or in-memory repositories in tests**: rejected because they would not test the real constraints and locking.
- **The compose file's Postgres in tests**: rejected because tests would need Docker running and would share a server with real data.

## Consequences

The test server is Postgres 16 and `compose.yaml` runs 17, so the SQL uses only common features. A new column has to be added to both the migration and its record type.
