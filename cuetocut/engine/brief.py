"""Preserve explicit model and mixed-media requirements through an explanatory film."""

import re


def collect(text):
    """Keep literal identifiers. Do not infer a single target from a comparison or an exclusion."""
    rules = {}
    normalized = " ".join(text.split())
    models = {match.upper() for match in re.findall(r"\b(?:[A-Z]{1,5}|v)\d{1,4}[A-Z]?(?:[- ][A-Zs])?\b", normalized)}
    years = set(re.findall(r"\b(?:19|20)\d{2}\b", normalized))
    if len(models) == 1 and not re.search(r"\b(?:değil|yerine|hariç|except|instead|not)\b", normalized, re.I):
        rules["model"] = next(iter(models))
        preceding = normalized[:normalized.upper().index(rules["model"])].split()
        if preceding and re.fullmatch(r"[A-Z][a-zA-Z]{3,}", preceding[-1]) and preceding[-1] not in {
            "Model", "Yeni", "Gerçek", "Sadece", "Only", "Show", "Explain"
        }:
            rules["family"] = preceding[-1]
        if len(years) == 1:
            rules["year"] = next(iter(years))
    for clause in re.split(r"[,.;\n]", text):
        if re.search(r"\b(?:değil\w*|olmasın|istemiyorum|gerekmez|optional|not|avoid)\b", clause, re.I):
            continue
        if (re.search(r"\b(?:gerçek|orijinal|authentic|real|original)\b", clause, re.I)
                and re.search(r"\b(?:dış (?:görün\w*|çekim\w*|kasa\w*|gövde\w*)|exterior)\b", clause, re.I)):
            rules["exterior"] = "Dış görünüş gerçek görüntü olmalı"
        if (re.search(r"\b(?:sadece|yalnız(?:ca)?|only)\b", clause, re.I)
                and re.search(r"\b(?:çizim\w*|şema\w*|diagram\w*|drawing\w*)\b", clause, re.I)
                and re.search(r"\b(?:iç (?:mekanizma\w*|yapı\w*)|internal\w*|inside)\b", clause, re.I)):
            rules["internal_only"] = "Çizim yalnız iç mekanizmada kullanılabilir"
    return rules


def required_media(text):
    """A request for a video about a topic alone does not require documentary footage."""
    kinds = set()
    for clause in re.split(r"[,.;\n]", text):
        if re.search(r"\b(?:değil\w*|olmasın|istemiyorum|gerekmez|optional|not|avoid|veya|or)\b", clause, re.I):
            continue
        if re.search(r"\b(?:sürüş (?:çekim\w*|görüntü\w*|kayd\w*)|(?:gerçek|orijinal) hareketli (?:çekim\w*|görüntü\w*)|"
                     r"(?:gerçek|orijinal) (?:video (?:kayd\w*|görüntü\w*)|klip\w*)|"
                     r"(?:real|original|actual|driving|riding) footage|live[- ]action footage)\b", clause, re.I):
            kinds.add("video")
        if re.search(r"\b(?:(?:gerçek|orijinal|sadece|yalnızca) fotoğraf\w*|(?:real|original|only) photo(?:s|graphs)?)\b",
                     clause, re.I):
            kinds.add("photo")
    return next(iter(kinds)) if len(kinds) == 1 else None


def media_requests(text, notes):
    result = {}
    if kind := required_media(text):
        scopes = re.findall(r"\b([1-8])\.\s*sahne\w*|\bscene\s+([1-8])\b", text, re.I)
        if scopes:
            for first, second in scopes:
                result[first or second] = kind
        else:
            result["0"] = kind
    for note in notes:
        if note["channel"] in {"visual", "scene"} and (kind := required_media(note["text"])):
            for number in note["scenes"]:
                result[str(number)] = kind
    return result


def bind_media(story, project, previous, notes):
    """Carry explicit clip/photo requests into the selected scene, including comment-only revisions."""
    requests = media_requests(project["brief"], notes)
    exterior = "exterior" in project.get("brief_rules", {})
    for number, shot in enumerate(story["shots"], 1):
        kind = requests.get(str(number))
        if not kind and previous and number <= len(previous["shots"]):
            kind = previous["shots"][number-1].get("required_media")
        if not kind and (not exterior or shot.get("subject_view") == "exterior"):
            kind = requests.get("0")
        if kind:
            shot["required_media"] = kind
        else:
            shot.pop("required_media", None)


