"""Audition XTTS-v2 built-in voices: render one line with several candidate voices.

Usage: voice_samples.py <candidates.json> <out_dir>

candidates.json: {"<Role>": {"text": "<line to read>", "speakers": ["Name A", "Name B", ...]}, ...}
Writes <out_dir>/<Role>__<Speaker>.wav (48 kHz mono, loudness-matched) for side-by-side listening.
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).parent))
import tts_scene as ts  # noqa: E402
from make_game_wavs import speech_rms_db  # noqa: E402

TARGET_SPEECH_DB = -24.0


def main(cand_path: Path, out_dir: Path):
    cands = {k: v for k, v in json.loads(cand_path.read_text(encoding="utf-8")).items() if not k.startswith("_")}
    out_dir.mkdir(parents=True, exist_ok=True)
    tts = ts.TTS("tts_models/multilingual/multi-dataset/xtts_v2").to("cuda")
    known = set(tts.speakers)
    for role, c in cands.items():
        text = ts.tts_text(c["text"])
        for sp in c["speakers"]:
            if sp not in known:
                print(f"unknown speaker: {sp}")
                continue
            wav = tts.tts(text=text, speaker=sp, language="ru", split_sentences=True)
            x = ts.resample(ts.trim_silence(np.asarray(wav, dtype=np.float32), 24000), 24000, ts.SR_OUT)
            x *= 10 ** ((TARGET_SPEECH_DB - speech_rms_db(x, ts.SR_OUT)) / 20)
            x *= min(1.0, 0.97 / max(float(np.abs(x).max()), 1e-9))
            dst = out_dir / f"{role}__{sp.replace(' ', '')}.wav"
            sf.write(dst, x, ts.SR_OUT, subtype="PCM_16")
            print(f"{role:8} {sp:20} {len(x) / ts.SR_OUT:4.1f}s")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
