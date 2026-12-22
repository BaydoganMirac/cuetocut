"""Optional renderer for validated, local technical drawings. Never accepts HTML from a plan."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

VERSION = "0.10.42"
ENTRY = Path("node_modules/hyperframes/bin/hyperframes.mjs")
GSAP = Path("node_modules/hyperframes/dist/vendor/npm/gsap@3.15.0/dist/gsap.min.js")
ENV = "CUETOCUT_HYPERFRAMES_ROOT"


def browser():
    for base, suffix in (("ProgramFiles", "Google/Chrome/Application/chrome.exe"),
                         ("ProgramFiles(x86)", "Microsoft/Edge/Application/msedge.exe"),
                         ("LocalAppData", "Google/Chrome/Application/chrome.exe")):
        if os.environ.get(base) and (path := Path(os.environ[base]) / suffix).is_file():
            return str(path)
    return shutil.which("chromium") or shutil.which("google-chrome")


def installed(root):
    try:
        return ((root / ENTRY).is_file() and (root / GSAP).is_file() and
                json.loads((root / "node_modules/hyperframes/package.json").read_text(encoding="utf-8"))["version"] == VERSION)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def compatible(root, bundled):
    """Check a user-selected installation, never run npm in a linked folder."""
    if not installed(root):
        return False
    try:
        for name in ("package.json", "package-lock.json"):
            if (root / name).read_bytes().replace(b"\r\n", b"\n") != (bundled / name).read_bytes().replace(b"\r\n", b"\n"):
                return False
        packages = json.loads((bundled / "package-lock.json").read_bytes())["packages"]
        for name in ("node_modules/acorn", "node_modules/puppeteer-core"):
            if json.loads((root / name / "package.json").read_bytes())["version"] != packages[name]["version"]:
                return False
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def environment():
    # Only pass runtime essentials. The device also carries API keys for the source catalogue.
    allowed = ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
               "TEMP", "TMP", "HOME", "PROGRAMFILES", "PROGRAMFILES(X86)", "PATHEXT", "SYSTEMDRIVE")
    return {**{k: v for k, v in os.environ.items() if k.upper() in allowed},
            "HYPERFRAMES_NO_UPDATE_CHECK": "1", "HYPERFRAMES_NO_TELEMETRY": "1",
            "HYPERFRAMES_CHROME_SANDBOX": "1"}


def install(root, bundled):
    node = shutil.which("node")
    if not node or not browser():
        raise ValueError("Önce Node.js 22.19 veya üstünü ve Chrome ya da Edge’i kur.")
    npm = Path(node).parent / "node_modules/npm/bin/npm-cli.js"
    if not npm.is_file():
        raise ValueError("Node.js ile birlikte npm kurulmalı.")
    if installed(root):
        return
    if root.exists():
        raise ValueError("Grafik aracı klasöründe başka dosyalar var. Dosyaların korundu.")
    root.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root.parent).free < 512 * 1024**2:
        raise ValueError("Hareketli grafikler için üretim diskinde en az 512 MiB boş alan gerekli.")
    with tempfile.TemporaryDirectory(dir=root.parent, prefix="ctc-hf-") as temp:
        folder = Path(temp) / "runtime"
        folder.mkdir()
        for name in ("package.json", "package-lock.json"):
            shutil.copyfile(bundled / name, folder / name)
        result = subprocess.run([node, str(npm), "ci", "--ignore-scripts", "--no-audit", "--no-fund",
                                 "--engine-strict", "--no-update-notifier"],
                                env=environment(), cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode or not installed(folder):
            raise ValueError("Grafik aracı kurulamadı. İnterneti, npm ve Node.js sürümünü kontrol et.")
        folder.rename(root)


THREE_DIR = "three-r180"
THREE_URL = "https://registry.npmjs.org/three/-/three-0.180.0.tgz"
THREE_ARCHIVE = ("a3eab2700319ae1f93b04d351aa594c5420a47500bd12f29abbcc3918390c3c1"
                 "aa7d7f1bf15a022985281db8625f98feee1afc5ecb870d553afa09102502a0f7")
THREE_HASH = "2980c5831824f46d79a39a93feb70dd851538ce5b5480a6463883b319022c51f"
THREE_FILES = {"build/three.cjs": THREE_HASH,
               "LICENSE": "bfe119ea4fd413f5f7ca3fcd63adb0c4a073ed39daa2fe7d3e6b769e21272601"}


def three_ready(root):
    import hashlib
    try:
        for name, digest in THREE_FILES.items():
            path = root / THREE_DIR / Path(name).name
            if path.stat().st_size > 2100000 or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                return False
        return True
    except OSError:
        return False


def install_three(root):
    """Optional sidecar for existing graphics installs. No npm scripts or runtime CDN."""
    import hashlib
    import io
    import tarfile
    from urllib.request import urlopen
    if three_ready(root):
        return
    target = root / THREE_DIR
    if not installed(root) or target.exists():
        raise ValueError("Three.js klasörünü ve Grafikler kurulumunu denetle. Mevcut dosyalar korundu.")
    if shutil.disk_usage(root).free < 16 * 1024**2:
        raise ValueError("Three.js için üretim diskinde 16 MiB boş alan gerekli.")
    try:
        with urlopen(THREE_URL, timeout=35) as response:
            data = response.read(10000000)
        if hashlib.sha512(data).hexdigest() != THREE_ARCHIVE:
            raise ValueError("Three.js arşivi doğrulanamadı.")
        with tempfile.TemporaryDirectory(dir=root, prefix="ctc-three-") as tmp:
            staged = Path(tmp) / THREE_DIR
            staged.mkdir()
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
                for name in THREE_FILES:
                    with archive.extractfile("package/" + name) as src:
                        (staged / Path(name).name).write_bytes(src.read(2100000))
            if not three_ready(Path(tmp)):
                raise ValueError("Three.js dosyaları doğrulanamadı.")
            staged.rename(target)
    except (OSError, tarfile.TarError, KeyError) as exc:
        raise ValueError("Three.js indirilemedi. Grafikler menüsünden tekrar deneyebilirsin.") from exc


def composition(design, palette):
    # Escaped JSON in an inert block. Labels are painted as text, never interpreted as markup.
    data = json.dumps([design, palette], allow_nan=False).replace("<", r"\u003c").replace(">", r"\u003e")
    return TEMPLATE.replace("__SCENE__", data)


def render(root, design, palette, target, fps):
    node, chrome = shutil.which("node"), browser()
    if not node or not chrome or not installed(root):
        raise ValueError("Hareketli grafik aracı hazır değil. Üretim hazırlığını denetle.")
    from .media import media_scratch
    with media_scratch(target.parent) as temp:
        work = Path(temp)
        project = work / "scene"
        project.mkdir()
        (project / "index.html").write_text(composition(design, palette), encoding="utf-8")
        shutil.copyfile(root / GSAP, project / "gsap.min.js")
        env = {**environment(), "HYPERFRAMES_BROWSER_PATH": chrome}
        output = work / "output.mp4"
        def run(command, timeout):
            result = subprocess.run(command, cwd=work, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                                    timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if result.returncode:
                raise RuntimeError("HyperFrames " + command[2] + " adımı başarısız.")
            return result.stdout
        cli = [node, str(root / ENTRY)]
        run([*cli, "lint", str(project)], 30)
        # Fast capture can freeze a canvas even when the timeline advances.
        run([*cli, "render", str(project), "--fps", str(fps), "--workers", "1", "--experimental-fast-capture=false",
             "--output", str(output)], 150)
        publish(output, target, fps, run)


def publish(output, target, fps, run):
    """Validate and atomically publish a four-second animated diagram from either renderer."""
    info = json.loads(run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                           "stream=width,height,nb_frames,duration", "-of", "json", str(output)], 10))
    stream = (info.get("streams") or [{}])[0]
    if (stream.get("width"), stream.get("height"), stream.get("nb_frames")) != (720, 1280, str(4*fps)) or (
            abs(float(stream.get("duration", 0))-4) > .01):
        raise ValueError("Hareketli grafik boyutu veya süresi doğrulanamadı.")
    frames = run(["ffmpeg", "-v", "error", "-i", str(output), "-vf", "fps=2,scale=180:320",
                  "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"], 15)
    size = 180*320
    if len(frames) != 8*size or not any(
            sum(abs(a-b)>20 for a,b in zip(frames[:size], frames[i:i+size])) > 15
            for i in range(size, len(frames), size)):
        raise ValueError("Hareketli çizimde değişim doğrulanamadı.")
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as staged:
        partial = Path(staged.name)
    try:
        shutil.copyfile(output, partial)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)


TEMPLATE = """<!doctype html>
<html><head><meta charset="utf-8"><style>
body{margin:0} #root{position:relative;width:720px;height:1280px;overflow:hidden}
canvas{display:block}
</style><script src="./gsap.min.js"></script></head>
<body><main id="root" data-composition-id="root" data-width="720" data-height="1280" data-duration="4" data-start="0">
<canvas id="art" width="720" height="1280"></canvas></main>
<script type="application/json" id="design">__SCENE__</script>
<script>
const [scene,colors]=JSON.parse(document.getElementById('design').textContent);
const ctx=document.getElementById('art').getContext('2d');
const play={get t(){return 0},set t(value){paint(value)}};
const authored=scene.layers.some(l=>l.phase);
const dark=scene.background==='ink';
const wash=ctx.createRadialGradient(330,510,230,360,565,790);
wash.addColorStop(0,'#00000000');
wash.addColorStop(1,dark?'#030917ba':'#33404715');
function paint(time){
  ctx.fillStyle='#'+colors[scene.background];ctx.fillRect(0,0,720,1280);
  if(authored){ctx.fillStyle=wash;ctx.fillRect(0,0,720,1280)}
  for(const l of scene.layers){
    const [start,end]=({follow:[.22,.86],effect:[.45,.9],linear:[0,1]})[l.phase]||[.12,.84];
    let t=Math.min(1,Math.max(0,(time/4-start)/(end-start)));
    if(scene.ending==='return_to_opening_pose')t=1-Math.abs(2*t-1);
    const p=l.phase==='linear'?t:l.phase==='accelerate'?t*t:l.phase==='brake'?1-(1-t)**2:(1-Math.cos(Math.PI*t))/2;
    const pts=l.points.map((a,i)=>{
      const b=l.end_points[i]||a;return [a.x+(b.x-a.x)*p,a.y+(b.y-a.y)*p]
    });
    const [[x,y],[u,v]=[x,y]]=pts;
    ctx.save();ctx.fillStyle=ctx.strokeStyle='#'+colors[l.color];ctx.lineWidth=4;
    if(authored){
      ctx.lineJoin='round';ctx.lineCap='round';
      if(l.shape==='ellipse' && l.color!==scene.background && Math.abs(u-x)>36){
        const light=ctx.createLinearGradient(x,y,u,v);
        const rgb=colors[l.color].match(/../g).map(n=>parseInt(n,16));
        const tint=(factor,fill)=>'rgb('+rgb.map(c=>Math.round(c*factor+fill)).join(',')+')';
        light.addColorStop(0,tint(.75,63));
        light.addColorStop(.45,'#'+colors[l.color]);
        light.addColorStop(1,tint(.72,0));
        ctx.fillStyle=light;
      }
    }
    const segment=(a,b,c,d)=>{ctx.beginPath();ctx.moveTo(a,b);ctx.lineTo(c,d);ctx.stroke()};
    if(l.shape==='label'){
      ctx.textAlign='center';ctx.textBaseline='middle';ctx.font='600 30px Segoe UI, sans-serif';
      if(authored){
        ctx.lineWidth=6;
        ctx.strokeStyle='#'+colors[scene.background];
        ctx.strokeText(l.text,x,y,Math.min(x-26,694-x)*2);
      }
      ctx.fillText(l.text,x,y,Math.min(x-26,694-x)*2);
    }else if(l.shape==='rectangle'){
      const bar=l.color!=='pale' && scene.layers.some(other=>other.shape==='rectangle' &&
                 other.color==='pale' && other.points[0].x===x && other.points[0].y===y);
      ctx.fillRect(x,y,(u-x)*(bar?p:1),v-y);
    }else if(l.shape==='ellipse'){
      ctx.beginPath();ctx.ellipse((x+u)/2,(y+v)/2,Math.abs(u-x)/2,Math.abs(v-y)/2,0,0,Math.PI*2);ctx.fill();
    }else if(l.shape==='polygon'){
      ctx.beginPath();ctx.moveTo(x,y);for(const pt of pts.slice(1))ctx.lineTo(...pt);ctx.closePath();ctx.fill();
    }else{
      if(l.shape==='dashed_line')ctx.setLineDash([10,8]);
      segment(x,y,u,v);
      const arrow=(a,b,c,d)=>{
        ctx.save();ctx.translate(c,d);ctx.rotate(Math.atan2(d-b,c-a));ctx.beginPath();
        ctx.moveTo(0,0);ctx.lineTo(-12,-7);ctx.lineTo(-12,7);ctx.closePath();ctx.fill();ctx.restore()
      };
      if(['arrow','dimension'].includes(l.shape))arrow(x,y,u,v);
      if(l.shape==='dimension')arrow(u,v,x,y);
    }
    ctx.restore();
  }
}
paint(0);
const tl=gsap.timeline({paused:true});
tl.to(play,{t:4,duration:4,ease:'none'},0);
window.__timelines=window.__timelines||{};window.__timelines["root"]=tl;
</script></body></html>"""
