"""Opt-in, billable text-only check of the same Codex preview used in the desktop."""
import argparse
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cuetocut.engine import director, reels


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("topic")
    parser.add_argument("languages", nargs="+", type=reels.locale)
    parser.add_argument("--seconds", type=int, choices=(15, 30), default=15)
    parser.add_argument("--genre", choices=("factual", "fiction"), default="factual")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    failed = []
    for lang in dict.fromkeys(args.languages):
        target = args.output / f"script-{lang}.json"
        if target.exists():
            raise FileExistsError(target)
        start = time.monotonic()
        try:
            draft = director.reel_script(ROOT, args.topic, args.seconds, args.genre, lang, model=director.codex_model())
        except (ValueError, OSError) as error:
            print(lang, "FAILED", error, flush=True)
            failed.append(lang)
            continue
        draft.update(topic=args.topic, seconds=args.seconds, genre=args.genre)
        with target.open("x", encoding="utf8") as out:
            json.dump(draft, out, ensure_ascii=False, indent=2)
        print(lang, round(time.monotonic() - start), draft["hooks"][0]["line"], flush=True)
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(run())
