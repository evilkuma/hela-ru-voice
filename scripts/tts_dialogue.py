"""Generate Russian VO for in-game dialogue lines (DDA assets) with XTTS-v2.

Usage:
  tts_dialogue.py <dialogue.json> <voices.json> <refs_dir> <out_dir>            all lines
  tts_dialogue.py <dialogue.json> <voices.json> <refs_dir> <out_dir> --samples  one line per character
  tts_dialogue.py ... --only DDA_A,DDA_B                                         just these dialogues

One mono 48 kHz WAV per line: <out_dir>/<DDA>_<index>.wav, loudness-matched to the
cutscene VO, plus manifest.json for ue_import.py (dest /Game/HelaRU/Dialogue).
Already generated lines are skipped (delete a WAV to regenerate it).
XTTS-v2 is under the Coqui Public Model License (non-commercial); Coqui asks you to accept it on first run.
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).parent))
import tts_scene as ts  # noqa: E402  (XTTS setup, loader patch, helpers)
from make_game_wavs import speech_rms_db  # noqa: E402

TARGET_SPEECH_DB = -24.0   # cutscene VO centre channel speech level
DEST = "/Game/HelaRU/Dialogue"
SR = ts.SR_OUT


def synth(tts, voice, refs, text):
    kw = {"speaker_wav": str(refs / f"{voice['ref']}.wav")} if "ref" in voice else {"speaker": voice["speaker"]}
    wav = tts.tts(text=text, language="ru", split_sentences=True, **kw)
    x = ts.resample(ts.trim_silence(np.asarray(wav, dtype=np.float32), 24000), 24000, SR)
    x *= 10 ** ((TARGET_SPEECH_DB - speech_rms_db(x, SR)) / 20)
    peak = float(np.abs(x).max())
    if peak > 0.97:
        x *= 0.97 / peak
    return np.concatenate([np.zeros(int(0.15 * SR), np.float32), x])  # small lead-in


def main(dialogue_json: Path, voices_json: Path, refs: Path, out_dir: Path, samples: bool, only):
    rows = json.loads(dialogue_json.read_text(encoding="utf-8"))
    voices = {k: v for k, v in json.loads(voices_json.read_text(encoding="utf-8")).items() if not k.startswith("_")}
    out_dir.mkdir(parents=True, exist_ok=True)
    tts = ts.TTS("tts_models/multilingual/multi-dataset/xtts_v2").to("cuda")

    if samples:
        done = set()
        for r in rows:
            c = r["character"]
            if c in done or c not in voices or not r["lines"]:
                continue
            line = max(r["lines"], key=lambda l: len(l["ru_tts"]))
            if len(line["ru_tts"]) < 60:
                continue  # prefer a dialogue with a meaty line
            done.add(c)
            label = voices[c].get("ref") or voices[c]["speaker"].replace(" ", "")
            dst = out_dir / f"{c.replace('CDA_', '')}__{label}.wav"
            sf.write(dst, synth(tts, voices[c], refs, ts.tts_text(line["ru_tts"])), SR, subtype="PCM_16")
            print(f"{c:22} {label:18} {line['ru_tts'][:70]}")
        missing = sorted(set(voices) - done)
        if missing:
            print("no sample (only short lines):", missing)
        return

    manifest, made, skipped = [], 0, []
    for r in rows:
        if only and r["dda"] not in only:
            continue
        voice = voices.get(r["character"])
        if not voice:
            skipped.append(f"{r['dda']} ({r['character']})")
            continue
        for l in r["lines"]:
            name = f"{r['dda']}_{l['index']}"
            dst = out_dir / f"{name}.wav"
            if not dst.exists():
                sf.write(dst, synth(tts, voice, refs, ts.tts_text(l["ru_tts"])), SR, subtype="PCM_16")
                made += 1
                if made % 25 == 0:
                    print(f"  ... {made} lines generated", flush=True)
            manifest.append({"wav": str(dst), "dest_path": DEST, "name": name})
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"{len(manifest)} lines in manifest, {made} newly generated -> {out_dir}")
    if skipped:
        print("skipped (no voice assigned):", skipped)


if __name__ == "__main__":
    args = sys.argv[1:]
    only = set()
    if "--only" in args:
        i = args.index("--only")
        only = set(args[i + 1].split(","))
        del args[i:i + 2]
    samples = "--samples" in args
    args = [a for a in args if a != "--samples"]
    main(Path(args[0]), Path(args[1]), Path(args[2]), Path(args[3]), samples, only)
