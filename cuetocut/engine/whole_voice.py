"""One local performance per passage, partitioned only after speech verification."""
import difflib
import hashlib
import io
import json
import math
import os
import re
import subprocess
import tempfile
import threading
import wave
from contextlib import contextmanager, ExitStack
from pathlib import Path

from . import performance, preservation, voice_director, voxcpm, vox_assets
from .render import FPS
from .voice_match import SilentSpeech
from .vox_assets import FULL as SETTING, NARRATOR

VERSION = "full-3"
RATE = 48000
STEP = RATE // FPS
ERROR = "Yerel ses servisi açılamadı. Tam paket klasörünü, CUDA sürücüsünü ve boş belleği denetle."


@contextmanager
def service(root, sample):
    """Exchange bounded, synchronous messages with a private, offline sidecar."""
    root = Path(root)
    if not root.is_absolute() or not (root / "tmp").is_dir():
        raise ValueError(ERROR)
    shared = vox_assets.runtime(root)
    python = shared / ("env/Scripts/python.exe" if os.name == "nt" else "env/bin/python")
    extra = [str(root)] if vox_assets.is_chatterbox(root) else []
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PATH", "USERPROFILE", "APPDATA", "LOCALAPPDATA"}}
    env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
               HF_HOME=str(root / "hf"), TORCH_HOME=str(shared / "torch"), NUMBA_CACHE_DIR=str(shared / "numba"),
               TEMP=str(root / "tmp"), TMP=str(root / "tmp"), TMPDIR=str(root / "tmp"))
    with tempfile.TemporaryDirectory(dir=root / "tmp") as temp:
        work = Path(temp)
        (work / "speaker.wav").write_bytes(sample)
        path = work / "take.wav"
        try:
            proc = subprocess.Popen(
                [str(python), "-I", "-B", "-X", "utf8", "-u",
                 str(Path(__file__).with_name("vox_service.py").resolve()), temp, *extra],
                cwd=root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            raise ValueError(ERROR) from None

        def read(request):
            path.unlink(missing_ok=True)
            timer = threading.Timer(480, proc.kill)
            timer.start()
            try:
                proc.stdin.write(json.dumps(request).encode() + b"\n")
                proc.stdin.flush()
                result = json.loads(proc.stdout.readline(131072))
            except (OSError, ValueError):
                raise ValueError(ERROR) from None
            finally:
                timer.cancel()
                timer.join()
            if result.get("error") == "transcript":
                return None
            if result.get("error") == "memory":
                raise ValueError(f"{vox_assets.engine_name(root)} için ekran belleği yetersiz. Diğer GPU işlerini kapatıp yeniden dene.")
            if result.get("error") == "language":
                raise ValueError("Chatterbox V3 seçilen dili desteklemiyor. Ses motorunu veya dili değiştir.")
            if result.get("rate") != RATE or not path.is_file() or path.stat().st_size > RATE * 90:
                raise ValueError(ERROR)
            return path.read_bytes(), result["words"]

        with proc:
            try:
                yield read
            finally:
                try:
                    proc.stdin.close()
                    proc.wait(timeout=8)
                except (OSError, subprocess.TimeoutExpired):
                    proc.kill()


def token(word):
    word = word.lower().replace("ı", "i").replace("â", "a").replace("î", "i").replace("û", "u")
    return "".join(c for c in word if c.isalnum())


def terms(text):
    return [term for w in text.split() if (term := token(w))]


def spoken_integer(n):
    """Spelling used by the Turkish speaker for an unambiguous whole number."""
    units = ["", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]
    tens = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]
    k, rest = divmod(n, 1000)
    h, rest = divmod(rest, 100)
    t, u = divmod(rest, 10)
    words = [units[k] if k > 1 else "", "bin" if k else "", units[h] if h > 1 else "",
             "yüz" if h else "", tens[t], units[u]]
    return " ".join(filter(None, words)) or "sıfır"


def turkish_rows(heard):
    """Whisper can emit an apostrophe and case suffix as a separate timed word."""
    rows = []
    for raw, start, stop, confidence in heard:
        part = raw.strip()
        if (rows and part.startswith(("'", "’")) and re.fullmatch(r"0|[1-9][0-9]{0,3}", rows[-1][0])
                and rows[-1][1] <= start <= rows[-1][2]+.15 and start <= stop):
            number, begin, end, prob = rows[-1]
            rows[-1] = (number+part, begin, max(end, stop), prob)
        else:
            rows.append((part, start, stop, confidence))
    return rows


