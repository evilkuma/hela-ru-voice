"""Find suspicious generated dialogue lines (XTTS hallucinations / dropouts).

Usage: qa_dialogue.py <dialogue.json> <wav_dir> [--delete]

Flags lines whose speaking rate is far outside the typical range for that voice
(very long audio = babbling/long tail, very short = dropped words) or that are
mostly silent. With --delete the flagged WAVs are removed so that a re-run of
tts_dialogue.py regenerates exactly those lines.
"""
import json
import statistics
import sys
from pathlib import Path

import numpy as np
import soundfile as sf


def silent_fraction(x, sr):
    n = int(0.05 * sr)
    frames = x[: len(x) // n * n].reshape(-1, n)
    db = 20 * np.log10(np.sqrt((frames ** 2).mean(axis=1)) + 1e-9)
    return float((db < -45).mean())


def main(dialogue_json: Path, wav_dir: Path, delete: bool):
    rows = json.loads(dialogue_json.read_text(encoding="utf-8"))
    items = []
    for r in rows:
        for l in r["lines"]:
            f = wav_dir / f"{r['dda']}_{l['index']}.wav"
            if not f.exists():
                continue
            x, sr = sf.read(f, dtype="float32")
            chars = max(len(l["ru_tts"]), 1)
            items.append({"file": f, "char": r["character"], "text": l["ru_tts"], "chars": chars,
                          "dur": len(x) / sr, "rate": chars / (len(x) / sr), "silent": silent_fraction(x, sr)})
    by_char = {}
    for it in items:
        by_char.setdefault(it["char"], []).append(it["rate"])
    flagged = []
    for it in items:
        med = statistics.median(by_char[it["char"]])
        slow = it["rate"] < med * 0.55 and it["dur"] > 2.0          # far too long for the text
        fast = it["rate"] > med * 1.8 and it["chars"] > 25           # words dropped
        quiet = it["silent"] > 0.6
        if slow or fast or quiet:
            it["why"] = "too long" if slow else ("too short" if fast else "mostly silent")
            flagged.append(it)
    print(f"checked {len(items)} lines, flagged {len(flagged)}")
    for it in flagged:
        print(f"  {it['why']:13} {it['dur']:5.1f}s {it['chars']:4} chars  {it['file'].name:45} {it['text'][:50]}")
        if delete:
            it["file"].unlink()
    if delete and flagged:
        print("deleted flagged files; re-run tts_dialogue.py to regenerate them")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), "--delete" in sys.argv)
