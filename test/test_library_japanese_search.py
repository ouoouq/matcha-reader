"""Host regression for the text path used by both Library screens."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LibrarySearch(unittest.TestCase):
    def test_romaji_kana_and_partial_matches(self):
        source = r'''
#include "LibraryText.h"
#include <cassert>
using library::fold;
using library::matchesQuery;
using library::romajiToKana;
int main() {
  assert(romajiToKana("neko") == "ねこ");
  assert(romajiToKana("gakkou") == "がっこう");
  assert(romajiToKana("matcha") == "まっちゃ");
  assert(romajiToKana("hon") == "ほん");
  assert(romajiToKana("konnichiha") == "こんにちは");
  assert(romajiToKana("shin'ya") == "しんや");
  assert(romajiToKana("カナ 123") == "カナ 123");
  assert(romajiToKana("ko-hi-") == "こーひー");
  assert(fold("カタカナ") == fold("かたかな"));
  assert(fold("ガッコウ") == fold("がっこう"));
  assert(fold("ｶﾞｯｺｳ") == fold("がっこう"));
  assert(fold("が") == fold("が"));
  assert(fold("ＡＢＣ１２３") == "abc123");
  assert(matchesQuery(fold("吾輩はネコである"), fold(romajiToKana("neko"))));
  assert(matchesQuery(fold("夏目漱石"), fold("漱石")));
  assert(matchesQuery(fold("Alice Hunter"), fold("hunter")));
  assert(!matchesQuery(fold("Wuthering Heights"), fold("eights")));
  assert(!matchesQuery(fold("ねこ"), fold("いぬ")));
  assert(library::compareBookText("あさ", "カナ") < 0);
  assert(library::compareBookText("カナ", "かな") == 0);
  assert(library::compareBookText("ABC", "abc") == 0);
}
'''
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            cpp = work / "search.cpp"
            binary = work / "search"
            cpp.write_text(source, encoding="utf-8")
            subprocess.run([
                "g++", "-std=c++17", "-Wall", "-Wextra",
                "-I", str(ROOT / "lib/LibraryIndex"),
                "-I", str(ROOT / "lib/Utf8"),
                str(cpp), str(ROOT / "lib/LibraryIndex/LibraryText.cpp"),
                str(ROOT / "lib/Utf8/Utf8.cpp"), "-o", str(binary),
            ], check=True)
            subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    unittest.main()
