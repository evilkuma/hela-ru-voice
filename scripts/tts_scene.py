"""Generate Russian VO for one or more scenes with XTTS-v2 and fit it to the original timing.

Usage: tts_scene.py <timing.json> <refs_dir> <out_dir> [--voices voices.json] <vo_name> [<vo_name> ...]
       (vo_name like VO_MeetKarl, or "all")

voices.json maps a speaker (Witch, Gohar, Holger, Jesper) to {"speaker": "<XTTS built-in voice>"}
or {"ref": "<name>"} = clone from <refs_dir>/<name>.wav. Without --voices every speaker is
cloned from <refs_dir>/<speaker>.wav.

For each voiced line: synthesize Russian with the speaker's voice, trim
silence, speed up (max MAX_SPEEDUP) if it does not fit before the next line,
and place it at the original start time. Output per scene:
  <out_dir>/<vo>.wav          48 kHz mono, same length as the English file
  <out_dir>/<vo>.report.json  per-line timing/fit info
XTTS-v2 is under the Coqui Public Model License (non-commercial); Coqui asks you to accept it on first run.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
import torch

import torchaudio  # noqa: E402
import TTS.tts.models.xtts as xtts_module  # noqa: E402
from TTS.api import TTS  # noqa: E402


def _load_audio_sf(audiopath, sampling_rate):
    """Replacement for xtts.load_audio: torchaudio.load needs FFmpeg DLLs (torchcodec),
    which this machine doesn't have; our reference clips are plain WAV anyway."""
    data, lsr = sf.read(audiopath, dtype="float32", always_2d=True)
    audio = torch.from_numpy(data.T.copy())
    if audio.size(0) != 1:
        audio = torch.mean(audio, dim=0, keepdim=True)
    if lsr != sampling_rate:
        audio = torchaudio.functional.resample(audio, lsr, sampling_rate)
    return audio.clamp_(-1, 1)


xtts_module.load_audio = _load_audio_sf

SR_OUT = 48000
MAX_SPEEDUP = 1.25
GAP_BEFORE_NEXT = 0.12  # seconds of air kept before the next line
MAX_TAKES = 4           # extra XTTS takes when a line comes out too long
TAKE_IF_SPEEDUP = 1.12  # try more takes if the first one needs more speed-up than this
MAX_DRIFT = 1.0         # a line may start at most this much later than the original


def tts_text(text):
    """Normalize the official subtitle text for speech."""
    t = text.replace("−", "—")  # math minus used as a dash -> em dash
    t = t.lstrip(" .…")               # a leading ellipsis (continuation) is not spoken
    for p in "!?":                         # "!..." / "?..." makes XTTS ramble on
        t = t.replace(p + "...", p).replace(p + "…", p)
    return " ".join(t.split())


def load_mono(path, sr):
    data, file_sr = sf.read(path, dtype="float32", always_2d=True)
    data = data.mean(axis=1)
    if file_sr != sr:
        data = resample(data, file_sr, sr)
    return data


def resample(x, sr_in, sr_out):
    with tempfile.TemporaryDirectory() as td:
        a, b = Path(td) / "a.wav", Path(td) / "b.wav"
        sf.write(a, x, sr_in)
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(a),
                        "-af", f"aresample={sr_out}:resampler=soxr", str(b)], check=True)
        return sf.read(b, dtype="float32")[0]


def stretch(x, sr, factor):
    """Speed up by factor (>1) without pitch change."""
    with tempfile.TemporaryDirectory() as td:
        a, b = Path(td) / "a.wav", Path(td) / "b.wav"
        sf.write(a, x, sr)
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(a),
                        "-af", f"atempo={factor:.4f}", str(b)], check=True)
        return sf.read(b, dtype="float32")[0]


