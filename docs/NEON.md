# Using Neon PostgreSQL

Neon is the temporary shared development database (D-059). The application treats it as
ordinary PostgreSQL: only the URLs in `backend/.env` change when you move to a self-hosted
server.

## 1. One-time setup in the Neon console

1. Create a project. Pick the region nearest your users (for Kenya, a European region usually
   has the lowest latency).
2. In the project's **SQL Editor** (or any `psql`), create the two databases:
   ```sql
   CREATE DATABASE sacco_recon;
   CREATE DATABASE sacco_recon_test;
   ```
   `sacco_recon_test` is wiped by every test run. Never use it for anything else.
3. Open **Connect**, choose database `sacco_recon` and copy two connection strings:
   - the **pooled** one (host contains `-pooler`): this goes into `DATABASE_URL`
   - the **direct** one (pooling switched off): this goes into `MIGRATION_DATABASE_URL`

   For `TEST_DATABASE_URL`, use the direct string with the database name changed to
   `sacco_recon_test`.

## 2. Configure the backend

Copy `backend/.env.example` to `backend/.env` and paste the strings in as shown. `backend/.env` is
ignored by Git.

What the application does with them:

| Concern | Handling |
|---|---|
| URL form | `postgresql://…` and `postgres://…` are accepted as copied; the psycopg driver is added automatically |
| Encryption | `sslmode=require` and `channel_binding=require` are passed to the driver unchanged |
| Pooled endpoint | psycopg's automatic prepared statements are switched off for `-pooler` hosts, as PgBouncer in transaction mode requires |
| Scale to zero | Connections are checked before use and recycled every 5 minutes. The connect timeout is 15 s, so a sleeping compute has time to wake |
| Migrations | Alembic uses `MIGRATION_DATABASE_URL` (direct) if set, otherwise `DATABASE_URL`. URL-encoded passwords (`%`) work |
| Tests | Refuse to run unless the test database name contains `test` and differs from `DATABASE_URL` |

Check the connection before anything else:
```bash
cd backend
python -m app.cli check-database
```
It prints the redacted URL, the connection time, the PostgreSQL version, whether SSL is on, and
the current migration. It never prints the password.

## 3. Running the tests against Neon

It works and it is safe, but it is slow. The full backend suite sends about **13,000 SQL
statements**, measured on 2026-12-07. Each one crosses the internet, so at 100–250 ms per
round trip a full run takes roughly **25–55 minutes**. Locally the same run takes under a minute.

Recommended:
- **Day to day:** run the tests for the part you changed against Neon, for example
  `pytest -q tests/test_reconciliation_api.py`.
- **Full suite:** let GitHub Actions run it (`.github/workflows/ci.yml`) on every push and pull
  request. It uses its own disposable PostgreSQL and needs no secrets.

## 4. Moving to self-hosted PostgreSQL later

1. Create the database on the new server.
2. Copy the data from a machine that can reach both databases:
   ```bash
   pg_dump --format=custom --no-owner "<direct Neon URL>" > sacco_recon.dump
   pg_restore --no-owner --dbname "<new server URL>" sacco_recon.dump
   ```
3. Change `DATABASE_URL` and `MIGRATION_DATABASE_URL`, then run `python -m app.cli check-database`.

No application code changes. Docker Compose deployments use their own PostgreSQL container
(`docker-compose.yml`) and ignore these URLs.

## 5. What has and has not been verified

These were tested against a local PostgreSQL 16 configured like Neon (SSL required, SCRAM
password authentication, channel binding), with a URL-encoded password containing `%`:
- the URL forms
- the `check-database` command
- `alembic upgrade head` from an empty database
- `seed-sample`
- the full test suite

The pooled (`-pooler`) behaviour is covered by unit tests of the connection settings only: no
PgBouncer was available to test against. **A live Neon connection had not been tested when this
was written.**
