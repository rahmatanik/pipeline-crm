"""SQLite storage and validation for leads."""
from __future__ import annotations

import csv
import io
import re
import sqlite3
import threading
from datetime import date, datetime, timezone

STAGES = ["new", "contacted", "qualified", "proposal", "won", "lost"]
FIELDS = ["name", "email", "phone", "company", "source", "value", "stage", "notes", "next_follow_up"]
LIMITS = {"name": 200, "email": 200, "phone": 50, "company": 200, "source": 100, "notes": 5000}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ValidationError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean(data: dict, partial: bool = False) -> dict:
    """Validate and normalise user input. With partial=True only the keys present are checked."""
    if not isinstance(data, dict):
        raise ValidationError("Expected a JSON object")
    out: dict = {}
    for key in FIELDS:
        if key not in data:
            continue
        v = data[key]
        if key == "value":
            try:
                num = float(v) if v not in (None, "") else 0.0
            except (TypeError, ValueError):
                raise ValidationError("value must be a number") from None
            if num < 0 or num != num or num == float("inf"):
                raise ValidationError("value must be zero or more")
            out[key] = round(num, 2)
            continue
        v = "" if v is None else str(v).strip()
        if key in LIMITS and len(v) > LIMITS[key]:
            raise ValidationError(f"{key} must be {LIMITS[key]} characters or fewer")
        if key == "email" and v and not EMAIL_RE.match(v):
            raise ValidationError("email is not valid")
        if key == "stage" and v not in STAGES:
            raise ValidationError(f"stage must be one of: {', '.join(STAGES)}")
        if key == "next_follow_up" and v:
            try:
                date.fromisoformat(v)
            except ValueError:
                raise ValidationError("next_follow_up must be a date like 2027-01-31") from None
        out[key] = v
    if not partial:
        if not out.get("name"):
            raise ValidationError("name is required")
        out.setdefault("stage", "new")
        out.setdefault("value", 0.0)
        for key in FIELDS:
            out.setdefault(key, "")
    elif "name" in out and not out["name"]:
        raise ValidationError("name cannot be empty")
    return out


def _like(term: str) -> str:
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _safe_cell(v):
    """Neutralise spreadsheet formula injection in exported CSV."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


class Store:
    def __init__(self, path: str = ":memory:"):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS leads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL, email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
                    company TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '',
                    value REAL NOT NULL DEFAULT 0, stage TEXT NOT NULL DEFAULT 'new',
                    notes TEXT NOT NULL DEFAULT '', next_follow_up TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"""
            )
            self._db.commit()

    def close(self) -> None:
        self._db.close()

    @staticmethod
    def _row(r: sqlite3.Row | None) -> dict | None:
        return dict(r) if r else None

    def create(self, data: dict) -> dict:
        d = clean(data)
        now = _now()
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO leads (name,email,phone,company,source,value,stage,notes,next_follow_up,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                [d[k] for k in FIELDS] + [now, now],
            )
            self._db.commit()
            return self._row(self._db.execute("SELECT * FROM leads WHERE id=?", (cur.lastrowid,)).fetchone())

    def get(self, lead_id: int) -> dict | None:
        with self._lock:
            return self._row(self._db.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone())

    def list(self, stage: str | None = None, q: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM leads WHERE 1=1", []
        if stage:
            sql += " AND stage=?"
            args.append(stage)
        if q:
            sql += " AND (name LIKE ? ESCAPE '\\' OR email LIKE ? ESCAPE '\\' OR company LIKE ? ESCAPE '\\' OR notes LIKE ? ESCAPE '\\')"
            args += [_like(q)] * 4
        sql += " ORDER BY id DESC"
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    def update(self, lead_id: int, data: dict) -> dict | None:
        d = clean(data, partial=True)
        if not d:
            return self.get(lead_id)
        sets = ", ".join(f"{k}=?" for k in d) + ", updated_at=?"
        with self._lock:
            cur = self._db.execute(f"UPDATE leads SET {sets} WHERE id=?", [*d.values(), _now(), lead_id])
            self._db.commit()
            if cur.rowcount == 0:
                return None
            return self._row(self._db.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone())

    def delete(self, lead_id: int) -> bool:
        with self._lock:
            cur = self._db.execute("DELETE FROM leads WHERE id=?", (lead_id,))
            self._db.commit()
            return cur.rowcount > 0

    def due(self, today: str | None = None) -> list[dict]:
        """Open leads whose follow-up date is today or earlier, oldest first."""
        today = today or date.today().isoformat()
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM leads WHERE next_follow_up != '' AND next_follow_up <= ? AND stage NOT IN ('won','lost') ORDER BY next_follow_up, id",
                (today,),
            ).fetchall()
        return [dict(r) for r in rows]

    def stats(self, today: str | None = None) -> dict:
        with self._lock:
            rows = self._db.execute("SELECT stage, COUNT(*) c, COALESCE(SUM(value),0) v FROM leads GROUP BY stage").fetchall()
        by = {s: {"count": 0, "value": 0.0} for s in STAGES}
        for r in rows:
            by[r["stage"]] = {"count": r["c"], "value": round(r["v"], 2)}
        open_value = sum(by[s]["value"] for s in STAGES if s not in ("won", "lost"))
        return {"stages": by, "open_value": round(open_value, 2), "won_value": by["won"]["value"], "due": len(self.due(today))}

    def import_csv(self, text: str) -> tuple[int, list[str]]:
        """Import rows with a header. Unknown columns are ignored; bad rows are reported, not fatal."""
        reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
        created, errors = 0, []
        for i, row in enumerate(reader, start=2):
            rec = {(k or "").strip().lower().replace(" ", "_"): v for k, v in row.items() if k}
            rec = {k: v for k, v in rec.items() if k in FIELDS}
            if rec.get("stage") in ("", None):
                rec.pop("stage", None)
            if rec.get("value") in ("", None):
                rec.pop("value", None)
            try:
                self.create(rec)
                created += 1
            except ValidationError as e:
                errors.append(f"line {i}: {e}")
        return created, errors

    def export_csv(self) -> str:
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        cols = ["id"] + FIELDS + ["created_at", "updated_at"]
        w.writerow(cols)
        for r in reversed(self.list()):
            w.writerow([_safe_cell(r[c]) for c in cols])
        return buf.getvalue()
