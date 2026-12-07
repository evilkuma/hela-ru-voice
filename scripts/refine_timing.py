"""Second pass for lines Whisper could not match (short exclamations etc.).

Usage: refine_timing.py <timing.json> <voice_wav_dir>

For every line with a weak match, looks at the gap between its neighbours and
uses Silero VAD (bundled with faster-whisper) to find the speech there.
Updates timing.json in place and marks refined lines with "refined": true.
"""
import json
import sys
from pathlib import Path

from faster_whisper.audio import decode_audio
from faster_whisper.vad import VadOptions, get_speech_timestamps

SR = 16000
WEAK = 0.6


def vad_segments(wav: Path):
    audio = decode_audio(str(wav), sampling_rate=SR)
    opts = VadOptions(threshold=0.4, min_silence_duration_ms=300, speech_pad_ms=60)
    return [(s["start"] / SR, s["end"] / SR) for s in get_speech_timestamps(audio, opts)], len(audio) / SR


def main(timing_path: Path, wav_dir: Path):
    timing = json.loads(timing_path.read_text(encoding="utf-8"))
    for vo, d in timing.items():
        lines = d["lines"]
        weak = [i for i, l in enumerate(lines) if l["match"] < WEAK]
        if not weak:
            continue
        name = vo.split("/")[-1]
        segs, dur = vad_segments(wav_dir / f"{name}.wav")
        for i in weak:
            l = lines[i]
            prev_end = next((lines[j]["end"] for j in range(i - 1, -1, -1) if lines[j]["match"] >= WEAK), 0.0)
            next_start = next((lines[j]["start"] for j in range(i + 1, len(lines)) if lines[j]["match"] >= WEAK), dur)
            inside = [(max(s, prev_end), min(e, next_start)) for s, e in segs
                      if e > prev_end + 0.05 and s < next_start - 0.05]
            inside = [(s, e) for s, e in inside if e - s > 0.15]
            old = (l["start"], l["end"])
            if l["end"] is not None and l["match"] > 0:
                # Partial match: trust the matched end, take the VAD segment that contains it.
                seg = next(((s, e) for s, e in inside if s <= l["end"] - 0.05 <= e), None)
                if seg:
                    l["start"], l["end"] = seg[0], max(seg[1], l["end"])
            elif inside:
                # Nothing matched: first line -> segment closest to the next line;
                # otherwise -> first speech after the previous line.
                seg = inside[-1] if i == 0 else inside[0]
                l["start"], l["end"] = seg
            l["start"] = round(l["start"], 3) if l["start"] is not None else None
            l["end"] = round(l["end"], 3) if l["end"] is not None else None
            l["refined"] = True
            print(f"{name:24} '{l['en']}': {old} -> ({l['start']}, {l['end']})   gap {prev_end:.2f}..{next_start:.2f}, "
                  f"speech in gap: {[(round(s, 2), round(e, 2)) for s, e in inside]}")
    # Manual overrides win over everything automatic.
    ov_path = timing_path.parent / "timing_overrides.json"
    overrides = json.loads(ov_path.read_text(encoding="utf-8")) if ov_path.exists() else {}
    used = set()
    for vo, d in timing.items():
        for l in d["lines"]:
            l.setdefault("voiced", True)
            key = f"{vo}|{l['asset']}"
            if key in overrides:
                used.add(key)
                for field in ("start", "end", "voiced", "check"):
                    if field in overrides[key]:
                        l[field] = overrides[key][field]
                l["override"] = True
    unused = [k for k in overrides if not k.startswith("_") and k not in used]
    if unused:
        sys.exit(f"overrides not matching any line: {unused}")
    print(f"\napplied {len(used)} manual overrides")

    timing_path.write_text(json.dumps(timing, ensure_ascii=False, indent=1), encoding="utf-8")

    missing = [(vo, l["en"]) for vo, d in timing.items() for l in d["lines"] if l["start"] is None and l["voiced"]]
    print(f"\nlines still without timing: {missing or 'none'}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
