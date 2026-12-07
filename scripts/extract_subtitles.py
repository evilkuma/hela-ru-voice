"""Extract subtitle text from Hela's Subt_*.uexp SoundWave assets.

Each subtitle asset is a silent SoundWave that carries an FText (localization
key + English source string). We scan the .uexp for serialized FStrings:
int32 length (negative = UTF-16) followed by the characters and a null.
"""
import json
import re
import struct
import sys
from pathlib import Path

KEY_RE = re.compile(r"^[0-9A-F]{32}$")


def read_fstrings(data: bytes):
    out = []
    i = 0
    n = len(data)
    while i + 4 < n:
        (length,) = struct.unpack_from("<i", data, i)
        if 2 <= length <= 4000 and i + 4 + length <= n:
            raw = data[i + 4 : i + 4 + length]
            if raw[-1] == 0:
                try:
                    s = raw[:-1].decode("utf-8")
                except UnicodeDecodeError:
                    s = None
                if s and all(c.isprintable() or c in "\n\r\t" for c in s):
                    out.append((i, s))
                    i += 4 + length
                    continue
        elif -4000 <= length <= -2 and i + 4 - 2 * length <= n:
            raw = data[i + 4 : i + 4 - 2 * length]
            if raw[-2:] == b"\x00\x00":
                try:
                    s = raw[:-2].decode("utf-16-le")
                except UnicodeDecodeError:
                    s = None
                if s and all(c.isprintable() or c in "\n\r\t" for c in s):
                    out.append((i, s))
                    i += 4 - 2 * length
                    continue
        i += 1
    return out


def main(root: Path, out_json: Path):
    rows = []
    for uexp in sorted(root.rglob("Subt_*.uexp")):
        strings = [s for _, s in read_fstrings(uexp.read_bytes())]
        key = next((s for s in strings if KEY_RE.match(s)), None)
        texts = [s for s in strings if not KEY_RE.match(s) and len(s) > 1]
        rel = uexp.relative_to(root).with_suffix("").as_posix()
        # Long subtitles are stored as several cue lines; keep them separately and joined.
        rows.append({"asset": rel, "key": key, "lines": texts, "en": " ".join(texts)})
    out_json.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in rows:
        print(f"{r['asset'].split('/Subtitles/')[-1]:45} | {r['en']}")
    print(f"\n{len(rows)} subtitle assets, {sum(1 for r in rows if r['en'])} with text", file=sys.stderr)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
