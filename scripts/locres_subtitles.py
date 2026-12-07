"""Pull official translations of the cutscene subtitles out of Game.locres.

Usage: locres_subtitles.py <Subtitles dir> <Localization/Game dir> <out.json> [culture]

Each Subt_*.uexp holds one or more FTexts (key + English source line).
We pair every source line with the key serialized right before it, then look
the key up in <culture>/Game.locres (and en/Game.locres for comparison).
"""
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from extract_subtitles import read_fstrings  # noqa: E402

LOCRES_MAGIC = bytes.fromhex("0E147475674A03FC4A15909DC3377F1B")
KEY_RE = re.compile(r"^[0-9A-F]{32}$")


class R:
    def __init__(self, b, p=0):
        self.b, self.p = b, p

    def u8(self):
        self.p += 1
        return self.b[self.p - 1]

    def u32(self):
        self.p += 4
        return struct.unpack_from("<I", self.b, self.p - 4)[0]

    def i32(self):
        self.p += 4
        return struct.unpack_from("<i", self.b, self.p - 4)[0]

    def i64(self):
        self.p += 8
        return struct.unpack_from("<q", self.b, self.p - 8)[0]

    def fstr(self):
        n = self.i32()
        if n == 0:
            return ""
        if n < 0:
            s = self.b[self.p : self.p - 2 * n][:-2].decode("utf-16-le")
            self.p += -2 * n
        else:
            s = self.b[self.p : self.p + n][:-1].decode("utf-8")
            self.p += n
        return s


def read_locres(path: Path) -> dict:
    """Return {(namespace, key): text}."""
    b = path.read_bytes()
    r = R(b)
    if b[:16] != LOCRES_MAGIC:
        raise ValueError(f"{path}: legacy locres without magic is not supported")
    r.p = 16
    ver = r.u8()
    str_off = r.i64()
    # string table
    t = R(b, str_off)
    strings = []
    for _ in range(t.i32()):
        strings.append(t.fstr())
        if ver >= 2:
            t.i32()  # ref count
    if ver >= 2:
        r.u32()  # entries count
    out = {}
    for _ in range(r.u32()):
        if ver >= 2:
            r.u32()
        ns = r.fstr()
        for _ in range(r.u32()):
            if ver >= 2:
                r.u32()
            key = r.fstr()
            r.u32()  # source string hash
            out[(ns, key)] = strings[r.i32()]
    return out


def subtitle_cues(uexp: Path):
    """[(key, english)] in file order: each text paired with the key before it."""
    cues, key = [], None
    for _, s in read_fstrings(uexp.read_bytes()):
        if KEY_RE.match(s):
            key = s
        elif len(s) > 1 and key:
            cues.append((key, s))
            key = None
    return cues


def main(subs_dir: Path, loc_dir: Path, out_json: Path, culture: str):
    tgt = read_locres(loc_dir / culture / "Game.locres")
    en = read_locres(loc_dir / "en" / "Game.locres")
    by_key_tgt = {k: v for (ns, k), v in tgt.items()}
    by_key_en = {k: v for (ns, k), v in en.items()}
    print(f"{culture}: {len(tgt)} strings, en: {len(en)} strings")

    rows, missing = [], []
    for uexp in sorted(subs_dir.rglob("Subt_*.uexp")):
        asset = uexp.relative_to(subs_dir).with_suffix("").as_posix()
        cues = subtitle_cues(uexp)
        parts = []
        for key, src in cues:
            t = by_key_tgt.get(key)
            if t is None:
                missing.append((asset, key, src))
            parts.append({"key": key, "en": by_key_en.get(key, src), "tr": t})
        rows.append({
            "asset": asset,
            "cues": parts,
            "en": " ".join(p["en"] for p in parts),
            culture: " ".join(p["tr"] or "" for p in parts).strip(),
        })
    out_json.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"assets: {len(rows)}, cues: {sum(len(r['cues']) for r in rows)}, missing in {culture}: {len(missing)}")
    for m in missing:
        print("  MISSING", m)
    for r in rows:
        print(f"{r['asset'].split('/')[-1]:34} | {r[culture]}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4] if len(sys.argv) > 4 else "ru")
