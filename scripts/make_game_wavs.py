"""Turn the generated mono Russian VO into 5.1 WAVs shaped like the original mix,
and write the import manifest for the UE editor script.

Usage: make_game_wavs.py <timing.json> <out_ru_dir> <game_wav_dir>

Original VO layout: voice in FC, a quiet room reverb in FL/FR (~-17 dB) and
BL/BR (~-19 dB), silent LFE. We rebuild the same from the dry Russian voice.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf


def speech_rms_db(x, sr, gate_db=-50.0):
    """RMS over 50 ms frames that are louder than the gate (i.e. speech only)."""
    n = int(0.05 * sr)
    frames = x[: len(x) // n * n].reshape(-1, n)
    rms = np.sqrt((frames ** 2).mean(axis=1))
    db = 20 * np.log10(rms + 1e-9)
    active = rms[db > gate_db]
    return 20 * np.log10(np.sqrt((active ** 2).mean()) + 1e-9) if len(active) else -120.0

FILTER = (
    "[0:a]asplit=4[c][a][b][l];"
    "[a]aecho=0.8:0.6:70|130:0.35|0.2,volume=-11dB,asplit=2[fl][fr];"
    "[b]aecho=0.8:0.5:110|190:0.3|0.2,volume=-12dB,asplit=2[bl][br];"
    "[l]volume=0[lfe];"
    "[fl][fr][c][lfe][bl][br]join=inputs=6:channel_layout=5.1:"
    "map=0.0-FL|1.0-FR|2.0-FC|3.0-LFE|4.0-BL|5.0-BR[out]"
)


def main(timing_path: Path, ru_dir: Path, out_dir: Path):
    timing = json.loads(timing_path.read_text(encoding="utf-8"))
    out_dir.mkdir(parents=True, exist_ok=True)
    en_dir = timing_path.parent.parent / "audio_en" / "voice"
    manifest = []
    for vo in timing:
        folder, name = vo.rsplit("/", 1)
        src = ru_dir / f"{name}.wav"
        if not src.exists():
            sys.exit(f"missing generated file: {src}")
        dst = out_dir / f"{name}.wav"
        # Match the speech loudness of the original English voice channel.
        ru, sr = sf.read(src, dtype="float32")
        en, en_sr = sf.read(en_dir / f"{name}.wav", dtype="float32")
        gain_db = speech_rms_db(en, en_sr) - speech_rms_db(ru, sr)
        ru = ru * (10 ** (gain_db / 20))
        peak = float(np.abs(ru).max())
        if peak > 0.97:  # never clip
            ru *= 0.97 / peak
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / "ru.wav"
            sf.write(tmp, ru, sr, subtype="FLOAT")
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(tmp),
                            "-filter_complex", FILTER, "-map", "[out]", "-ar", "48000", "-c:a", "pcm_s16le", str(dst)],
                           check=True)
        manifest.append({"wav": str(dst), "dest_path": f"/Game/SH/Sounds/Cutscenes/VO/{folder}", "name": name})
        print(f"{name:26} gain {gain_db:+5.1f} dB -> {dst.name}")
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"{len(manifest)} files, manifest written")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
