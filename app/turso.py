"""Kết nối Turso (libSQL) qua HTTP, giả lập phần giao diện sqlite3 mà app dùng.

Mỗi execute() là một request độc lập và tự commit. Cần nhiều câu lệnh "được cả hoặc không" thì dùng batch().
"""

import base64
import sqlite3

import httpx


class Row(dict):
    """Truy cập được theo tên cột (r["id"]) lẫn vị trí (r[0]) như sqlite3.Row."""

    def __getitem__(self, k):
        return list(self.values())[k] if isinstance(k, int) else super().__getitem__(k)


class Result:
    def __init__(self, r: dict | None):
        r = r or {}
        names = [c["name"] for c in r.get("cols", [])]
        self._rows = [Row(zip(names, map(_decode, row))) for row in r.get("rows", [])]
        self.rowcount = r.get("affected_row_count", 0)
        self.lastrowid = int(r["last_insert_rowid"]) if r.get("last_insert_rowid") else None

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows

    def __iter__(self):
        return iter(self._rows)


def _encode(v) -> dict:
    if v is None:
        return {"type": "null"}
    if isinstance(v, (bool, int)):
        return {"type": "integer", "value": str(int(v))}
    if isinstance(v, float):
        return {"type": "float", "value": v}
    if isinstance(v, bytes):
        return {"type": "blob", "base64": base64.b64encode(v).decode()}
    return {"type": "text", "value": str(v)}


def _decode(v: dict):
    t = v["type"]
    if t == "null":
        return None
    if t == "integer":
        return int(v["value"])
    if t == "blob":
        return base64.b64decode(v["base64"] + "=" * (-len(v["base64"]) % 4))
    return v["value"]


def _raise(err: dict):
    msg = err.get("message", "lỗi không rõ")
    cls = sqlite3.IntegrityError if "constraint" in f"{err.get('code')} {msg}".lower() else sqlite3.OperationalError
    raise cls(msg)


class TursoConnection:
    def __init__(self, url: str, token: str):
        base = url.replace("libsql://", "https://", 1).rstrip("/")
        self._http = httpx.Client(base_url=base, timeout=30, transport=httpx.HTTPTransport(retries=2),
                                  headers={"Authorization": f"Bearer {token}"} if token else {})

    def _request(self, req: dict) -> dict:
        r = self._http.post("/v2/pipeline", json={"requests": [req, {"type": "close"}]})
        if r.status_code in (401, 403):
            raise sqlite3.OperationalError("Turso từ chối truy cập: kiểm tra TURSO_AUTH_TOKEN")
        if r.status_code >= 400:
            raise sqlite3.OperationalError(f"Lỗi Turso HTTP {r.status_code}: {r.text[:300]}")
        res = r.json()["results"][0]
        if res["type"] == "error":
            _raise(res["error"])
        return res["response"]["result"]

    def execute(self, sql: str, params=()) -> Result:
        return Result(self._request({"type": "execute", "stmt": {"sql": sql, "args": [_encode(p) for p in params]}}))

    def batch(self, stmts) -> list[Result]:
        """Chạy các (sql, params) trong một giao dịch, một lượt mạng."""
        steps = [{"stmt": {"sql": "BEGIN IMMEDIATE"}}]
        for sql, params in stmts:
            steps.append({"condition": {"type": "ok", "step": len(steps) - 1},
                          "stmt": {"sql": sql, "args": [_encode(p) for p in params]}})
        commit = len(steps)
        steps.append({"condition": {"type": "ok", "step": commit - 1}, "stmt": {"sql": "COMMIT"}})
        steps.append({"condition": {"type": "not", "cond": {"type": "ok", "step": commit}}, "stmt": {"sql": "ROLLBACK"}})
        out = self._request({"type": "batch", "batch": {"steps": steps}})
        for err in out["step_errors"][:commit + 1]:
            if err:
                _raise(err)
        return [Result(r) for r in out["step_results"][1:commit]]

    def commit(self) -> None:
        pass  # execute() tự commit
