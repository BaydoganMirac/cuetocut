"""Workspace library, immutable revisions and transaction-safe work submission."""

import hashlib
import json

from . import config, storage
from .db import database, dump, now, owns_attempt, project, rows, uid
from .preferences import decisions


def add_project(con, wid, body):
    profile = con.execute(
        "SELECT id FROM profiles WHERE id=%s AND workspace=%s", (body.profile_id, wid)
    ).fetchone()
    if not profile:
        raise KeyError("Kanal bulunamadı.")
    pid = uid()
    con.execute(
        """INSERT INTO projects(id,workspace,profile_id,title,brief,language,style,genre,motion,state,created,updated)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,'draft',%s,%s)""",
        (
            pid,
            wid,
            body.profile_id,
            body.title,
            body.brief,
            body.language,
            body.style,
            body.genre,
            body.motion,
            now(),
            now(),
        ),
    )
    return pid


def submit(con, wid, kind, provider, payload=None, pid=None):
    if provider == "codex" and not config.codex_allowed():
        raise ValueError("Bu kurulum yerel yazım modeliyle çalışır.")
    active = con.execute(
        "SELECT COUNT(*) FROM jobs WHERE workspace=%s AND state IN ('running','queued','waiting_provider')",
        (wid,),
    ).fetchone()["count"]
    if active >= config.MAX_ACTIVE:
        raise ValueError(
            "Çalışma alanının iş kuyruğu dolu. Etkin bir iş tamamlandığında yeniden deneyin."
        )
    if pid:
        p = project(con, wid, pid)
        if not p["local_present"] and kind != "restore":
            raise ValueError("Önce projeyi arşivden geri yükleyin.")
    jid = uid()
    inserted = con.execute(
        """INSERT INTO jobs(id,workspace,project_id,kind,provider,state,stage,payload,created)
        VALUES(%s,%s,%s,%s,%s,'queued','Sırada',%s,%s)
        ON CONFLICT (project_id) WHERE project_id IS NOT NULL AND state IN ('queued','running','waiting_provider')
        DO NOTHING RETURNING id""",
        (jid, wid, pid, kind, provider, dump(payload or {}), now()),
    ).fetchone()
    if not inserted:
        raise ValueError("Bu proje için etkin bir iş zaten var.")
    if pid and kind in {"produce", "revise"}:
        con.execute("UPDATE projects SET state='queued',updated=%s WHERE id=%s", (now(), pid))
    return jid


def event(jid, stage, progress):
    with database(True) as con:
        old = con.execute("SELECT state,stage,attempts,kind FROM jobs WHERE id=%s", (jid,)).fetchone()
        if not old or old["state"] != "running" or not owns_attempt(old):
            raise RuntimeError("Üretim durduruldu.")
        if old["kind"] in {"produce", "revise"}:
            storage.require_space()
        con.execute("UPDATE jobs SET stage=%s,progress=%s WHERE id=%s", (stage, progress, jid))
        if old["stage"] != stage:
            con.execute("INSERT INTO events(job_id,message,created) VALUES(%s,%s,%s)", (jid, stage, now()))


def publish_version(con, project_id, vid, title, duration, manifest, qa, jid=None):
    if jid:
        job = con.execute("SELECT state,attempts FROM jobs WHERE id=%s", (jid,)).fetchone()
        if not job or job["state"] != "running" or not owns_attempt(job):
            raise RuntimeError("Bu üretim denemesi sona erdi.")
    number = con.execute(
        "SELECT COALESCE(MAX(number),0)+1 AS next_number FROM versions WHERE project_id=%s", (project_id,)
    ).fetchone()["next_number"]
    con.execute(
        "INSERT INTO versions VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (vid, project_id, number, title, duration, dump(manifest), dump(qa), jid, now()),
    )
    con.execute(
        "UPDATE projects SET current_version=%s,title=%s,state='ready',archived=NULL,updated=%s WHERE id=%s",
        (vid, title, now(), project_id),
    )


def version_data(row):
    v = dict(row)
    manifest = json.loads(v.pop("manifest"))
    qa = json.loads(v.pop("qa"))
    link = f"/api/versions/{v['id']}/files/"
    for s, shot in zip(manifest["scenes"], manifest.get("story", {}).get("shots", [])):
        s["sound"] = shot.get("sound", "none")
        s["caption_size"] = shot.get("caption_size", 37)
        s["caption_position"] = shot.get("caption_position", "lower")
        s["pace"] = shot.get("pace", 1)
        s["framing"] = [
            shot.get("detail_crop", False),
            shot.get("detail_region") or [],
            shot.get("offset_x", 0),
            shot.get("offset_y", 0),
            shot.get("match_subject", False),
        ]
        s["transition"] = shot.get("transition", "cut")
        if s.get("layers") and shot.get("cutout"):
            s["trajectory"] = [
                shot["cutout"].get(key)
                for key in ("start_x", "start_y", "end_x", "end_y", "arc", "tilt", "width")
            ] + [shot["cutout"].get("rotation", "bank")]
            s["layer_rendering"] = shot["cutout"].get("render_as", "object")
        s["visual_plan"] = hashlib.sha256(
            dump([shot.get(k) for k in ("visual", "motion", "asset_number")]).encode()
        ).hexdigest()[:16]
    return {
        **v,
        "scenes": manifest["scenes"],
        "qa": qa,
        "origin": manifest.get("origin", ""),
        "review_notes": manifest.get("review_notes", []),
        "media": link + "video.mp4",
        "cover": link + "cover.jpg",
        "package": link + "publish.zip",
        "files": link,
        "credits": manifest.get("credits", []),
        "illustrative": manifest.get("imported", False),
    }


