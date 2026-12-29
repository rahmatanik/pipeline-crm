# pipeline-crm

[![CI](https://github.com/rahmatanik/pipeline-crm/actions/workflows/ci.yml/badge.svg)](https://github.com/rahmatanik/pipeline-crm/actions/workflows/ci.yml) ![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white) ![Stdlib only](https://img.shields.io/badge/dependencies-stdlib%20only-brightgreen) ![License](https://img.shields.io/badge/license-MIT-blue)

A CRM that fits in one `pip install`. Track leads on a kanban board, never miss a follow-up, and
capture new leads from your website forms, n8n, Make or Zapier through a simple JSON webhook.
Your data stays in a single SQLite file on your own machine.

```bash
pip install .
pipeline-crm serve --db crm.db        # http://127.0.0.1:8787
```

## Features

- **Kanban pipeline:** new, contacted, qualified, proposal, won, lost. Drag cards between columns
- **Follow-up reminders:** set a date; overdue leads are highlighted and counted at the top
- **Pipeline value:** open value and won value at a glance
- **Search** across name, email, company and notes
- **CSV import and export:** bring your leads from a spreadsheet; export is protected against spreadsheet formula injection
- **JSON API and webhook:** create leads from any form or automation tool
- **Zero dependencies:** Python 3.10+ standard library and SQLite

## Capture leads from your website or automations

```bash
curl -X POST http://127.0.0.1:8787/api/leads \
  -H "Authorization: Bearer $PIPELINE_CRM_TOKEN" -H "Content-Type: application/json" \
  -d '{"name": "Ana Rahman", "email": "ana@example.com", "source": "Contact form", "value": 800}'
```

| Method | Path | Purpose |
|---|---|---|
| `GET` / `POST` | `/api/leads` | list (`?stage=`, `?q=`) / create |
| `GET` / `PATCH` / `DELETE` | `/api/leads/<id>` | read / update / delete |
| `GET` | `/api/due` | follow-ups due today or earlier |
| `GET` | `/api/stats` | counts and values per stage |
| `GET` / `POST` | `/api/export.csv` / `/api/import` | CSV export / import |

CSV columns: `name` (required), `email`, `phone`, `company`, `source`, `value`, `stage`, `notes`, `next_follow_up`
(see [`examples/leads.csv`](examples/leads.csv)). Command line: `pipeline-crm import leads.csv`, `pipeline-crm export > backup.csv`.

## Security

- Listens on `127.0.0.1` by default and checks the `Host` header (protects against DNS-rebinding)
- To expose it on a network you must set a token (`--token` or `PIPELINE_CRM_TOKEN`); the server refuses to start on a public address without one. Put it behind HTTPS (for example a reverse proxy) when you do
- Strict Content-Security-Policy with no inline scripts; the UI renders data with `textContent`, never HTML
- All SQL is parameterised; request bodies are limited to 1 MB; input is validated on every write

Back up `crm.db` like any other file.

## Development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e .
python -m unittest discover -s tests -v
```

## License

MIT © Rahmat Ullah
