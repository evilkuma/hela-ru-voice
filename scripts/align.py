"""Find where each subtitle line is spoken in the original English VO.

Usage: align.py <dub_script.json> <voice_wav_dir> <out timing.json>

Runs faster-whisper (word timestamps) on each VO file, then aligns the known
subtitle text to the recognized words with difflib, so every line gets a
start/end time. Lines are matched in order; unmatched lines are reported.
"""
import difflib
import json
import os
import re
import sys
from pathlib import Path

# ctranslate2 needs cuBLAS/cuDNN DLLs; reuse the ones bundled with PyTorch.
import torch  # noqa: E402

_torch_lib = str(Path(torch.__file__).parent / "lib")
os.add_dll_directory(_torch_lib)
os.environ["PATH"] = _torch_lib + os.pathsep + os.environ["PATH"]

from faster_whisper import WhisperModel  # noqa: E402

WORD_RE = re.compile(r"[a-z0-9']+")
# Words of one subtitle line further apart than this (seconds) are not the same utterance.
MAX_WORD_GAP = 1.5


def norm_words(text):
    return WORD_RE.findall(text.lower().replace("’", "'"))


def main(script_path: Path, wav_dir: Path, out_path: Path):
    script = json.loads(script_path.read_text(encoding="utf-8"))
    model = WhisperModel("large-v3", device="cuda", compute_type="float16")
    result = {}
    cache_dir = out_path.parent / "whisper_cache"
    cache_dir.mkdir(exist_ok=True)

    for entry in script:
        vo_name = entry["vo"].split("/")[-1]
        wav = wav_dir / f"{vo_name}.wav"
        cache = cache_dir / f"{vo_name}.json"
        if cache.exists():
            words = json.loads(cache.read_text(encoding="utf-8"))
        else:
            segments, info = model.transcribe(str(wav), language="en", word_timestamps=True,
                                              vad_filter=True, beam_size=5,
                                              initial_prompt=" ".join(l["en"] for l in entry["lines"]))
            words = [{"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)}
                     for seg in segments for w in seg.words]
            cache.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")

        # Flatten: recognized tokens and subtitle tokens (with owning line index).
        rec_tok, rec_time = [], []
        for w in words:
            for t in norm_words(w["w"]):
                rec_tok.append(t)
                rec_time.append((w["s"], w["e"]))
        sub_tok, sub_line = [], []
        for i, line in enumerate(entry["lines"]):
            for t in norm_words(line["en"]):
                sub_tok.append(t)
                sub_line.append(i)

        sm = difflib.SequenceMatcher(a=sub_tok, b=rec_tok, autojunk=False)
        hits = {}  # line index -> [(start, end)] of matched recognized words
        for a, b, size in sm.get_matching_blocks():
            for k in range(size):
                hits.setdefault(sub_line[a + k], []).append(rec_time[b + k])

        # A common word ("I", "the", ...) can match a stray occurrence far away.
        # Keep only the densest cluster of matched words per line.
        spans = {}
        matched_tokens = [0] * len(entry["lines"])
        for li, times in hits.items():
            times.sort()
            clusters, cur = [], [times[0]]
            for t in times[1:]:
                if t[0] - cur[-1][1] > MAX_WORD_GAP:
                    clusters.append(cur)
                    cur = [t]
                else:
                    cur.append(t)
            clusters.append(cur)
            best = max(clusters, key=lambda c: (len(c), c[0][0]))
            spans[li] = (best[0][0], max(e for _, e in best))
            matched_tokens[li] = len(best)

        lines_out = []
        for i, line in enumerate(entry["lines"]):
            total = sum(1 for x in sub_line if x == i)
            span = spans.get(i)
            lines_out.append({
                "asset": line["asset"], "en": line["en"], "ru": line["ru"],
                "start": span[0] if span else None, "end": span[1] if span else None,
                "match": round(matched_tokens[i] / max(total, 1), 2),
            })
        duration = words[-1]["e"] if words else 0
        result[entry["vo"]] = {"speaker": entry["speaker"], "lines": lines_out,
                               "recognized": " ".join(w["w"] for w in words)}

        weak = [l for l in lines_out if l["match"] < 0.6]
        print(f"{vo_name:26} {len(lines_out):2} lines, speech ends {duration:6.1f}s, weak matches: {len(weak)}")
        for l in weak:
            print(f"    match {l['match']:.2f}: {l['en']}")

    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
