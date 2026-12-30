"""Round-trip the real dictionary generator, SD lookup, reading cache and overrides."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def word(written, reading, common=False, allowed=None):
    return {"kanji": [{"text": written, "common": common}],
            "kana": [{"text": reading, "common": common,
                      "appliesToKanji": allowed or ["*"]}]}


class JapaneseIme(unittest.TestCase):
    def test_dictionary_and_reading(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            dictionary = work / "jmdict.json"
            names = work / "jmnedict.json"
            dictionary.write_text(json.dumps({"words": [
                word("猫", "ねこ", True), word("根子", "ねこ"),
                word("吾輩", "わがはい", True), word("学校", "がっこう", True),
                word("不正", "ねこ", allowed=["別"]),
            ]}), encoding="utf-8")
            names.write_text(json.dumps({"words": [
                word("夏目", "なつめ"), word("漱石", "そうせき"),
            ]}), encoding="utf-8")
            out = work / "dictionaries/jp"
            subprocess.run([sys.executable, str(ROOT / "scripts/build_japanese_ime.py"),
                            "--jmdict", str(dictionary), "--jmnedict", str(names),
                            "--out", str(out), "--tag", "test-v1"], check=True)
            cpp = work / "ime.cpp"
            cpp.write_text(r'''
#include "JapaneseReading.h"
#include "LibraryText.h"
#include <cassert>
#include <cstring>
#include <fstream>
using namespace library;
int main() {
  auto candidates = kanjiCandidates("neko");
  assert(candidates.size() == 3 && candidates[0] == "猫" && candidates[1] == "根子" && candidates[2] == "ねこ");
  {
    JapaneseReading reading;
    assert(reading.available());
    assert(reading.reading(1, ReadingField::Title, "吾輩は猫である") == "吾輩は猫である");
    assert(reading.reading(1, ReadingField::Title, "吾輩は猫である", true) == "わがはいはねこである");
    assert(reading.reading(1, ReadingField::Author, "夏目漱石", true) == "なつめそうせき");
    assert(reading.reading(2, ReadingField::Title, "学校", true) == "がっこう");
    assert(reading.reading(2, ReadingField::Title, "学校.XTC") == "がっこう");
    assert(JapaneseReading::setManual(2, ReadingField::Title, "学校.xtc", "がくこう"));
    assert(matchesQuery(reading.reading(1, ReadingField::Title, "吾輩は猫である"), fold(romajiToKana("neko"))));
    assert(reading.reading(3, ReadingField::Title, "未登録", true) == "未登録");
    assert(JapaneseReading::setManual(1, ReadingField::Author, "夏目漱石", "なつめ そうせき"));
    assert(!JapaneseReading::setManual(1, ReadingField::Author, "夏目漱石", "漢字"));
  }
  {
    JapaneseReading reading;
    assert(reading.reading(1, ReadingField::Author, "夏目漱石") == "なつめ そうせき");
    assert(reading.reading(1, ReadingField::Author, "") == "");
    assert(reading.reading(2, ReadingField::Title, "学校") == "がくこう");
    assert(JapaneseReading::setManual(2, ReadingField::Title, "学校", ""));
    assert(reading.reading(2, ReadingField::Author, "夏目漱石", true) == "なつめそうせき");
    assert(JapaneseReading::setManual(1, ReadingField::Author, "夏目漱石", ""));
  }
  {
    JapaneseReading reading;
    assert(reading.reading(1, ReadingField::Author, "夏目漱石") == "なつめそうせき");
    char key[READING_KEY_BYTES];
    copyReadingKey(key, std::string(190, 'a') + "猫");
    assert(strlen(key) == 190);
  }
  // A truncated or corrupt dictionary must not produce candidates or hang.
  std::ofstream("dictionaries/jp/ime-kana.bin", std::ios::binary | std::ios::trunc) << "JPD1";
  candidates = kanjiCandidates("neko");
  assert(candidates.size() == 1 && candidates[0] == "ねこ");
  std::filesystem::remove("dictionaries/jp/ime-reading.bin");
  JapaneseReading reading;
  assert(reading.reading(2, ReadingField::Title, "学校") == "学校");
}
''', encoding="utf-8")
            exe = work / "ime"
            subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra",
                            "-I", str(ROOT / "test/japanese_ime/stubs"),
                            "-I", str(ROOT / "lib/LibraryIndex"),
                            "-I", str(ROOT / "lib/Utf8"), str(cpp),
                            str(ROOT / "lib/LibraryIndex/JapaneseReading.cpp"),
                            str(ROOT / "lib/LibraryIndex/LibraryText.cpp"),
                            str(ROOT / "lib/Utf8/Utf8.cpp"), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], cwd=work, check=True)


if __name__ == "__main__":
    unittest.main()