def align(script, heard, seconds, language=None):
    """Permit spelling and word-boundary variation, never interpolate an omitted word."""
    def spelling(raw):
        value = raw.strip().rstrip(".,!?…")
        if language == "tr":
            number = re.fullmatch(r"(0|[1-9][0-9]{0,3})(?:['’]?([^\W\d_]+))?", value)
            if number:
                stem = spoken_integer(int(number[1]))
                suffix = token(number[2] or "")
                if suffix.startswith(("a", "e", "i", "u", "ü")) and stem.endswith("dört"):
                    stem = stem[:-1]+"d"
                return stem+suffix
        return token(raw)
    if language == "tr":
        heard = turkish_rows(heard)
    rows = [(spelling(w), a, b) for w, a, b, _ in heard if token(w)]
    if (not rows or not script or not .35 <= seconds <= 30 or
            any(not 0 <= a <= b <= seconds + .25 for _, a, b in rows) or
            any(a[1] > b[1] for a, b in zip(rows, rows[1:]))):
        return None
    if language == "tr":
        def counts(words):
            return [part for w in words for part in terms(w) if part in COUNT_WORDS or part in CASED_COUNTS]
        expanded = [spelling(w) for w in script]
        if counts(expanded) != counts(w for w, _, _ in rows):
            return None
        script = [token(w) for w in expanded]
        rows = [(token(w), a, b) for w, a, b in rows]
    expected = "".join(script)
    actual = "".join(w for w, _, _ in rows)
    matcher = difflib.SequenceMatcher(None, expected, actual, autojunk=False)
    if matcher.ratio() < .95:
        return None
    match = {i+k: j+k for i, j, size in matcher.get_matching_blocks() for k in range(size)}
    positions = [(a + (b-a)*k/len(w), idx) for idx, (w, a, b) in enumerate(rows) for k in range(len(w))]
    covered = {positions[j][1] for j in match.values()}
    if len(covered) < len(rows):
        return None
    starts = []
    offset = 0
    for w in script:
        aligned = [match[i] for i in range(offset, offset+len(w)) if i in match]
        if len(aligned) < max(1, math.ceil(.6*len(w))):
            return None
        if language == "tr" and w in COUNT_WORDS and (len(aligned) != len(w)
                or aligned[-1] - aligned[0] + 1 != len(w)):
            return None
        start, _ = positions[aligned[0]]
        if starts and start <= starts[-1]:
            return None
        if start >= seconds:
            return None
        starts.append(start)
        offset += len(w)
    return starts, round(matcher.ratio(), 4)


def unpack(audio):
    import numpy as np
    with wave.open(io.BytesIO(audio)) as src:
        if src.getparams()[:3] != (1, 2, RATE):
            raise ValueError(ERROR)
        return np.frombuffer(src.readframes(src.getnframes()), dtype="<i2")