def describe(rules):
    return " · ".join(rules[key] for key in ("year", "family", "model", "exterior", "internal_only") if key in rules)


def matches(text, value):
    parts = re.split(r"[ -]+", value)
    pattern = r"[\s_-]*".join(map(re.escape, parts))
    return bool(re.search(r"(?<![^\W_])" + pattern + r"(?![^\W_])", text, re.I))


def fits_source(credit, rules):
    evidence = " ".join(credit.get(key) or "" for key in ("title", "description"))
    if rules.get("required_media") and credit.get("media_type") != rules["required_media"]:
        return False
    if rules.get("year"):
        years = set(re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", credit.get("title") or ""))
        if years and years != {rules["year"]}:
            return False
    return all(matches(evidence, rules[key]) for key in ("family", "model", "year") if key in rules)


def check(rules, story, scenes=None, credits=(), *, fixed_voice=False):
    """Fail before making media and verify again against the actual cut. Never patch the script here."""
    typed = []
    for number, shot in enumerate(story["shots"], 1):
        kind = shot.get("required_media")
        if not kind:
            continue
        name = "gerçek hareketli çekim" if kind == "video" else "gerçek fotoğraf"
        if shot.get("kind") != "documentary":
            raise ValueError(f"{number}. sahnede {name} gerekli.")
        if scenes is not None:
            scene = scenes[number-1]
            method = scene.get("source_method")
            if method not in {"catalog", "upload"} or scene.get("video", scene.get("animated")) is not (kind == "video"):
                raise ValueError(f"{number}. sahnenin kaynak türü yanlış. İstenen tür {name}.")
            if method == "catalog" and not any(
                c.get("scene") == number and c.get("role") not in ("narrator", "sound")
                and fits_source(c, {**rules, "required_media":kind}) for c in credits
            ):
                raise ValueError(f"{number}. sahnenin model, yıl veya dosya türü doğrulanamadı.")
        typed.append(number)
    if not rules:
        return typed
    lines = " ".join(shot.get("narration", "") for shot in story["shots"])
    # A supplied voice can spell out digits. Preserve it and check the exact identifier in the title.
    identity = story.get("title", "") if fixed_voice else lines
    for key in ("family", "model", "year"):
        if key in rules and not matches(identity, rules[key]):
            where = "başlıkta" if fixed_voice else "anlatımda"
            raise ValueError(f"İstenen {rules[key]} {where} doğrulanamadı. Modeli ve yılı aynen koru.")
    if not ("exterior" in rules or "internal_only" in rules):
        return typed
    originals = []
    for number, shot in enumerate(story["shots"], 1):
        view = shot.get("subject_view")
        if view not in {"exterior", "mechanism", "other"}:
            raise ValueError(f"{number}. sahnede dış görünüş ve mekanizma ayrımı belirtilmedi.")
        source = scenes[number - 1].get("source_method") if scenes is not None else None
        if view == "exterior" and "exterior" in rules:
            if shot.get("kind") != "documentary" or (scenes is not None and source not in {"catalog", "upload"}):
                raise ValueError(f"{number}. sahnede dış görünüş için gerçek görüntü gerekli.")
            if source == "catalog" and not any(
                c.get("scene") == number and c.get("role") not in ("narrator", "sound")
                and fits_source(c, rules) for c in credits
            ):
                raise ValueError(f"{number}. sahnede görselin model ve yıl kaydı eşleşmedi.")
            originals.append(number)
        if "internal_only" in rules and view != "mechanism":
            if shot.get("kind") != "documentary" or (scenes is not None and source not in {"catalog", "upload"}):
                raise ValueError(f"{number}. sahnede çizim kullanılamaz. Yalnız iç mekanizmada çizime izin verildi.")
    if "exterior" in rules and not originals:
        raise ValueError("Dış görünüş için en az bir gerçek çekim gerekli. Bu bölümü çizimle değiştirme.")
    return sorted(set(originals).union(typed))
