from __future__ import annotations

import argparse
import os
import sys

from .server import make_server
from .store import Store


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pipeline-crm", description="Tiny self-hosted CRM.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="start the web UI and API")
    s.add_argument("--db", default="crm.db")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8787)
    s.add_argument("--token", default=os.environ.get("PIPELINE_CRM_TOKEN"), help="require this token for the API (or set PIPELINE_CRM_TOKEN)")

    i = sub.add_parser("import", help="import leads from a CSV file")
    i.add_argument("csv")
    i.add_argument("--db", default="crm.db")

    e = sub.add_parser("export", help="write all leads as CSV to stdout")
    e.add_argument("--db", default="crm.db")

    args = ap.parse_args(argv)
    store = Store(args.db)
    if args.cmd == "import":
        with open(args.csv, encoding="utf-8-sig", newline="") as f:
            created, errors = store.import_csv(f.read())
        print(f"Imported {created} lead(s).")
        for err in errors[:20]:
            print("skipped:", err, file=sys.stderr)
        return 1 if errors and not created else 0
    if args.cmd == "export":
        sys.stdout.write(store.export_csv())
        return 0
    try:
        srv = make_server(store, args.host, args.port, args.token)
    except ValueError as err:
        print(err, file=sys.stderr)
        return 2
    print(f"Pipeline CRM running at http://{args.host}:{args.port}  (database: {args.db})")
    if not args.token:
        print("No token set: only this computer can reach it.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
