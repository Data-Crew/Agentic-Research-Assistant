# How ingestion runs

Short map of the two scheduled Airflow flows and the one-shot command for a
local file. Both flows write the same Postgres `papers` table and the same
OpenSearch index, `arxiv-papers-chunks`.

| Go deeper | |
|---|---|
| Task by task, sha256 rules, mounts | [`concepts.md`](./concepts.md) |
| Logs, a manual DAG trigger, UI password | [`debugging.md`](./debugging.md) |
| Directory layout, doc ids, every CLI flag | [`../ingestion/local-source.md`](../ingestion/local-source.md) |
| Which family a file belongs to | [`../ingestion/profiles.md`](../ingestion/profiles.md) |

UI: [http://localhost:8080](http://localhost:8080) · login `admin` / `admin`.

`hello_world_week1` also appears in that UI. It is an unscheduled connectivity
check and ingests nothing.

## `arxiv_paper_ingestion`

Weekdays at 06:00 UTC (`0 6 * * 1-5`). Fetches arXiv papers for that day —
always the `cs.AI` stream, tagged `cs-ai`, plus any niche playbook that is
turned on — parses the PDFs, stores the rows in Postgres, chunks, embeds with
Jina, and indexes `arxiv-papers-chunks`.

Nothing to drop on disk. The schedule is the path. Task graph and how to turn
a niche on or off: [`concepts.md`](./concepts.md) §§1–6.

## `family_directory_ingestion`

Monday and Thursday at 07:00 UTC (`0 7 * * 1,4`). Walks

```text
data/ingest_pdfs/<profile>/<domain>/<file>
```

`<profile>` is the family (`scientific` or `operational`). `<domain>` is the
niche tag, and it is the directory name (`synthetic-population`, `irs-2025`).
Accepted extensions: `.pdf`, `.md`, `.yaml`, `.yml`. A file sitting directly
under `data/ingest_pdfs/<profile>/` is not read.

The run compares each file's sha256 with `papers.content_hash` and parses plus
indexes only what is new or revised. Drop the file in the right folder and the
next Monday or Thursday run picks it up. Change-detection rules:
[`concepts.md`](./concepts.md) §7.

### Ingest one file now

`docker compose run --rm` builds a container from the `ingest` service, runs
the command, and deletes the container when the process exits. `make start`
does not leave this container up: the service sits behind the Compose profile
`ingest`. The container that `docker ps -a` may show as `ara-ingest` /
`Created` is not the one this command uses.

`--dry-run` parses and reports; it does not write to Postgres or OpenSearch.
Drop that flag to write. The script is `tools/ingest_local.py`, the same code
the DAG calls (`src/services/ingestion/local.py`). A successful ingest of a
file under `data/ingest_pdfs/` stores `content_hash` and `source_path`, so the
Monday/Thursday run does not embed it again.

```bash
docker compose run --rm \
  -v $(pwd)/data/ingest_pdfs/scientific/synthetic-population:/pdfs:ro \
  ingest \
  tools/ingest_local.py \
  --profile scientific \
  --pdf /pdfs/Methodology_to_match_distributions_of_both_househo.pdf \
  --domains synthetic-population \
  --doc-id ye-2009-ipu \
  --dry-run
```

The `-v` line mounts the host directory that holds the file at `/pdfs` inside
the container, read-only. Point it at the directory you are ingesting from and
change `--profile`, `--pdf`, `--domains`, and `--doc-id` to match.

The same command on the host, with `uv` and localhost ports, is Option 1 in
[`local-source.md`](../ingestion/local-source.md#option-1-uv-on-the-host-recommended-for-one-offs). More
Docker examples (operational, Pub 596, Schedule F) are Option 2 in that file.
