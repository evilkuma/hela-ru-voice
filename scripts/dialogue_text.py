"""Extract the lines of DialogueDataAsset files (DDA_*) with official translations.

Usage: dialogue_text.py <Dialogue dir> <Localization/Game dir> <out.json> [name_filter ...]

A DDA's uexp holds FTexts: NotificationText, SpeakerName, then the Dialogue
array (one FText per line, in order). FTexts referencing a string table
(speaker names from ST_Characters) have no 32-hex key and are skipped as lines.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from extract_subtitles import read_fstrings  # noqa: E402
from locres_subtitles import read_locres  # noqa: E402

KEY_RE = re.compile(r"^[0-9A-F]{32}$")
TAG_RE = re.compile(r"<[^>]*>")


def dda_lines(uexp: Path):
    """[(key, english)] for every keyed FText, in file order."""
    out, key = [], None
    for _, s in read_fstrings(uexp.read_bytes()):
        if KEY_RE.match(s):
            key = s
        elif key and len(s) > 1:
            out.append((key, s))
            key = None
    return out


def main(dlg_dir: Path, loc_dir: Path, out_json: Path, filters):
    ru = {k: v for (_, k), v in read_locres(loc_dir / "ru" / "Game.locres").items()}
    rows = []
    for uexp in sorted(dlg_dir.rglob("DDA_*.uexp")):
        if filters and not any(f in uexp.stem for f in filters):
            continue
        cda = re.search(rb"CDA_\w+", uexp.with_suffix(".uasset").read_bytes())
        lines = [{"index": i, "key": k, "en": en, "ru": ru.get(k), "ru_tts": TAG_RE.sub("", ru.get(k) or "").strip()}
                 for i, (k, en) in enumerate(dda_lines(uexp))]
        rows.append({"dda": uexp.stem, "folder": uexp.parent.relative_to(dlg_dir).as_posix(),
                     "character": cda.group(0).decode() if cda else None, "lines": lines})
    out_json.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in rows:
        print(f"== {r['dda']}  ({r['character']}, {len(r['lines'])} lines)")
        for l in r["lines"]:
            print(f"   [{l['index']}] EN: {l['en']}\n       RU: {l['ru']}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4:])