def trim_silence(x, sr, thresh_db=-45, pad=0.04):
    win = int(0.01 * sr)
    if len(x) < win:
        return x
    frames = x[: len(x) // win * win].reshape(-1, win)
    db = 20 * np.log10(np.sqrt((frames ** 2).mean(axis=1)) + 1e-9)
    idx = np.where(db > thresh_db)[0]
    if len(idx) == 0:
        return x
    s = max(idx[0] * win - int(pad * sr), 0)
    e = min((idx[-1] + 1) * win + int(pad * sr), len(x))
    return x[s:e]


def voice_kwargs(voices, refs: Path, speaker: str):
    v = voices.get(speaker, {"ref": speaker})
    if "speaker" in v:
        return {"speaker": v["speaker"]}
    return {"speaker_wav": str(refs / f"{v['ref']}.wav")}


def main(timing_path: Path, refs: Path, out_dir: Path, names, voices=None):
    voices = voices or {}
    timing = json.loads(timing_path.read_text(encoding="utf-8"))
    by_name = {vo.split("/")[-1]: (vo, d) for vo, d in timing.items()}
    if names == ["all"]:
        names = list(by_name)
    out_dir.mkdir(parents=True, exist_ok=True)

    tts = TTS("tts_models/multilingual/multi-dataset/xtts_v2").to("cuda")
    eng_dir = timing_path.parent.parent / "audio_en" / "voice"

    for name in names:
        vo, d = by_name[name]
        vkw = voice_kwargs(voices, refs, d["speaker"])
        total_len = sf.info(eng_dir / f"{name}.wav").duration
        track = np.zeros(int(total_len * SR_OUT) + SR_OUT, dtype=np.float32)
        voiced = [l for l in d["lines"] if l["voiced"]]
        report = []
        prev_end = 0.0  # where the previous Russian line actually ended
        for i, l in enumerate(voiced):
            # Start at the original time, or a bit later if the previous line ran over.
            start = max(l["start"], prev_end + GAP_BEFORE_NEXT)
            drift = start - l["start"]
            next_start = voiced[i + 1]["start"] if i + 1 < len(voiced) else total_len
            # The next line may itself drift by up to MAX_DRIFT, so it is a soft limit.
            slot = max(next_start - start - GAP_BEFORE_NEXT, l["end"] - l["start"] - drift, 0.3)
            hard_slot = next_start + MAX_DRIFT - start - GAP_BEFORE_NEXT

            text = tts_text(l["ru"])
            best = None
            for take in range(MAX_TAKES):
                wav = tts.tts(text=text, language="ru", split_sentences=False, **vkw)
                x = resample(trim_silence(np.asarray(wav, dtype=np.float32), 24000), 24000, SR_OUT)
                if best is None or len(x) < len(best):
                    best = x
                if len(best) / SR_OUT <= slot * TAKE_IF_SPEEDUP:
                    break
            x, takes = best, take + 1
            dur = len(x) / SR_OUT
            speed = 1.0
            if dur > slot:
                speed = min(dur / slot, MAX_SPEEDUP)
                x = stretch(x, SR_OUT, speed)
            final = len(x) / SR_OUT
            s = int(start * SR_OUT)
            track[s : s + len(x)] += x[: max(0, len(track) - s)]
            prev_end = start + final
            status = "ok" if final <= slot + 0.02 else ("drift" if final <= hard_slot else "OVERFLOW")
            report.append({"asset": l["asset"], "ru": l["ru"], "tts_text": text, "orig_start": l["start"],
                           "start": round(start, 3), "drift": round(drift, 2),
                           "orig_dur": round(l["end"] - l["start"], 2), "slot": round(slot, 2),
                           "ru_dur": round(dur, 2), "takes": takes, "speed": round(speed, 2),
                           "final_dur": round(final, 2), "status": status})
            print(f"  {start:7.2f}s (+{drift:.2f}) orig {l['end'] - l['start']:4.1f}s slot {slot:4.1f}s ru {dur:4.1f}s "
                  f"takes {takes} x{speed:.2f} {status:8} {text[:50]}")
        track = track[: int(total_len * SR_OUT)]
        peak = np.abs(track).max()
        if peak > 0.98:
            track *= 0.98 / peak
        sf.write(out_dir / f"{name}.wav", track, SR_OUT, subtype="PCM_16")
        (out_dir / f"{name}.report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        over = sum(1 for r in report if r["status"] != "ok")
        print(f"{name}: {len(report)} lines, overflow {over} -> {out_dir / (name + '.wav')}")


if __name__ == "__main__":
    args = sys.argv[1:]
    voices = {}
    if "--voices" in args:
        i = args.index("--voices")
        voices = {k: v for k, v in json.loads(Path(args[i + 1]).read_text(encoding="utf-8")).items()
                  if not k.startswith("_")}
        del args[i:i + 2]
    main(Path(args[0]), Path(args[1]), Path(args[2]), args[3:], voices)