def project_data(con, wid, pid):
    p = project(con, wid, pid)
    p["versions"] = [
        version_data(v)
        for v in con.execute("SELECT * FROM versions WHERE project_id=%s ORDER BY number DESC", (pid,))
    ]
    p["assets"] = rows(
        con, "SELECT id,filename,kind FROM assets WHERE project_id=%s ORDER BY created", (pid,)
    )
    p["comments"] = rows(
        con,
        """SELECT c.* FROM comments c JOIN versions v ON c.version_id=v.id WHERE v.project_id=%s
                 ORDER BY c.created""",
        (pid,),
    )
    p["decisions"] = decisions(con, pid)
    return p


def list_jobs(con, wid):
    jobs = rows(
        con,
        """SELECT j.*,p.title FROM jobs j LEFT JOIN projects p ON p.id=j.project_id
                     WHERE j.workspace=%s ORDER BY j.created DESC LIMIT 100""",
        (wid,),
    )
    for j in jobs:
        j.pop("payload")
        j["result"] = json.loads(j["result"]) if j["result"] else None
    return jobs


def overview(con, wid):
    projects = rows(
        con,
        """SELECT p.*,pr.name AS profile_name,v.duration,v.number,
        EXISTS(SELECT 1 FROM sample_projects s WHERE s.project_id=p.id) AS sample FROM projects p
        LEFT JOIN versions v ON v.id=p.current_version LEFT JOIN profiles pr ON pr.id=p.profile_id
        WHERE p.workspace=%s ORDER BY p.updated DESC""",
        (wid,),
    )
    for p in projects:
        p["cover"] = (
            f"/api/versions/{p['current_version']}/files/cover.jpg"
            if p["current_version"] and p["local_present"]
            else None
        )
    last = sorted(
        (p for p in projects if p["current_version"] and not p["sample"]),
        key=lambda p: p["created"],
        reverse=True,
    )[:10]
    accepted = 0
    for p in last:
        record = con.execute(
            """SELECT 1 FROM decisions d JOIN versions v ON v.id=d.version_id
            WHERE d.project_id=%s AND d.kind='accept' AND v.number=1 AND NOT EXISTS (
                SELECT 1 FROM comments c WHERE c.version_id=v.id AND c.created<=d.created)
            AND NOT EXISTS (SELECT 1 FROM versions v2 WHERE v2.project_id=v.project_id AND v2.number>1 AND v2.created<=d.created)""",
            (p["id"],),
        ).fetchone()
        accepted += int(bool(record))
    recurrence = rows(
        con,
        """SELECT MIN(COALESCE(d.label,trim(c.text))) AS label, COUNT(DISTINCT v.project_id) AS projects,COUNT(*) AS count FROM comments c
            LEFT JOIN comment_defects d ON d.comment_id=c.id
            JOIN versions v ON v.id=c.version_id JOIN projects p ON p.id=v.project_id WHERE p.workspace=%s
            AND NOT EXISTS (SELECT 1 FROM sample_comments s WHERE s.comment_id=c.id)
            GROUP BY LOWER(COALESCE(d.label,trim(c.text))) HAVING COUNT(DISTINCT v.project_id)>1 ORDER BY projects DESC,count DESC LIMIT 12""",
        (wid,),
    )
    return {
        "brand": config.BRAND,
        "workspace": dict(con.execute("SELECT * FROM workspaces WHERE id=%s", (wid,)).fetchone()),
        "projects": projects,
        "jobs": list_jobs(con, wid),
        "profiles": rows(con, "SELECT * FROM profiles WHERE workspace=%s ORDER BY name", (wid,)),
        "styles": config.STYLES,
        "metrics": {"first_pass": accepted, "sample": len(last), "feedback": recurrence},
    }


def mark_applied(con, jid):
    data = con.execute("SELECT payload FROM jobs WHERE id=%s", (jid,)).fetchone()
    ids = json.loads(data["payload"]).get("comment_ids", [])
    for cid in ids:
        con.execute("UPDATE comments SET applied_job=%s WHERE id=%s", (jid, cid))
