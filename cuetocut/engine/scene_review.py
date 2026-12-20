"""Small offline inspection page for locally authored animation. Never execute model code."""
import hashlib
import json

from .media import FPS, probe

LABELS = {"webgl":"WebGL · GLSL", "three_code":"Three.js", "three":"Three.js",
          "web":"HTML / CSS / JS", "blender":"Blender", "schematic":"Teknik çizim",
          "catalog":"Arşiv", "diagram":"Şema"}


def inspectable(source, scene):
    path = source["path"].with_suffix(".json")
    expected = scene.get("program_sha256")
    if not expected or not path.is_file() or path.stat().st_size > 100000:
        return ""
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        return ""
    program = json.loads(raw)
    if scene.get("program_kind") in ("webgl","three_code"):
        return program["source"]
    if scene.get("source_method") == "web":
        return json.dumps({k:program[k] for k in ("html","css","js")},ensure_ascii=False,indent=2)
    return ""


def write(folder, scenes, media, title):
    rows = []
    for scene, source in zip(scenes,media,strict=True):
        key = scene.get("program_kind") or scene.get("source_method")
        rows.append(dict(start=scene["start"], label=LABELS.get(key,"Görüntü"),
                         narration=scene["narration"], code=inspectable(source,scene)))
    if not any(row["code"] for row in rows):
        return
    # MP4 muxing can extend the first sample while accounting for audio encoder delay.
    streams = probe(folder/"video.mp4")["streams"]
    video = next(s for s in streams if s["codec_type"]=="video")
    delay = float(video["duration"]) - int(video["nb_frames"])/FPS
    if abs(delay) < 1/FPS:
        for row in rows[1:]:
            row["start"] += delay
    data = json.dumps(dict(title=title,shots=rows),ensure_ascii=False).replace("<",r"\u003c")
    (folder/"sahneler.html").write_text(PAGE.replace("%%DATA%%",data),encoding="utf8")


PAGE = r"""<!doctype html>
<html lang="tr"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; media-src 'self' file:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'">
<title>CueToCut · Çekimler</title>
<style>
*{box-sizing:border-box}body{background:#eef2f8;color:#18263d;font:16px/1.5 'Segoe UI',sans-serif;margin:0}
main{width:min(92%,1140px);margin:4vh auto}header,nav,.bar{display:flex;align-items:center;gap:16px;flex-wrap:wrap}
header{margin-bottom:3vh}strong{font-size:22px;margin-right:auto}a{color:#5145b9}section{display:grid;grid-template-columns:min(36%,39vh) minmax(0,1fr);gap:4vw}
video{width:100%;background:#101d32;aspect-ratio:9/16;border-radius:12px}
h1{font-size:clamp(24px,3vw,37px);line-height:1.16;margin:0 0 24px}nav{gap:6px}
button{border:0;background:transparent;border-top:5px solid #bac6da;color:#36435a;text-align:left;font:inherit;cursor:pointer;padding:8px 2px;flex:1}
button[aria-pressed=true]{color:#5145b9;border-color:currentColor;font-weight:700}
p{min-height:3em}.bar{justify-content:space-between;background:#203351;color:white;padding:12px 18px;border-radius:12px 12px 0 0}
.bar a{color:#91e6da}pre{background:#13223a;color:#e7eef9;padding:18px;margin:0 0 12px;border-radius:0 0 12px 12px;white-space:pre-wrap;overflow-wrap:anywhere;overflow:auto;font:14px/1.5 Consolas,monospace;height:clamp(190px,36vh,540px)}
small{color:#506078}@media(max-width:790px){section{display:flex;flex-direction:column}video{width:min(80%,34vh);margin:auto}nav{display:grid;grid-template-columns:repeat(3,1fr)}header{gap:10px;font-size:14px}}
</style>
<main><header><strong>CueToCut</strong><a href="video.mp4" download>Video</a><a href="captions.srt" download>Altyazı</a></header>
<section><video controls playsinline preload="metadata" src="video.mp4"></video>
<article><h1></h1><nav aria-label="Sahne başlangıçları" id="timeline"></nav><p></p>
<div class="bar"><span id="lang"></span><a id="save" download>Kodu indir</a></div>
<pre tabindex="0"></pre><small>Kodlar yalnızca metin olarak gösterilir. Çalıştırmak için CueToCut grafik ortamı gerekir.</small>
</article></section></main>
<script type="application/json" id="data">%%DATA%%</script>
<script>
'use strict';
const $=s=>document.querySelector(s),v=$('video'),data=JSON.parse($('#data').textContent);
$('h1').textContent=data.title;
let active=-1,url='';
const buttons=data.shots.map(s=>{
 const b=document.createElement('button');
 b.textContent=Math.floor(s.start/60)+':'+(s.start%60).toFixed(2).padStart(5,'0').replace('.',',');
 b.onclick=()=>{v.currentTime=s.start+.21;sync()};b.title=s.label;$('nav').append(b);return b;
});
function sync(){
 const i=Math.max(0,data.shots.findLastIndex(s=>v.currentTime>=s.start-.000001));
 if(active===i)return;
 active=i;buttons.forEach((b,k)=>b.setAttribute('aria-pressed',k===i?'true':'false'));
 const shot=data.shots[i],save=$('#save');
 $('p').textContent=shot.narration;$('#lang').textContent=(i+1)+' · '+shot.label;
 let text=shot.code;
 if(text&&shot.label==='HTML / CSS / JS'){
  const src=JSON.parse(text);
  text=['HTML',src.html.replace(/></g,'>\n<'),'','CSS',src.css.replace(/}\s*/g,'}\n'),'','JavaScript',src.js].join('\n');
 }
 $('pre').textContent=text||'Bu çekimde indirilebilir sahne kodu yok.';$('pre').scrollTop=0;
 if(url)URL.revokeObjectURL(url);
 save.hidden=!shot.code;
 if(shot.code){
  url=URL.createObjectURL(new Blob([shot.code],{type:'text/plain;charset=utf-8'}));
  save.href=url;save.download='sahne-'+(i+1)+'.txt';
 }
}
for(const name of ['timeupdate','seeked','loadedmetadata'])v.addEventListener(name,sync);
sync();
</script></html>"""
