"""Language-neutral Reels writing and evidence checks. No media or model dependencies."""
import re
import unicodedata


ANGLES = ("puzzle", "consequence", "contrast", "problem", "demonstration", "story", "useful_result")
VERDICTS = ("weak_hook", "broken_promise", "wrong_locale")


def locale(tag):
    """Accept common language, script, region and variant subtags without a language allowlist."""
    if not isinstance(tag, str) or not re.fullmatch(
        r"[A-Za-z]{2,8}(?:-[A-Za-z]{4})?(?:-(?:[A-Za-z]{2}|[0-9]{3}))?"
        r"(?:-(?:[A-Za-z0-9]{5,8}|[0-9][A-Za-z0-9]{3}))*", tag
    ) or len(tag) > 63:
        raise ValueError("Dil kodu gerekli. Örneğin tr, es-MX veya zh-Hant-TW.")
    parts = tag.lower().split("-")
    for i in range(1, len(parts)):
        if len(parts[i]) == 4 and parts[i].isalpha():
            parts[i] = parts[i].title()
        elif len(parts[i]) == 2:
            parts[i] = parts[i].upper()
    return "-".join(parts)


def writing(language):
    return f"""
Reels opening. Compose directly for {locale(language)} in its natural spoken register and script,
even if the brief uses another language. Use region-specific idiom only when it fits the audience.
Avoid translated catchphrases and stereotypes. Pace by speaking time. For scripts without word
spaces, ignore space-based word counts. Keep names, numbers and qualifications accurate.
Work backwards from a concrete answer, demonstration or consequence that you can deliver.
Consider three distinct openings. Select the one most specific to this audience and the evidence.
When a topic is a broad question, go one level deeper. Turn it into a small, surprising visible
detail, a consequence or a contrast that the viewer did not already get from the title. Never
settle for a translation or paraphrase of the topic alone. Prefer a short, vivid statement when
it works better than a question. Respect a requested opening verbatim.
Start on a recognizable situation, object or change in the FIRST frame. In the first breath give
a specific reason to stay. Front-load the meaningful detail so the first caption works on mute.
Align image, opening line and first caption. No greetings, topic announcements, generic teasers,
fabricated mistakes, guarantees, fear, borrowed statistics or requests to wait until the end.
Give a useful clue in the next beat. Build on that very example and deliver the promised answer
or show its consequence before closing. If the result leads, explain HOW it happened. Don't force
a question or a CTA. Keep requested lists, explicit openings and creator constraints intact.
"""


CHOICES = """
Return exactly three hooks in the narration language, each a different angle and a complete
possible first spoken line for this SAME film. Include at least one statement showing a tangible
action or result. Do not write three questions. Put the strongest concrete image first, even if
it is a statement. Eliminate broad topic restatements in every language. Copy the winner verbatim
as the complete narration of shot 1 and stage its concrete subject there. Only the winner is
spoken. Write the rest for that choice. Never put the alternatives in the film.
"""


def extend(spec):
    """Only the planning response contains alternatives. Saved guides keep their original format."""
    fields = dict(angle=dict(type="string", enum=list(ANGLES)), line=dict(type="string"))
    hooks = dict(type="array", minItems=3, maxItems=3,
                 items=dict(type="object", properties=fields, required=list(fields), additionalProperties=False))
    spec["properties"] = {"hooks": hooks, **spec["properties"]}
    spec["required"] = ["hooks", *spec["required"]]


def _key(line):
    # Ignore punctuation differences without removing combining marks or splitting on spaces.
    return "".join(c for c in unicodedata.normalize("NFC", line).casefold()
                   if unicodedata.category(c)[0] in "LMN")


def choices(response):
    error = ValueError("Üç farklı kanca ve ilk sahne için tutarlı bir seçim gerekli.")
    if not isinstance(response, dict) or set(response) != {"hooks", "shots"}:
        raise error
    hooks = response["hooks"]
    if not isinstance(hooks, list) or len(hooks) != 3:
        raise error
    angles, lines = set(), set()
    for hook in hooks:
        if not isinstance(hook, dict) or set(hook) != {"angle", "line"} or hook["angle"] not in ANGLES:
            raise error
        line = hook["line"]
        if (not isinstance(line, str) or len(line) > 270 or not _key(line)
                or any(ord(c) < 32 for c in line) or any(x in line for x in ("<", ">", "://"))):
            raise error
        angles.add(hook["angle"])
        lines.add(_key(line))
    # An explicit question mark is positive evidence only. Many scripts omit it.
    every_line_is_a_question = all(
        any(c in hook["line"] for c in "?？؟፧՞") for hook in hooks)
    if len(lines) != 3 or len(angles) != 3 or every_line_is_a_question:
        raise error
    shots = response["shots"]
    if not isinstance(shots, list) or not shots or not isinstance(shots[0], dict):
        raise error
    first = shots[0].get("narration")
    if not isinstance(first, str) or first.strip() != hooks[0]["line"].strip():
        raise error
    return [dict(hooks[0], line=first), *hooks[1:]]


REVIEW = """
Audit the actual spoken Reels script independently, in the specified locale. Use weak_hook
for a greeting, interchangeable teaser, bare topic label or long preamble with no concrete
reason to stay. Compare meaning across languages. A bare translation or rewording of the topic
as a question is weak_hook unless the creator requires that exact opening. Look for a concrete
detail, result or contrast beyond the topic. A direct result can work without a question.
Use broken_promise for bait, a setup left unanswered or a promised result that never arrives.
Use wrong_locale for the wrong language, unnatural literal translations or inconsistent register.
Respect explicit creator wording, narrative suspense and list formats. On pass, opening MUST be
a verbatim excerpt of line 1, payoff MUST be a verbatim excerpt of ONE later line that delivers
the promise or explains the result, both in the original script. Do not paraphrase these fields.
"""


def evidence(result, lines):
    """Locate the editor's quotes in the actual narration, including unsegmented writing systems."""
    def quote(text):
        return " ".join(unicodedata.normalize("NFC", text).casefold().split())
    opening, payoff = (quote(result[k]) for k in ("opening", "payoff"))
    if not _key(opening) or opening not in quote(lines[0]) or not _key(payoff) or opening == payoff:
        return None
    return next((i for i, line in enumerate(lines[1:], 2) if payoff in quote(line)), None)


SILENT = """
The spoken opening makes a promise. Choose the fact showing its specific subject, incident
or revealing detail in these frames. A related background, logo or title alone is insufficient.
Do not demand the later answer yet. Use only visible evidence, even if dialogue suggests more.
"""
