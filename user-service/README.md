# User Service (Maha Al-Tuhfi)

Flask REST API for ShopLite users. It registers users, logs them in and returns a user's profile. The Order Service calls `GET /users/{id}` to check that a user exists before it saves an order. Runs on port 5001 with its own PostgreSQL database.

## Endpoints

| Method | Endpoint | Description | Responses |
|---|---|---|---|
| POST | /users | Register a user (`name`, `email`, `password`) | 201, 400 missing data, 409 email already used |
| POST | /login | Log in (`email`, `password`), returns a JWT valid for 2 hours | 200, 401 wrong email or password |
| GET | /users/{id} | Get a user's profile | 200, 404 not found |
| GET | /health | Health check, used by Docker and Kubernetes probes | 200 |
| GET | /metrics | Prometheus metrics | 200 |

Passwords are hashed with Werkzeug before they are stored, and the hash is never returned.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `sqlite:///users.db` | Database address. With PostgreSQL use `postgresql+psycopg2://user:password@host:5432/users` |
| `SECRET_KEY` | development value | Key used to sign login tokens. Always set it outside development |
| `PORT` | 5001 | Port when run with `python app.py` |
| `LOG_LEVEL` | INFO | Log level |

## Run the tests (no database needed)

```bash
pip install -r requirements-dev.txt
python -m pytest -v
```

The 8 tests use an in-memory SQLite database.

## Run locally

```bash
python app.py
```

Without `DATABASE_URL` the service uses a local SQLite file, which is enough for development.

## Run with Docker

```bash
docker build -t user-service:1.0 .
docker run -p 5001:5001 user-service:1.0
```

The image is a multi-stage build on `python:3.12-slim`, runs as a non-root user (`appuser`) and serves the app with Gunicorn. To run it with PostgreSQL, use `docker compose up --build` from the repository root.

## Kubernetes

`k8s/user-service.yaml` deploys the service (2 replicas, readiness and liveness probes on `/health`, NodePort 30001), its PostgreSQL database and a Secret.

```bash
kubectl apply -f