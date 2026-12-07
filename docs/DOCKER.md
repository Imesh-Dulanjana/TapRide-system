# Running TapRide with Docker

`docker-compose.yml` starts two containers:

| Service | What it is | Port |
| --- | --- | --- |
| `db` | PostgreSQL 16 (user, password and database are all `tapride`) | 5432 |
| `api` | FastAPI backend built from `backend/Dockerfile` | 8000 |

The frontend is not containerised. Run it with `npm run dev` as described in the main README.

## 1. Prepare the backend settings

```bash
cp backend/.env.example backend/.env
```

Fill in `JWT_SECRET`, `QR_SECRET` and `PII_ENCRYPTION_KEY` as shown in `backend/.env.example`.
`DATABASE_URL` in `.env` is ignored here: docker-compose points the API at the `db` container.

## 2. Start

```bash
docker compose up --build
```

The API container runs `alembic upgrade head` before it starts, so the tables are created automatically.
Open <http://localhost:8000/health>. It should return `{"status": "healthy"}`. The API docs are at <http://localhost:8000/docs>.

## 3. Load the sample data (once, on an empty database)

```bash
docker compose exec api python manage.py seed
```

The command prints the password for every seeded account once. Write it down.
To create only an administrator instead:

```bash
docker compose exec api python manage.py create-admin --name "System Admin" --mobile 0771234567
```

## 4. Stop

```bash
docker compose down        # keeps the data
docker compose down -v     # also deletes the database volume
```
