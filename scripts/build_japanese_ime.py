#!/usr/bin/env python3
"""Build SD lookup tables from JMdict-simplified and JMnedict-simplified JSON."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import sqlite3
import struct
import tempfile
import unicodedata
import zipfile

WIDTH = 48
MAX_VALUES = 8
HEADER = struct.Struct("<4sIQ")
ENTRY = struct.Struct("<48sIH")


def kana(text):
    text = unicodedata.normalize("NFKC", text)
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


def key(text):
    b = text.encode("utf-8")
    return b if 0 < len(b) < WIDTH and not any(c in b for c in (b"\0", b"\n", b"\r")) else None


def load(path):
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            names = [f for f in archive.namelist() if f.endswith(".json")]
            if len(names) != 1:
                raise ValueError(f"Expected one JSON file in {path}")
            with archive.open(names[0]) as stream:
                return json.load(stream)
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def pairs(source, names):
    for word in source["words"]:
        for written in word.get("kanji", []):
            surface = written["text"]
            k = key(surface)
            if not k:
                continue
            for reading in word.get("kana", []):
                allowed = reading.get("appliesToKanji", ["*"])
                if "*" not in allowed and surface not in allowed:
                    continue
                r = key(kana(reading["text"]))
                if not r or r == k:
                    continue
                common = written.get("common") or reading.get("common")
                # Prefer common words, then names, then uncommon words.
                priority = 0 if common and not names else 1 if names else 2
                yield k, r, priority


def write_table(db, path, reverse, generation):
    a, b = ("kana", "written") if reverse else ("written", "kana")
    query = f"SELECT {a},{b} FROM pairs ORDER BY {a},priority,{b}"
    with tempfile.TemporaryFile() as payload, path.open("wb") as f:
        f.write(HEADER.pack(b"JPD1", 0, generation))
        count = 0
        for k, rows in itertools.groupby(db.execute(query), lambda row: row[0]):
            values = list(itertools.islice(rows, MAX_VALUES))
            data = b"".join(row[1] + b"\n" for row in values)
            f.write(ENTRY.pack(k, payload.tell(), len(data)))
            payload.write(data)
            count += 1
        if not count:
            raise ValueError("Empty dictionary")
        f.seek(0)
        f.write(HEADER.pack(b"JPD1", count, generation))
        f.seek(0, 2)
        payload.seek(0)
        import shutil
        shutil.copyfileobj(payload, f)
    print(f"{path}: {count:,} keys, {path.stat().st_size:,} bytes")


def build(jmdict, jmnedict, out, tag):
    out.mkdir(parents=True, exist_ok=True)
    generation = int.from_bytes(hashlib.sha256(("JPD1:" + tag).encode()).digest()[:8], "little") or 1
    with tempfile.TemporaryDirectory() as temp:
        with sqlite3.connect(Path(temp) / "pairs.db") as db:
            db.execute("CREATE TABLE pairs (written BLOB, kana BLOB, priority INTEGER, "
                       "PRIMARY KEY(written,kana)) WITHOUT ROWID")
            for path, names in ((jmdict, False), (jmnedict, True)):
                db.executemany("INSERT INTO pairs VALUES(?,?,?) ON CONFLICT(written,kana) "
                               "DO UPDATE SET priority=min(priority,excluded.priority)", pairs(load(path), names))
                db.commit()
            write_table(db, out / "ime-kana.bin", True, generation)
            write_table(db, out / "ime-reading.bin", False, generation)
    (out / "README.txt").write_text(
        "Japanese search and conversion dictionary for Matcha Reader (JPD1)\n"
        "Source: JMdict and JMnedict, Electronic Dictionary Research and Development Group (EDRDG).\n"
        "https://www.edrdg.org/\n"
        "License: Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0).\n"
        "https://creativecommons.org/licenses/by-sa/4.0/\n"
        "https://www.edrdg.org/edrdg/licence.html\n"
        "JSON distribution: https://github.com/scriptin/jmdict-simplified\n"
        f"Source release: {tag}\n"
        "Modified: extracted written forms and readings, normalized kana, bounded candidates, binary indexing.\n"
        "Copy the whole dictionaries/jp directory to the SD card.\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--jmdict", type=Path, required=True)
    p.add_argument("--jmnedict", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--tag", required=True)
    args = p.parse_args()
    build(args.jmdict, args.jmnedict, args.out, args.tag)
