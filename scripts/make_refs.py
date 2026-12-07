"""Cut voice-cloning reference clips for each speaker from the English VO.

Usage: make_refs.py <timing.json> <voice_wav_dir> <out_dir>

Takes consecutive well-matched lines of a scene until ~target seconds of speech,
joins them with short pauses, loudness-normalizes, and saves <Speaker>.wav (24 kHz mono).
"""
import json
import subprocess
import sys
from pathlib import Path

# speaker -> (VO file, target seconds of speech)
SOURCES = {
    "Witch": ("Opening/VO_Opening_Intro", 18.0),
    "Gohar": ("Lovers/VO_LoversLetter", 15.0),
    "Holger": ("Grandpa/VO_GrandpaLetter", 15.0),
    "Jesper": ("Voice/VO_VoiceLetter", 15.0),
}


def main(timing_path: Path, wav_dir: Path, out_dir: Path):
    timing = json.loads(timing_path.read_text(encoding="utf-8"))
    out_dir.mkdir(parents=True, exist_ok=True)
    for speaker, (vo, target) in SOURCES.items():
        lines = [l for l in timing[vo]["lines"] if l["voiced"] and l["match"] >= 0.9 and not l.get("override")]
        picked, total = [], 0.0
        for l in lines:
            dur = l["end"] - l["start"]
            if dur > 8 or dur < 0.8:
                continue
            picked.append((l["start"] - 0.08, l["end"] + 0.12))
            total += dur
            if total >= target:
                break
        src = wav_dir / f"{vo.split('/')[-1]}.wav"
        parts = "".join(f"[0:a]atrim={s:.3f}:{e:.3f},asetpts=PTS-STARTPTS,apad=pad_dur=0.25[p{i}];" for i, (s, e) in enumerate(picked))
        concat = "".join(f"[p{i}]" for i in range(len(picked))) + f"concat=n={len(picked)}:v=0:a=1,loudnorm=I=-20:TP=-2,aresample=24000[out]"
        out = out_dir / f"{speaker}.wav"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
                        "-filter_complex", parts + concat, "-map", "[out]", "-ac", "1", "-c:a", "pcm_s16le", str(out)],
                       check=True)
        print(f"{speaker:7} {len(picked)} lines, {total:4.1f}s speech -> {out}")
        for l in lines[: len(picked)]:
            pass


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
