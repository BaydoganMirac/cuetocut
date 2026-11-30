import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from . import config


def uid() -> str:
    return uuid4().hex


def now() -> float:
    return time.time()


def owns_attempt(job):
    attempt = os.environ.get("STUDIO_JOB_ATTEMPT")
    return attempt is None or int(attempt) == job["attempts"]


def dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


@contextmanager
def database(write=False):
    url = os.environ.get("STUDIO_DATABASE_URL")
    if not url:
        raise RuntimeError("Sunucudaki PostgreSQL bağlantısını STUDIO_DATABASE_URL ile tanımlayın.")
    with psycopg.connect(url, connect_timeout=8, autocommit=not write, row_factory=dict_row) as con:
        if write:
            # Queue claims, version numbering and workspace quotas share one short write transaction.
            con.execute("SELECT pg_advisory_xact_lock(736015, current_schema()::regnamespace::oid::int)")
        yield con


def initialize_schema(con):
    con.execute("CREATE TABLE IF NOT EXISTS studio_schema (version INTEGER PRIMARY KEY)")
    saved = con.execute("SELECT version FROM studio_schema").fetchall()
    if saved and saved != [{"version": 1}]:
        raise RuntimeError("Veritabanı sürümü bu uygulamayla uyumlu değil.")
    if not saved:
        con.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        con.execute("INSERT INTO studio_schema VALUES (1)")


def initialize():
    config.DATA.mkdir(parents=True, exist_ok=True)
    with database(True) as con:
        initialize_schema(con)
        if (config.DATA / "studio.sqlite3").is_file() and not con.execute(
            "SELECT 1 FROM workspaces LIMIT 1"
        ).fetchone():
            raise RuntimeError("Önce eski veritabanını migrate-sqlite komutuyla aktarın.")
        if config.LOCAL:
            con.execute("""INSERT INTO workspaces(id,name) VALUES('local','Kişisel stüdyo')
                ON CONFLICT (id) DO NOTHING""")
            con.execute("""INSERT INTO profiles(id,workspace,name,concept,language)
                VALUES('default','local','Kişisel kanal','Özgün kısa öyküler ve görsel anlatılar','tr')
                ON CONFLICT (id) DO NOTHING""")


def rows(con, sql, args=()):
    return [dict(row) for row in con.execute(sql, args)]


def project(con, workspace, project_id):
    found = con.execute(
        "SELECT * FROM projects WHERE id=%s AND workspace=%s", (project_id, workspace)
    ).fetchone()
    if not found:
        raise KeyError("Proje bulunamadı.")
    return dict(found)


def version(con, workspace, vid):
    v = con.execute(
        """SELECT v.*,p.workspace,p.local_present FROM versions v JOIN projects p ON p.id=v.project_id
        WHERE p.workspace=%s AND v.id=%s""",
        (workspace, vid),
    ).fetchone()
    if not v:
        raise KeyError("Sürüm bulunamadı.")
    return dict(v)
