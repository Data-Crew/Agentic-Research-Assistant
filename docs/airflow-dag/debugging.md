# Airflow DAG Debugging & Operations Guide

Practical guide based on real experience operating the `arxiv_paper_ingestion` DAG.

For the two schedules and how to ingest one local file without waiting, see
[`README.md`](./README.md). For what each task does and how the pipeline feeds
OpenSearch / RAG, see [`concepts.md`](./concepts.md).

---

## Table of Contents

1. [Docker: essential commands](#1-docker-essential-commands)
2. [Viewing logs in real time](#2-viewing-logs-in-real-time)
3. [Monitoring a DAG run](#3-monitoring-a-dag-run)
4. [Clearing the job queue](#4-clearing-the-job-queue)
5. [Pausing and unpausing the DAG](#5-pausing-and-unpausing-the-dag)
6. [Triggering a manual run](#6-triggering-a-manual-run)
7. [Common troubleshooting](#7-common-troubleshooting)
8. [Reset Airflow UI password](#8-reset-airflow-ui-password)

---

## 1. Docker: essential commands

### Check the Airflow container is running
```bash
docker ps -f "name=airflow"
```

### Stream scheduler logs
```bash
docker logs -f $(docker ps -qf "name=airflow") 2>&1
```

### Filter logs by level or keyword
```bash
docker logs -f $(docker ps -qf "name=airflow") 2>&1 | grep -E "INFO|ERROR|WARNING"
docker logs -f $(docker ps -qf "name=airflow") 2>&1 | grep -E "arxiv_paper_ingestion|fetch_daily|DagRun"
```

### Rebuild the Airflow container (without stopping other services)
```bash
docker compose up --build -d airflow
```

> **Note:** If the source code is mounted as a volume (not copied in the Dockerfile), changes to `src/` take effect immediately without a rebuild. A rebuild is only needed when changing `requirements-airflow.txt`, `Dockerfile`, or `entrypoint.sh`.

### Run commands inside the container
```bash
docker exec $(docker ps -qf "name=airflow") airflow dags list 2>/dev/null
docker exec $(docker ps -qf "name=airflow") airflow version 2>/dev/null
```

---

## 2. Viewing logs in real time

### Method 1: tail the task log directly (most detailed)

First, list available runs ordered by date:
```bash
docker exec $(docker ps -qf "name=airflow") ls -t /opt/airflow/logs/dag_id=arxiv_paper_ingestion/
```

Then tail the log for the task you want:
```bash
docker exec $(docker ps -qf "name=airflow") tail -f \
  "/opt/airflow/logs/dag_id=arxiv_paper_ingestion/run_id=<RUN_ID>/task_id=fetch_daily_papers/attempt=1.log"
```

One-liner that automatically picks the most recent run:
```bash
RUN=$(docker exec $(docker ps -qf "name=airflow") ls -t /opt/airflow/logs/dag_id=arxiv_paper_ingestion/ | head -1) \
  && docker exec $(docker ps -qf "name=airflow") tail -f \
  "/opt/airflow/logs/dag_id=arxiv_paper_ingestion/$RUN/task_id=fetch_daily_papers/attempt=1.log"
```

> Exit with `Ctrl+C`.

### Method 2: scheduler logs (high-level view)

```bash
docker logs -f $(docker ps -qf "name=airflow") 2>&1 \
  | grep -E "fetch_daily|DagRun Finished|state=success|state=failed|arXiv"
```

### Method 3: Airflow UI

Go to [http://localhost:8080](http://localhost:8080) → DAG → click on the run → **Graph** tab → click on a task → **Logs** tab.

**Sign in:** username **`admin`**, password **`admin`** (set on first container init — see
[§ Reset Airflow UI password](#8-reset-airflow-ui-password) if login fails after a restart).

---

## 3. Monitoring a DAG run

### Check which runs are currently active
```bash
docker exec $(docker ps -qf "name=airflow") airflow dags list-runs \
  -d arxiv_paper_ingestion --state running 2>/dev/null \
  | grep -v "^dag_id\|^=\|Warning\|FutureWarning"
```

### List all runs (all states)
```bash
docker exec $(docker ps -qf "name=airflow") airflow dags list-runs \
  -d arxiv_paper_ingestion 2>/dev/null \
  | grep -v "Warning\|FutureWarning"
```

### Confirm a run completed successfully
```bash
docker logs $(docker ps -qf "name=airflow") 2>&1 \
  | grep "DagRun Finished\|state=success\|state=failed" | tail -10
```

### Key log messages and what they mean

| Log message | Meaning |
|-------------|---------|
| `Fetching 15 cs.AI papers from arXiv` | Calling the arXiv API |
| `Fetched 15 papers` | API responded successfully |
| `Starting async pipeline for 15 PDFs` | Download + parsing pipeline started |
| `Using cached PDF: xxx.pdf` | PDF already downloaded, using cache |
| `Finished converting document in Xs` | Docling parsed the PDF |
| `Pipeline completed in Xs: 15 papers` | All done ✅ |
| `arXiv API rate limited 429. Retrying in 60s` | Rate limited, retrying automatically |
| `arXiv API request timed out` | Timeout — check config |

---

## 4. Clearing the job queue

### The problem: queued runs blocking new runs

With `max_active_runs=1`, if any run is in `queued` or `running` state, new runs cannot start. This commonly happens after the DAG was paused or the container was down — Airflow accumulates a backlog of missed scheduled runs and tries to execute them one by one.

### Check how many runs are queued
```bash
docker exec $(docker ps -qf "name=airflow") airflow dags list-runs \
  -d arxiv_paper_ingestion --state queued 2>/dev/null \
  | grep -v "Warning\|FutureWarning"
```

### Clear ALL queued and running runs at once

**Step 1:** Pause the DAG so it stops enqueuing new runs:
```bash
docker exec $(docker ps -qf "name=airflow") airflow dags pause arxiv_paper_ingestion 2>/dev/null
```

**Step 2:** Mark all queued/running runs as failed:
```bash
docker exec $(docker ps -qf "name=airflow") python -c "
from airflow.models import DagRun
from airflow.utils.session import create_session
with create_session() as session:
    runs = session.query(DagRun).filter(
        DagRun.dag_id == 'arxiv_paper_ingestion',
        DagRun.state.in_(['queued', 'running'])
    ).all()
    for dr in runs:
        dr.set_state('failed')
        print(f'Cleared: {dr.run_id} ({dr.state})')
" 2>/dev/null
```

**Step 3:** Wait 2–3 minutes (to let external APIs like arXiv lift any rate limits).

**Step 4:** Unpause and trigger a clean run:
```bash
docker exec $(docker ps -qf "name=airflow") airflow dags unpause arxiv_paper_ingestion 2>/dev/null
```

### Kill a specific run

```bash
docker exec $(docker ps -qf "name=airflow") python -c "
from airflow.models import DagRun
from airflow.utils.session import create_session
with create_session() as session:
    dr = session.query(DagRun).filter(
        DagRun.run_id == 'scheduled__2026-06-01T06:00:00+00:00'
    ).first()
    if dr:
        dr.set_state('failed')
        print(f'Killed: {dr.run_id}')
" 2>/dev/null
```

> Replace the `run_id` with the one you want to kill.

### From the UI (alternative)

1. Click on the DAG → **DAG Runs** (list of runs)
2. Select the problematic run
3. Click **Mark state as... → Failed**

---

## 5. Pausing and unpausing the DAG

### Pause (stops new scheduled runs from being enqueued; does not interrupt the active run)
```bash
docker exec $(docker ps -qf "name=airflow") airflow dags pause arxiv_paper_ingestion 2>/dev/null
```

### Unpause
```bash
docker exec $(docker ps -qf "name=airflow") airflow dags unpause arxiv_paper_ingestion 2>/dev/null
```

### Check current state
```bash
docker exec $(docker ps -qf "name=airflow") airflow dags list 2>/dev/null | grep arxiv
```

> You can also use the toggle in the UI: **DAGs** → toggle to the left of the DAG name.

---

## 6. Triggering a manual run

### From the UI (recommended)
1. Go to **DAGs** → `arxiv_paper_ingestion`
2. Click the **▶** (play) button on the right
3. Click **Trigger DAG** in the popup (optional JSON conf — see
   [`concepts.md`](./concepts.md) for `domain_playbooks` / `target_date` /
   `search_query`)
4. The `run_id` of the new run appears in the confirmation banner — copy it to use in monitoring commands

### From the terminal
```bash
docker exec $(docker ps -qf "name=airflow") airflow dags trigger arxiv_paper_ingestion 2>/dev/null

# Example: cs-ai only for one run
docker exec $(docker ps -qf "name=airflow") airflow dags trigger arxiv_paper_ingestion \
  --conf '{"domain_playbooks": []}' 2>/dev/null
```

### Before triggering, verify no runs are active
```bash
docker exec $(docker ps -qf "name=airflow") airflow dags list-runs \
  -d arxiv_paper_ingestion --state running 2>/dev/null \
  | grep -v "Warning\|FutureWarning"
```

If something is already running, the new run will stay `queued` until it finishes.

---

## 7. Common troubleshooting

### Task fails with "object X can't be used in 'await' expression"

**Cause:** A synchronous function is being `await`-ed.  
**Fix:** Find where `await func()` is called and verify that `func` is defined as `async def`.

---

### arXiv API timeout

**Cause:** The arXiv API took longer than `timeout_seconds` to respond.

**Check the current config:**
```bash
grep "timeout_seconds" src/config.py
```

**Fix:** Increase the timeout in `src/config.py`:
```python
timeout_seconds: int = 60  # default was 30
```

> The code retries automatically: 3 attempts with 5s backoff between each.

---

### arXiv API returns 429 (Too Many Requests)

**Cause:** Too many requests in a short time. This happens when Airflow retries a task within seconds and arXiv rate-limits the IP.

**Symptoms in logs:**
```
ERROR - arXiv API HTTP error: Client error '429 Unknown Error'
```

**Fix:** The code retries automatically, waiting 60s before the first retry and 120s before the second. Just wait.

**If the rate limit persists:** Pause the DAG, wait 3–5 minutes, then trigger a fresh run.

---

### Backlog of scheduled runs blocking manual triggers

**Cause:** The DAG was paused or the container was down, and Airflow accumulated pending scheduled runs. With `max_active_runs=1`, they execute one at a time and block any manual run from starting.

**Symptoms in the UI:**
- `Total queued: N` with N > 1
- Manual run stuck in `queued` state with dependency reason "Dagrun Running"

**Fix:** See [Clearing the job queue](#4-clearing-the-job-queue).

---

### Task appears as "zombie" in scheduler logs

```
ERROR - Detected zombie job: {'Task Id': 'fetch_daily_papers', ...}
```

**Cause:** The task process died without notifying the scheduler (the scheduler lost the heartbeat for more than 5 minutes).

**What to do:** Airflow detects this automatically and marks the task as `failed`, then retries it. No manual action needed unless it keeps happening.

**If it happens repeatedly:** Check container resources (RAM, CPU) — Docling is CPU-intensive and can exhaust memory on large PDFs.

---

### DAG does not appear in the UI or shows "import error"

```bash
docker exec $(docker ps -qf "name=airflow") airflow dags list-import-errors 2>/dev/null
```

---

### Full system status snapshot

```bash
# All runs (active, queued, failed)
docker exec $(docker ps -qf "name=airflow") airflow dags list-runs \
  -d arxiv_paper_ingestion 2>/dev/null | grep -v "Warning\|FutureWarning"

# Last 50 lines of the scheduler
docker logs --tail=50 $(docker ps -qf "name=airflow") 2>&1 | grep -v "FutureWarning\|UserWarning"
```

---

## 8. Reset Airflow UI password

Airflow credentials are **not** in `.env`. On **first** container start,
`airflow/entrypoint.sh` creates:

| Field | Default |
|---|---|
| Username | `admin` |
| Password | `admin` |

If the user already exists in Postgres (`admin already exist in the db` in logs),
a restart **does not** reset the password. That often happens after
`docker compose up -d airflow` or when Airflow metadata was created earlier with
a different password.

### Symptoms

- UI at http://localhost:8080 shows **Sign In**
- **`admin` / `admin` does not work**
- Logs show `Creating admin user...` then `admin already exist in the db`

### Verify the user exists

```bash
docker compose exec airflow airflow users list
```

Expected row: `admin` with role `Admin`.

### Reset password to `admin`

```bash
docker compose up -d airflow

docker compose exec airflow airflow users reset-password \
  --username admin \
  --password admin
```

Expected (warnings about `FutureWarning` / `flask_limiter` are harmless):

```text
User "admin" password reset successfully
```

Then sign in at http://localhost:8080 with **`admin` / `admin`**.

### Alternative: delete user and restart

If reset fails, remove the user and let the entrypoint recreate it:

```bash
docker compose exec airflow airflow users delete admin
docker compose restart airflow
```

Wait ~1–2 minutes, then try **`admin` / `admin`** again.
