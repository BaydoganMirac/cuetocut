"""Explicit one-project text planning, independent of the local media and QA providers."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import art_direction, reels, storytelling
from .duration import SHOT_COUNTS, spoken_budget


METHODS = ("footage", "diagram", "illustration", "layers", "video")
FIELDS = {"narration": 270, "opening": 400, "action": 400, "method": 20}
SKILL = Path("cuetocut/engine/assets/cuetocut-director/SKILL.md")
model_receipt = None
CODEX_MODELS = {
    "": "Codex varsayılanı",
    "gpt-6.3-astra": "GPT-6.3 Astra",
    "gpt-6.2-astra": "GPT-6.2 Astra",
    "gpt-6.2-sol": "GPT-6.2 Sol",
    "gpt-6.1-terra": "GPT-6.1 Terra",
    "gpt-6.1-sol": "GPT-6.1 Sol",
    "gpt-6-astra": "GPT-6 Astra",
    "gpt-6-sol": "GPT-6 Sol",
    "gpt-6-luna": "GPT-6 Luna",
    "gpt-5.6-luna": "GPT-5.6 Luna",
}


def codex_model(model=None):
    if model is None:
        model = os.environ.get("CUETOCUT_CODEX_MODEL", "")
    if not isinstance(model, str) or model not in CODEX_MODELS:
        raise ValueError("Üretim yönteminden geçerli bir Codex modeli seç.")
    return model


def technical_takes():
    from .piston import CAD_ACTIONS, STROKE_ACTIONS
    from .spatial import ACTIONS
    return {**CAD_ACTIONS, **STROKE_ACTIONS, **ACTIONS}


def schema(count, takes=(), *, story=False):
    props = {key: {"type": "string"} for key in FIELDS}
    if takes or story:
        props["alternate"] = {"type": "string"}
    if story:
        props["result"] = {"type": "string"}
    props["method"]["enum"] = [*METHODS, *takes]
    shot = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
    return {"type": "object", "additionalProperties": False, "required": ["shots"],
            "properties": {"shots": {"type": "array", "minItems": count, "maxItems": count, "items": shot}}}


def validate(plan, seconds):
    invalid = ValueError("Çekim planı doğrulanamadı. Yeniden dene veya yerel planlamayı kullan.")
    if not isinstance(plan, dict) or set(plan) != {"shots"} or not isinstance(plan["shots"], list):
        raise invalid
    if seconds not in SHOT_COUNTS or len(plan["shots"]) != (SHOT_COUNTS[seconds]):
        raise invalid
    for shot in plan["shots"]:
        if (not isinstance(shot, dict) or shot.keys() - {"alternate", "result"} != FIELDS.keys()
                or not isinstance(shot["method"], str)
                or shot["method"] not in METHODS and shot["method"] not in technical_takes()):
            raise invalid
        for key in shot:
            limit = 180 if key == "result" else FIELDS.get(key, FIELDS["narration"])
            text = shot[key]
            if (not isinstance(text, str) or not text.strip() or len(text) > limit
                    or any(ord(char) < 32 for char in text) or "://" in text or "<" in text or ">" in text):
                raise invalid
    return plan["shots"]


def plan(root, topic, seconds, genre, language, style, *, provider="codex", key=None, model=None):
    return _draft(root, topic, seconds, genre, language, style, provider=provider, key=key, model=model)["shots"]


def _draft(root, topic, seconds, genre, language, style, *, provider, key, model, correction="", preview=False):
    from .scene_route import mixed_3d, needs_blender
    custom = provider == "codex" and genre == "factual" and style in ("auto", "technical") and needs_blender(topic)
    mixed = custom and mixed_3d(topic)
    if custom and not mixed:
        style = "technical"
    language = reels.locale(language)
    if not topic.strip() or len(topic) > 2500 or seconds not in SHOT_COUNTS:
        raise ValueError("Konu, süre ve anlatım dilini kontrol et.")
    brief = dict(topic=topic, seconds=seconds, genre=genre, language=language, style=style)
    takes = technical_takes() if genre == "factual" and style == "technical" else {}
    if custom:
        takes = {}
    if takes:
        from . import spatial
        if not spatial.executable():
            takes = {k: v for k, v in takes.items() if k not in spatial.ACTIONS}
    prompt = (root / SKILL).read_text(encoding="utf-8") + storytelling.directions(language, root)
    prompt += storytelling.narrative_brief(seconds, genre, topic)
    if seconds > 30:
        prompt += (f"\nPlan {SHOT_COUNTS[seconds]} shots for {seconds} seconds, {spoken_budget(seconds)}. "
                   "Give the middle beats a second visible cause or consequence. Keep the opening short. "
                   "Do not pad the ending or repeat a previous point.")
    prompt += art_direction.GUIDANCE + art_direction.style_note(style)
    if mixed:
        prompt += ("\nDirect a mixed film. Mark custom 3D shots as diagram, other motion graphics as layers, "
                   "licensed sources as footage. Include both 3D and other shots. In the opening describe "
                   "the intended medium. Carry the subject, palette and visual outcome across cuts.")
    elif custom:
        from . import workshop
        if workshop.MECHANICAL.search(topic):
            prompt += "\n" + workshop.GUIDE + "\n"
        prompt += storytelling.guidance(["cuetocut-blocking"], root)
        prompt += ("\nDirect one short 3D film in a shared location. Use diagram for every method. "
                   "Use one shared time axis. Do not restart the action at a cut. Choose a consistent reference frame. "
                   "Each shot demonstrates a single visible physical change with the model and a fixed reference. "
                   "Keep the main example consistent. Connect detail shots to the larger event and its location. "
                   "Never invent safety guidance. For high-risk subjects keep narration "
                   "educational and qualified, no risky exercises, speed targets or stunts. "
                   "Use short natural spoken language, no technical drawing instructions in narration.")
    if genre == "factual" and style in art_direction.DIRECTED_STYLES and not custom:
        order = storytelling.list_order(topic, SHOT_COUNTS[seconds])
        prompt += storytelling.MEASUREMENTS + storytelling.list_guidance(order)
        prompt += ("\nChoose a medium for each beat according to its purpose. Use footage for evidence, "
                   "diagram for spatial relations and accurate measurements, layers for motion graphics. "
                   "The production planner chooses the actual renderer on this device. Describe one "
                   "consistent subject, physical state, screen direction and match across the cuts. "
                   "Write one conversational sentence per beat. Put each action in the same sentence "
                   "as its visible effect. Let the opening be shorter than later beats.")
    if genre == "fiction":
        prompt += ("\nKeep one continuous story. Each action starts from the preceding result. "
                   "Preserve the subject, setting and requested ending. Write one complete spoken "
                   "sentence per shot. In alternate give a shorter, standalone 4–5 word sentence "
                   "in the same language with the same action and outcome. End both with punctuation. "
                   "In result describe the visible end state of that action in one short English sentence. "
                   "In each opening describe the main subject's distinctive shape, construction, scale "
                   "and material so an illustrator can distinguish it from a full-size or lookalike object. "
                   "Keep the opening, movement and final position physically consistent across cuts.")
        if seconds == 15:
            prompt += (" For this short story prioritize 6–8 words per shot over the total word target. "
                       "Aim for 38–50 characters per line and 25–35 for the alternate.")
    if takes:
        prompt += ("\nFor a generic mechanism, prefer the exact matching library method ID when one "
                   "demonstrates the spoken claim. Use the normal methods otherwise. Never use a generic "
                   "take for an identifiable model. Cylinder sections show spark ignition only. "
                   "Keep one mechanism throughout and name its scope in the spoken explanation. "
                   "Open inside the process with a specific observation that needs explaining. "
                   "Let each visible change contribute to one unfolding answer. "
                   "In alternate give a simpler, shorter spoken version of that same step, in the "
                   "requested language. Retain any quantities and direction. Introduce no new claims. "
                   "Describe a part that is already in position as a state, never a new action. "
                   "Prefer precise verbs and avoid sensational claims. In opening, describe which "
                   "moving parts must remain in view. Vary between overall "
                   "mechanism, joint detail and travel as the explanation changes. Never request text "
                   "inside the drawing. These are available actions, not factual sources.\n" + json.dumps(takes))
    from . import channel_studio
    if channel_studio.playful():
        prompt += channel_studio.COMEDY
    if correction:
        brief["editor_feedback"] = correction

    def ask(instructions, output):
        if provider == "codex":
            return codex_json(instructions, output, model=model)
        from .remote import structured
        return structured(provider, instructions, output, key=key)

    spec = schema(SHOT_COUNTS[seconds], takes, story=genre == "fiction")
    pairs = None
    if reels.turkish(language):
        standard = storytelling.guidance(storytelling.TURKISH, root)
        order = storytelling.list_order(topic, SHOT_COUNTS[seconds])
        standard += storytelling.list_guidance(order)
        if genre == "factual" and not order:
            # The first two spoken lines are chosen verbatim from a separate call.
            standard += ("\nHer adayda önce sonucun hangi beklentiyi değiştireceğini düşün. "
                         "Bir hedefe, nesneye veya tahmine döneceksen onu ilk iki cümlede duyur. "
                         "En az bir adayda izleyicinin sınayabileceği somut bir beklentiyle başla. "
                         "İkinci söz beklenmedik değişimi duyursun. Çözümü hemen tüketme. "
                         "İstenen özel açılış ve anlatım biçimini koru.\n")
            prompt += ("\nAdayları dinlerken her biri için olası son anı düşün. Aynı derecede doğru ve "
                       "anlaşılır iki girişten, sonucun ilk iki sözdeki somut beklentiyi değiştirdiği "
                       "girişi seç. İlk kez ortada duyduğumuz bir ayrıntıyı hatırlamamızı bekleme.\n")
        pairs = reels.propose_pairs(ask, brief, standard)
        prompt += reels.pair_prompt(pairs)
    else:
        prompt += reels.CHOICES
        reels.extend(spec, language)
    if preview:
        prompt += storytelling.plan_arc(spec)
    prompt += "\n\n" + json.dumps(brief, ensure_ascii=False)
    if custom and not mixed:
        spec["properties"]["shots"]["items"]["properties"]["method"]["enum"] = ["diagram"]
    for attempt in range(2):
        answer = ask(prompt, spec)
        extra = {}
        if preview:
            answer = dict(answer)
            extra["arc"] = answer.pop("arc", None)
            storytelling.validate_arc(extra["arc"], spec["properties"]["arc"])
        try:
            hooks = reels.selected_pairs(pairs, answer) if pairs else reels.choices(answer, language)
        except ValueError:
            if attempt:
                raise
            prompt += ("\nİlk iki narration alanına tek bir adayın iki cümlesini harfi harfine kopyala."
                       if pairs else "\nRegenerate three distinct lines and angles. Include a concrete statement. "
                       "Copy hooks[0].line into shots[0].narration exactly.")
            continue
        shots = validate({"shots":answer["shots"]}, seconds)
        return dict(language=language, hooks=hooks, shots=shots, **extra)


def reel_script(root, topic, seconds, genre, language, *, model=None):
    """Text-only preview. No source lookup, media job, user files or voice selection."""
    from .quality import QualityFailure
    from .providers import IncompleteReply
    language = reels.locale(language)
    project = dict(brief=topic, language=language, genre=genre, direct_story=True)

    def judge(provider, prompt, spec, **kwargs):
        return codex_json(prompt, spec, model=model)

    correction = ""
    for attempt in range(2):
        draft = _draft(root, topic, seconds, genre, language, "auto", provider="codex", key=None,
                       model=model, correction=correction, preview=True)
        try:
            draft["narrative"] = {}
            storytelling.review("codex", project, draft["shots"], judge=judge, root=root,
                                narrative=draft["narrative"])
        except QualityFailure as error:
            correction = json.loads(str(error))[0]["detail"]
            if attempt:
                raise ValueError(correction) from error
        except IncompleteReply as error:
            raise ValueError("Senaryo kontrolü tamamlanamadı.") from error
        else:
            return draft


class DirectorTimeout(ValueError):
    pass


def codex_json(prompt, spec, images=(), *, timeout=None, drafting=False, model=None):
    """One isolated call. Only studio-selected frames are attached, never the workspace."""
    review_retry = (timeout is None and bool(images) and not drafting
                    and set(spec.get("properties", {})) not in ({"source"}, {"html", "css", "js"}))
    if timeout is None:
        # Authoring executable scenes is slower than reviewing text or a contact sheet.
        fields = set(spec.get("properties", {}))
        timeout = 300 if fields in ({"html", "css", "js"}, {"source"}) else 150
    model = codex_model(model)
    binary = shutil.which("codex.exe" if os.name == "nt" else "codex")
    if not binary:
        raise ValueError("Codex CLI bulunamadı. Windows’ta Codex’i kur ve oturum aç.")
    allowed = ("PATH", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "SYSTEMROOT", "COMSPEC",
               "WINDIR", "TEMP", "TMP", "PATHEXT", "PROGRAMFILES", "PROGRAMFILES(X86)", "SYSTEMDRIVE",
               "HOMEDRIVE", "HOMEPATH", "CODEX_HOME")
    env = {k:v for k,v in os.environ.items() if k.upper() in allowed}
    with tempfile.TemporaryDirectory(prefix="ctc-plan-") as temp:
        folder = Path(temp)
        attachments = []
        for i, image in enumerate(images):
            path = Path(image)
            if path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp") or path.stat().st_size > 20_000_000:
                raise ValueError("Codex için inceleme karesi desteklenmiyor.")
            target = folder / f"frame-{i}{path.suffix.lower()}"
            shutil.copyfile(path, target)
            attachments.append("--image=" + target.name)
        (folder / "schema.json").write_text(json.dumps(spec), encoding="utf-8")
        output = folder / "plan.json"
        from . import channel_studio
        effort = "high" if channel_studio.FULL_3D.get() else "low" if drafting else None
        if effort == "high":
            timeout = max(timeout, 240)
        command = [binary, "exec", "--sandbox", "read-only", "--ephemeral", "--ignore-user-config",
                   *(["--model", model] if model else []),
                   "--skip-git-repo-check", "-c", 'web_search="disabled"',
                   *(["-c", f'model_reasoning_effort="{effort}"'] if effort else []),
                   "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "apps",
                   "--disable", "hooks", "--disable", "plugins", "--disable", "multi_agent",
                   *attachments, "--output-schema", "schema.json", "--output-last-message", "plan.json", "-"]
        for attempt in range(2 if review_retry else 1):
            try:
                result = subprocess.run(command, cwd=folder, env=env, input=prompt.encode("utf-8"),
                                        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=timeout,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                break
            except subprocess.TimeoutExpired as error:
                if not review_retry or attempt:
                    raise DirectorTimeout("Codex zamanında yanıt vermedi. Taslağın korundu.") from error
                # Only replay read-only visual reviews. Never accept a partial response from the first CLI.
                output.unlink(missing_ok=True)
        # Only retain the CLI header. Its remaining diagnostics can include the entire brief.
        header = (getattr(result, "stderr", None) or b"")[:2048].decode("utf8", "replace")
        actual = re.search(r"(?m)^model: ([a-zA-Z0-9_.-]{1,64})\r?$", header)
        level = re.search(r"(?m)^reasoning effort: ([a-z]+)\r?$", header)
        if actual and model and actual[1] != model:
            raise ValueError("Codex farklı bir model bildirdi. Üretim yöntemindeki seçimi kontrol et.")
        if actual and model_receipt:
            with model_receipt.open("a", encoding="utf8") as stream:
                stream.write(json.dumps(dict(model=actual[1], effort=level[1] if level else None,
                                             design=drafting, images=len(images), ok=result.returncode == 0)) + "\n")
        if result.returncode or not output.is_file():
            if model:
                raise ValueError(f"{CODEX_MODELS[model]} yanıt vermedi. Codex oturumunu, model erişimini ve kullanım limitini kontrol et.")
            raise ValueError("Codex yanıt vermedi. CLI oturumunu, bağlantını ve kullanım limitini kontrol et.")
        if output.stat().st_size > 48_000:
            raise ValueError("Çekim planı çok uzun. Taslağın korundu.")
        try:
            answer = json.loads(output.read_text(encoding="utf-8"))
        except (UnicodeError, json.JSONDecodeError) as error:
            raise ValueError("Çekim planı okunamadı. Taslağın korundu.") from error
        return answer