def boundary(samples, at):
    """Prefer a quiet frame close to the next word, never drop overlapping speech."""
    import numpy as np
    frame = round(at*FPS)
    choices = range(max(1, frame-5), min(len(samples)//STEP, frame+2))
    def cost(i):
        level = np.mean(samples[i*STEP-480:i*STEP+480].astype(float)**2)
        return math.log1p(level / 4000) + .23*abs(i-frame)
    return min(choices, key=cost, default=frame) * STEP


def slices(samples, lines, starts):
    cuts, offset = [0], 0
    for words in lines[:-1]:
        offset += len(words)
        cut = boundary(samples, starts[offset])
        if cut <= cuts[-1]+RATE*.35 or cut <= starts[offset-1]*RATE:
            return
        cuts.append(cut)
    cuts.append(len(samples))
    offset = 0
    for a, b, words in zip(cuts, cuts[1:], lines):
        marks = [[word, round(max(0., starts[offset+i]-a/RATE), 5)] for i, word in enumerate(words)]
        if marks[-1][1] >= (b-a)/RATE or b-a < RATE*.35:
            return
        offset += len(words)
        yield samples[a:b], marks


def pcm(samples, gain):
    import numpy as np
    data = np.clip(np.rint(samples.astype(float)*10**(gain/20)), -32768, 32767)
    result = io.BytesIO()
    with wave.open(result, "wb") as dest:
        dest.setparams((1, 2, RATE, 0, "NONE", ""))
        dest.writeframes(data.astype("<i2").tobytes())
    return result.getvalue()

TURKISH = {
    "neutral": "sakin ve anlaşılır", "curious": "hafif meraklı", "excited": "heyecanlı",
    "warm": "içten", "tense": "gergin", "serious": "ciddi", "sad": "hüzünlü",
    "joyful": "neşeli", "awed": "hayranlıkla",
}
COUNT_WORDS = {token(w) for w in ("sıfır bir iki üç dört beş altı yedi sekiz dokuz on yirmi "
                                 "otuz kırk elli altmış yetmiş seksen doksan yüz bin").split()}
CASED_COUNTS = {base+suffix for base in COUNT_WORDS | {"dörd"}
                for suffix in ("in", "un", "ün", "nin", "nun", "nün", "a", "e", "ya", "ye", "i", "u", "ü",
                               "yi", "yu", "yü", "de", "da", "te", "ta", "den", "dan", "ten", "tan")}


def delivery_cost(lines, takes, scores, language):
    """Soft preferences only. Preserve questions and intentional changes of register."""
    penalties = []
    for line, take, score in zip(lines, takes, scores, strict=True):
        cost = .02 * max(0, (score.get("boundary_st") or 0) - 5)
        cost += .015 * max(0, (score.get("level_step_db") or 0) - 4)
        cost += .03 * max(0, (score["reference_st"] or 0) - 2.5)
        if take.span_st is not None and take.seconds >= 1.2:
            low = 2.6 if line["tone"] in ("curious", "excited", "awed", "joyful") else 1.4
            cost += .055 * max(0, low - take.span_st) + .018 * max(0, take.span_st - 11)
        if language == "tr" and not any(c.isdigit() for c in line["text"]):
            vowels = re.findall("[aeıioöuüâîû]", line["text"], re.I)
            if len(vowels) >= 7:
                pace = len(vowels) / take.seconds
                cost += .05 * max(0, pace - 7.2, 3.1 - pace)
        penalties.append(cost)
    return round((max(penalties) + sum(penalties)/len(penalties)) / 2, 4)


def direction(lines, language):
    tones = []
    for line in lines:
        tone = line["tone"]
        voxcpm.direction(tone, line["end"])
        if not tones or tone != tones[-1]:
            tones.append(tone)
    if len(tones) > 3:
        tones = [tones[0], next((t for t in tones[1:-1] if t in
                  {"excited", "tense", "sad", "awed", "joyful"}), tones[1]), tones[-1]]
    if language == "tr":
        arc = ", sonra ".join(TURKISH[t] for t in tones)
        end = {"resolve": "Cevabı net söyle.", "impact": "Son sözcüğü vurgula.",
               "reflect": "Yumuşak bitir.", "loop": "Ritmi koru.", "open": "Merakı koru."}
        return f"Bir arkadaşına anlatır gibi, {arc}. Düşünce değişince kısaca dur. {end.get(lines[-1]['end'], '')}".strip()
    return ". Then ".join(voxcpm.TONES[t] for t in tones) + ". " + voxcpm.CADENCES.get(lines[-1]["end"], "")


class NoMatchingTake(ValueError):
    """A shorter reading can help with a missed word, but never a service error."""


def select(read, speaker, lines, language, previous):
    script = " ".join(x["text"] for x in lines)
    words = [terms(x["text"]) for x in lines]
    if not all(words):
        raise ValueError("Bütünsel anlatım için her sahnede okunacak sözcük gerekli.")
    expected = [w for row in words for w in row]
    prompt = direction(lines, language)
    # A continuation reads everything including parenthesised instructions aloud.
    # Keep the actor's directions exclusive to isolated-reference mode.
    alternate = prompt
    if language == "tr":
        alternate = "Yakın ve doğal bir sesle konuş. " + (
            "Soruyu hafif merakla sor. " if "?" in script else "") + "Önemli sözcüğü vurgula, sonunu aceleye getirme."
    directed = "edition" in lines[0]
    requests = voice_director.requests(lines, language) if directed else [
        dict(mode="reference", text=f"({prompt}){script}", language=language, seed=747),
        dict(mode="combined", text=script, language=language, seed=747),
        dict(mode="reference", text=f"({alternate}){script}", language=language, seed=1301),
    ]
    best = None
    for attempt, request in enumerate(requests, 1):
        result = read(request)
        if result is None:
            continue
        audio, transcript = result
        samples = unpack(audio)
        aligned = align(expected, transcript, len(samples)/RATE, language)
        if not aligned:
            continue
        stamps, agreement = aligned
        pieces = list(slices(samples, words, stamps))
        if len(pieces) != len(lines):
            continue
        try:
            take = speaker.inspect(audio)
            scored = performance.evaluate(take, speaker.reference, previous)
            if not scored:
                continue
            rank, retry = scored
            gain = round(performance.gain(take, previous), 2)
            clips = [(pcm(part, gain), marks) for part, marks in pieces]
            observed = [speaker.inspect(wav) for wav, _ in clips]
            scores = [performance.compare(t, speaker.reference, prior)
                      for t, prior in zip(observed, [previous, *observed[:-1]])]
            if any(s["similarity"] < (.32 if t.seconds < 1.6 else .45)
                   for s, t in zip(scores, observed)):
                continue
            if directed:
                continuity = voice_director.continuity(observed, speaker.reference, previous)
                if continuity is None:
                    continue
        except SilentSpeech:
            continue
        # Agreement and timbre are filters and ranking evidence, not a human MOS.
        pause = max((b[1]-a[2] for a,b in zip(transcript, transcript[1:])), default=0)
        cost = delivery_cost(lines, observed, scores, language)
        extra = {}
        if directed:
            pieces, notes, penalty = voice_director.review(lines, pieces, observed, RATE, STEP)
            clips = []
            prior = previous
            for (part, marks), measured, note in zip(pieces, observed, notes, strict=True):
                adjusted, eq = voice_director.match_colour(part, measured, speaker.reference, RATE)
                if eq:
                    # One gain per phrase. Preserve the internal attack, breath and release.
                    peak = max(1., float(abs(adjusted).max()))
                    trim = min(1.4, max(-1.4, -.5*(measured.level+23.5)))
                    applied = min(gain+trim, 20*math.log10(29200/peak))
                else:
                    applied = gain
                clip = pcm(adjusted, applied)
                final = speaker.inspect(clip)
                if voice_director.continuity([final], speaker.reference, prior) is None:
                    break
                note.update(eq_db=eq, gain_db=round(applied, 2),
                            colour_before_db=voice_director.distance(measured, speaker.reference),
                            colour_after_db=voice_director.distance(final, speaker.reference))
                clips.append((clip, marks))
                prior = final
            if len(clips) != len(lines):
                continue
            rank -= continuity
            extra = dict(direction=notes, settings={k: request[k] for k in
                         ("exaggeration", "temperature", "cfg_weight", "seed")})
            extra["continuity_penalty"] = continuity
            cost = round(cost+penalty, 4)
        rank += 3*agreement + .2*min(s["similarity"] for s in scores) - .55*max(0, pause-.60) - cost
        priority = (directed and agreement == 1., rank)
        if best is None or priority > best[0]:
            best = priority, clips, dict(engine=vox_assets.CHATTERBOX if directed else "voxcpm2-full",
                                    mode=request["mode"], agreement=agreement, reading=attempt, gain_db=gain,
                                    delivery_penalty=cost, pause_ms=round(pause*1000), **extra)
        if not directed and attempt >= 2 and not retry and agreement >= .99 and cost < .08 and pause <= .60:
            break
    if not best:
        name = "Chatterbox V3" if directed else "VoxCPM2"
        raise NoMatchingTake(f"{name} okumalarında metin veya anlatıcı doğrulanamadı. "
                         "Sözcükleri, telaffuzları ve ses örneğini kontrol et. Ses değiştirilmedi.")
    return best[1], dict(best[2], attempts=attempt)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verified(path, hashes):
    try:
        return all(hashes.get(p.name) == sha(p.read_bytes()) for p in (path, path.with_suffix(".words.json")))
    except OSError:
        return False


def passage(voice, lines, previous, read):
    """Remember a successful split so preview and export never retry a failed pair."""
    key = sha(json.dumps([VERSION, voice.language, voice.speaker.pin, lines,
                          sha(previous.read_bytes()) if previous else None], sort_keys=True).encode())
    index = voice.cache / f"full-{key}.json"
    paths = [voice.cache / f"full-{key}-{i}.wav" for i in range(len(lines))]
    can_split = len(lines) == 2 and "edition" in lines[0]
    def split():
        first = passage(voice, lines[:1], previous, read)
        return first + passage(voice, lines[1:], first[0][0], read)

    def selections(choice):
        return [(path, dict(choice, direction=choice["direction"][j]) if "direction" in choice else choice)
                for j, path in enumerate(paths)]

    try:
        meta = json.loads(index.read_bytes())
    except (OSError, ValueError):
        meta = {}
    if can_split and meta == {"split": True}:
        return split()
    try:
        if all(verified(p, meta["hashes"]) for p in paths):
            return selections(meta["choice"])
    except (KeyError, TypeError, AttributeError, IndexError):
        pass
    prior = voice.speaker.inspect(previous.read_bytes()) if previous else None
    try:
        clips, choice = select(read, voice.speaker, lines, voice.language, prior)
    except NoMatchingTake:
        if not can_split:
            raise
        result = split()
        with tempfile.TemporaryDirectory(dir=voice.cache) as temp:
            staging = Path(temp) / index.name
            staging.write_bytes(b'{"split":true}')
            staging.replace(index)
        return result
    hashes = {}
    with tempfile.TemporaryDirectory(dir=voice.cache) as temp:
        def write(target, data):
            staging = Path(temp) / target.name
            staging.write_bytes(data)
            staging.replace(target)
            hashes[target.name] = sha(data)
        for path, (audio, marks) in zip(paths, clips, strict=True):
            write(path, audio)
            write(path.with_suffix(".words.json"), json.dumps(marks).encode())
        write(index, json.dumps(dict(hashes=hashes, choice=choice)).encode())
    return selections(choice)


def groups(lines):
    """Keep adjacent shots together within a roughly twenty-second breath group."""
    block = []
    for i, line in enumerate(lines):
        if block and (line is None or sum(len(lines[j]["text"]) for j in block) + len(line["text"]) > 300
                      or sum(len(lines[j]["text"].split()) for j in block) + len(line["text"].split()) > 45):
            yield block
            block = []
        if line is not None:
            block.append(i)
    if block:
        yield block


def frames(path, final):
    with wave.open(str(path)) as w:
        return math.ceil(w.getnframes()/STEP) + (math.ceil(.18*FPS) if final else 0)


def prepare(voice, shots, locks=None, previous_scenes=(), *, turn=None):
    """Map each shot to an exact, frame-aligned slice. No generated voice becomes a reference."""
    root = os.environ.get(SETTING)
    if not root or getattr(voice, "narrator", None) != NARRATOR or not voice.speaker:
        return
    voice.passages = {}
    voice.last_scene = len(shots)
    directed = vox_assets.is_chatterbox(root)
    lines = []
    for i, shot in enumerate(shots):
        if preservation.includes(locks or {}, i+1, "sound"):
            old = previous_scenes[i]
            hashes = old.get("voice_files", {})
            name = next((n for n in hashes if re.fullmatch(r"full-[0-9a-f]{64}-[0-9]+\.wav", n)), None)
            if name:
                path = voice.cache / name
                if not verified(path, hashes):
                    raise RuntimeError(f"Sahne {i+1} için korunan ses dosyası bulunamadı veya değişmiş.")
                voice.passages[i+1] = path
                engine = next((t["engine"] for t in old.get("performance", []) if t.get("engine")), "voxcpm2-full")
                voice.speaker.selections[path.name] = {"engine": engine, "locked": True}
            lines.append(None)
        else:
            line = dict(text=voxcpm.clean_script(voice.pronunciations.reading(shot["narration"])),
                        tone=shot.get("delivery", "neutral"), end=shot.get("cadence"))
            if directed:
                cue = shot.get("accent") or shot.get("action_cue") or ""
                focus = terms(voice.pronunciations.reading(cue)) if isinstance(cue, str) else []
                line = voice_director.plan(line, focus, i+1, len(shots), turn)
            lines.append(line)
    with ExitStack() as stack:
        connection = None

        def read(req):
            nonlocal connection
            if connection is None:
                connection = stack.enter_context(service(root, voice.speaker.sample))
            return connection(req)

        group = voice_director.groups if directed else groups
        for block in group(lines):
            takes = passage(voice, [lines[i] for i in block], voice.passages.get(block[0]), read)
            for i, (path, choice) in zip(block, takes, strict=True):
                voice.passages[i+1] = path
                voice.speaker.selections[path.name] = choice
