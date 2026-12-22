"""Opt-in, local render checks. No job, model, provider, or fallback renderer."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from . import film_look, hyperframes, measured_diagram, remotion, schematic, spatial, web_scene


def check(folder):
    results = {}
    web = os.environ.get(hyperframes.ENV)
    react = os.environ.get(remotion.ENV)
    tools = [name for name in ("ffmpeg", "ffprobe") if not shutil.which(name)]
    browser = [name for name, found in (("Node.js", shutil.which("node")),
                                      ("Chrome / Edge", hyperframes.browser())) if not found]

    def test(name, draw, hint, *, needs_browser=True):
        missing = tools + (browser if needs_browser else [])
        if missing:
            results[name] = "Eksik araç • " + ", ".join(missing)
            return
        try:
            draw()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            results[name] = "Başarısız • " + hint
        else:
            results[name] = "Çekim doğrulandı"

    def diagram(renderer, root, filename):
        design = measured_diagram.design("comparison", [
            dict(value=10, label="10 mm", tag="A"), dict(value=25, label="25 mm", tag="B")], "tr", True)
        renderer.render(Path(root), design, schematic.PALETTE, folder / filename, 24)

    def program(kind, source):
        data = dict(kind=kind, source=source, colors=film_look.PALETTES["copper"], index=0, count=1)
        web_scene.capture(dict(program=data), folder / (kind + ".mp4"), 4)

    if not web:
        results.update(dict.fromkeys(("HyperFrames", "HTML", "WebGL 2", "Three.js"), "Kapalı"))
    else:
        test("HyperFrames", lambda: diagram(hyperframes, web, "hf.mp4"), "Grafik kurulumunu kontrol et.")
        html = dict(html='<div id="dot"></div>', css='#dot{width:160px;height:160px;background:#76e7d3}',
                    js="style('dot','transform','translate('+mix(100,450,t)+'px,450px)');")
        test("HTML", lambda: web_scene.render(html, folder / "html.mp4", 4), "Tarayıcıyı ve grafik paketini kontrol et.")
        test("WebGL 2", lambda: program("webgl", """vec3 paint(vec2 p, float t){
            return mix(ink,mint,1.0-smoothstep(.11,.12,length(p-vec2(t*.5-.25,0.0))));
        }"""), "Tarayıcının WebGL 2 desteğini kontrol et.")
        if not hyperframes.three_ready(Path(web)) or not web_scene.HOST.with_name("stage.js").is_file():
            results["Three.js"] = "Paket eksik veya doğrulanamadı."
        else:
            test("Three.js", lambda: program("three_code", """
                const block=new THREE.Mesh(new THREE.BoxGeometry(.6,1.4,.5),
                    new THREE.MeshStandardMaterial({color:palette.orange}));
                block.position.x=t*1.4-.7;
                scene.add(block);
                camera.position.set(0,1,5);
                camera.lookAt(0,0,0);
            """), "WebGL 2 ve Three.js kurulumunu kontrol et.")
    if react:
        test("Remotion", lambda: diagram(remotion, react, "react.mp4"), "Remotion projesini kontrol et.")
    else:
        results["Remotion"] = "Kapalı"
    if spatial.executable():
        test("Blender", lambda: spatial.render(folder, dict(action="pendulum", focus="assembly", side=1), frames=3),
             "Blender kurulumunu kontrol et.", needs_browser=False)
    else:
        results["Blender"] = "Bulunamadı"
    return results


if __name__ == "__main__":
    # The desktop owns the scratch directory so it can clean up even on cancellation.
    print(json.dumps(check(Path(sys.argv[1]))))
