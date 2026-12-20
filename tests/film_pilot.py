"""Opt-in acceptance run. Uses your configured Codex account, real sources, audio and renderer."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import archives
from cuetocut_client import disk_key
from cuetocut.engine import scene_route, timeline


def run(topic, folder, model, *, seconds=15, style="technical"):
    def uid():
        return str(uuid.uuid4())

    scope = uid()
    job = dict(id=uid(), project=uid(), channel=uid(), kind="produce", topic=topic, title=topic[:160],
               language="tr", mode="hybrid", provider="codex", base=None, comments=[], preferences=[],
               channel_name="Pilot", concept="", options=dict(style=style, language="tr",
                                                            target_seconds=seconds, genre="factual"))
    workspace = folder/"workspaces"/disk_key(scope)
    state = workspace/"jobs"/disk_key(job["id"])
    state.mkdir(parents=True)
    data = state/"job.json"
    start = time.time()
    data.write_text(json.dumps(dict(job=job, scope=scope, started=start, sources_only=True,
                                    codex_model=model)), encoding="utf8")
    print(topic, data, flush=True)
    resume(data)


def resume(data):
    details = json.loads(data.read_text(encoding="utf8"))
    env = dict(os.environ, CUETOCUT_PRODUCTION_DATA=str(data.parents[4]), CUETOCUT_DEVICE_RUNTIME="1",
               CUETOCUT_EXTERNAL_EDITOR="codex", CUETOCUT_CODEX_MODEL=details["codex_model"], STUDIO_TR_VOICE="ema")
    for attempt in range(6):
        result = subprocess.run([sys.executable,"-B","-m","production_runner",str(data)], cwd=ROOT, env=env)
        if result.returncode != 75 or attempt == 5:
            result.check_returncode()
            break
        time.sleep(10)
    verify(data)


def verify(data):
    details = json.loads(data.read_text(encoding="utf8"))
    job,model = details["job"],details["codex_model"]
    topic,state,workspace = job["topic"],data.parent,data.parents[2]
    project = workspace/"projects"/disk_key(job["project"])
    version = project/"versions"/disk_key(job["id"])
    video = version/"video.mp4"
    receipt,_ = archives.read_production_receipt(version/"receipt.json")
    if not receipt:
        status = json.loads((state/"status.json").read_text(encoding="utf8"))
        raise RuntimeError(status.get("error") or status.get("stage") or "Üretim kaydı bulunamadı.")
    summary,digest,files = archives.production_integrity(receipt)
    assert receipt["checks"] and all(c["passed"] for c in receipt["checks"])
    manifest = receipt["manifest"]
    assert manifest["story"]["narrator"]=="ema"
    assert manifest["provider"]=="codex"
    assert len(manifest["scenes"])==len(manifest["story"]["shots"])
    assert digest and hashlib.sha256(video.read_bytes()).hexdigest()==digest
    assert files
    for name,(size,expected) in files.items():
        path = version/archives.VERSION_FILES[name]
        assert path.stat().st_size==size and hashlib.sha256(path.read_bytes()).hexdigest()==expected, name
    with zipfile.ZipFile(version/"publish.zip") as package:
        assert package.testzip() is None
        assert any(name.endswith(".srt") for name in package.namelist())
    subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-i",str(video),"-map","0:v:0",
                    "-map","0:a:0","-f","null","-"],check=True)
    calls = [json.loads(line) for line in (state/"codex-calls.jsonl").read_text().splitlines()]
    assert calls and all(c["model"]==model for c in calls)
    plan = json.loads((project/"work"/"direction.json").read_text(encoding="utf8"))
    assert len(plan["shots"])>=2 and all(s.get("frames") for s in plan["shots"])
    built = []
    if scene_route.wants_3d(topic):
        pairs = list(zip(plan["shots"], manifest["scenes"], strict=True))
        built = [scene for shot, scene in pairs if shot["route"] == "constructed"]
        if scene_route.mixed_3d(topic):
            assert 0 < sum(s["source_method"] == "blender" for s in manifest["scenes"]) < len(pairs)
            for shot, scene in pairs:
                if shot.get("spatial_view"):
                    assert scene["source_method"] == "blender"
            if scene_route.wants_web(topic):
                assert any(shot["route"] == scene["source_method"] == "web" for shot, scene in pairs)
        else:
            assert len(built) == len(pairs)
        for scene in built:
            assert scene["source_method"] == "blender"
            assert scene["camera"]["action"]=="constructed"
            source = version/scene["source_file"]
            assert hashlib.sha256(source.read_bytes()).hexdigest()==scene["source_sha256"]
    if built:
        proofs = {s["camera"]["scene_id"] for s in built}
        assert len(proofs)==1
        proof = project/"work"/("studio-"+proofs.pop()+".json")
        record = json.loads(proof.read_text(encoding="utf8"))
        assert record["approved"] and record["review"]["approved"]
        timeline.check_cuts(record["graph"])
    report = dict(topic=topic, video=str(video), sha256=digest, seconds=receipt["timing"]["elapsed_seconds"],
                  duration_ms=summary["duration_ms"],checks=len(receipt["checks"]),model=model,calls=len(calls),
                  shots=len(plan["shots"]), routes=[s["route"] for s in plan["shots"]])
    (state/"pilot.json").write_text(json.dumps(report,ensure_ascii=False),encoding="utf8")
    print(report,flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("topics",nargs="*")
    parser.add_argument("--verify",action="store_true",help="Check an existing pilot job.json without generating media.")
    parser.add_argument("--resume",action="store_true",help="Continue a trusted local pilot job.json after interruption.")
    parser.add_argument("--model",default="gpt-6.3-astra")
    parser.add_argument("--seconds",type=int,choices=[15,30],default=15)
    parser.add_argument("--style",choices=["auto","technical"],default="technical")
    args = parser.parse_args()
    if args.resume and not args.verify and not args.topics:
        resume(args.folder.resolve())
    elif args.verify and not args.topics:
        verify(args.folder.resolve())
    elif not args.verify and args.topics:
        for brief in args.topics:
            run(brief,args.folder.resolve(),args.model,seconds=args.seconds,style=args.style)
    else:
        parser.error("Supply a folder and topics, or --verify and a pilot job.json.")
