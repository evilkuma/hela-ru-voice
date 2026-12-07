"""Build the final dubbing script: official Russian subtitles + manual fixes,
grouped by the VO sound file they belong to, in playback order.

Usage: build_dub_script.py <subtitles_official_ru.json> <out_dir>
Writes dub_script.json (for TTS) and dub_script.md (human-readable).
"""
import json
import re
import sys
from pathlib import Path

# Fixes to the official text (singular variants that used plural "вы").
FIXES = {
    "Prologue/Wrapup/Subt_PrologueWrapup_04_Sin":
        ("Вы совершите это для меня?", "Ты совершишь это для меня?"),
    "Voice/Wrapup/Subt_VoiceWrapup_07_Sin":
        ("о вашей доброте, малыш", "о твоей доброте, малыш"),
}

# Subtitle folder -> VO asset base name. True = the VO has _Sin/_Plu files.
VO_MAP = {
    "Prologue/Opening": ("Opening/VO_Opening_Intro", False),
    "Prologue/Wrapup": ("Opening/VO_Opening_Wrapup", True),
    "Memories/Letter": ("Grandpa/VO_GrandpaLetter", False),
    "Memories/MeetHolger": ("Grandpa/VO_MeetHolger", False),
    "Memories/Wrapup": ("Grandpa/VO_GrandpaWrapup", True),
    "Lovers/Letter": ("Lovers/VO_LoversLetter", False),
    "Lovers/MeetKarl": ("Lovers/VO_MeetKarl", False),
    "Lovers/MeetGohar": ("Lovers/VO_MeetGohar", True),
    "Lovers/Wrapup": ("Lovers/VO_LoversWrapup", True),
    "Voice/Letter": ("Voice/VO_VoiceLetter", False),
    "Voice/MeetJesper": ("Voice/VO_MeetJesper", False),
    "Voice/Jamroom": ("Voice/VO_VoiceJamroom", False),
    "Voice/Wrapup": ("Voice/VO_VoiceWrapup", True),
    "Ending/Cave": ("Ending/VO_Ending_CaveIntro", False),
    "Ending/Door": ("Ending/VO_Ending_Door", False),
    "Ending/Outro": ("Ending/VO_Ending_Outro", False),
}
# Which form to voice when solo and co-op share one audio file.
SHARED_PREFERENCE = "Plu"
SPEAKERS = {"Lovers/Letter": "Gohar", "Memories/Letter": "Holger", "Voice/Letter": "Jesper"}
NAME_RE = re.compile(r"_(\d+)(_Alt)?(?:_(Sin|Plu))?$")


def main(src: Path, out_dir: Path):
    rows = json.loads(src.read_text(encoding="utf-8"))
    applied = []
    for r in rows:
        if r["asset"] in FIXES:
            old, new = FIXES[r["asset"]]
            if old not in r["ru"]:
                sys.exit(f"fix target not found in {r['asset']}: {old!r}")
            r["ru"] = r["ru"].replace(old, new)
            applied.append(r["asset"])

    # group lines by scene folder
    scenes = {}
    for r in rows:
        folder, name = r["asset"].rsplit("/", 1)
        m = NAME_RE.search(name)
        if not m:
            sys.exit(f"unexpected subtitle name: {name}")
        scenes.setdefault(folder, []).append(
            {"n": int(m.group(1)), "variant": m.group(3), "asset": r["asset"], "en": r["en"], "ru": r["ru"]})

    files, notes = [], []
    for folder, (vo, split) in VO_MAP.items():
        lines = sorted(scenes.pop(folder), key=lambda x: x["n"])
        variants = ["Sin", "Plu"] if split else [None]
        for v in variants:
            picked, by_n = [], {}
            for ln in lines:
                by_n.setdefault(ln["n"], {})[ln["variant"]] = ln
            for n in sorted(by_n):
                opts = by_n[n]
                if split:
                    choice = opts.get(v) or opts.get(None)
                else:
                    # single audio file shared by solo and co-op: neutral line, else the
                    # preferred variant (SHARED_PREFERENCE), else the other
                    other = "Sin" if SHARED_PREFERENCE == "Plu" else "Plu"
                    choice = opts.get(None) or opts.get(SHARED_PREFERENCE) or opts.get(other)
                    if not opts.get(None) and "Sin" in opts and "Plu" in opts and opts["Sin"]["ru"] != opts["Plu"]["ru"]:
                        notes.append(f"{vo}: line {n} is Sin/Plu but audio is shared; using {SHARED_PREFERENCE}: {choice['ru']}")
                if choice:
                    picked.append({k: choice[k] for k in ("asset", "en", "ru")})
            files.append({
                "vo": vo + (f"_{v}" if v else ""),
                "speaker": SPEAKERS.get(folder, "Witch"),
                "lines": picked,
            })
    if scenes:
        sys.exit(f"unmapped subtitle folders: {list(scenes)}")

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "dub_script.json").write_text(json.dumps(files, ensure_ascii=False, indent=1), encoding="utf-8")
    md = ["# Hela — сценарий русской озвучки\n"]
    for f in files:
        md.append(f"\n## {f['vo']}  ({f['speaker']})\n")
        md += [f"- {ln['ru']}" for ln in f["lines"]]
    (out_dir / "dub_script.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    print(f"fixes applied: {applied}")
    print(f"VO files: {len(files)}, lines: {sum(len(f['lines']) for f in files)}")
    for f in files:
        print(f"  {f['vo']:34} {f['speaker']:7} {len(f['lines']):3} lines, {sum(len(l['ru']) for l in f['lines']):5} chars")
    print("\nnotes:")
    for n in notes:
        print("  " + n)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
