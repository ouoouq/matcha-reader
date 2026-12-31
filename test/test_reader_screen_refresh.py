"""Host regression: one cleaning refresh per full-screen reader UI on PICCO."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
READER = ROOT / "src/activities/reader"

# Check actual display call sites as well as the policy. Lists using UiListActivity
# pass the cleaning mode to the next base display, rather than refreshing twice.
for name, flag, scrub in (
    ("EpubReaderMenuActivity", "firstPaint_", "scrubOnEnter_"),
    ("EpubReaderBookmarksActivity", "firstPaint_", "scrubOnEnter_"),
    ("EpubReaderPercentSelectionActivity", "firstPaint_", "scrubOnEnter_"),
    ("MangaBookmarksActivity", "firstPaint_", "/*scrubOnEnter=*/true"),
):
    source = (READER / (name + ".cpp")).read_text()
    assert f"renderer.displayBuffer(readerScreenRefresh::takeMode({flag}, {scrub}));" in source

for name, flag in (("ChapterListActivity", "firstPaint_"), ("EpubReaderClippingListActivity", "initialListRender")):
    source = (READER / (name + ".cpp")).read_text()
    code = source.split(f"void {name}::render(", 1)[1]
    assert f"readerScreenRefresh::takeMode({flag}, /*scrubOnEnter=*/false)" in code
    assert code.index("renderer.promoteNextRefresh(mode)") < code.index("UiListActivity::render(std::move(lock))")

with tempfile.TemporaryDirectory() as directory:
    tmp = Path(directory)
    (tmp / "BoardConfig.h").write_text(
        "#pragma once\nnamespace BoardConfig { inline bool picco = false; inline bool isPicco() { return picco; } }\n"
    )
    (tmp / "HalDisplay.h").write_text(
        "#pragma once\nstruct HalDisplay { enum RefreshMode { FULL_REFRESH, HALF_REFRESH, FAST_REFRESH }; };\n"
    )
    (tmp / "check.cpp").write_text(r'''
#include <cassert>
#include <initializer_list>
#include "ReaderScreenRefresh.h"

int main() {
  for (bool picco : {false, true}) {
    BoardConfig::picco = picco;
    for (bool scrub : {false, true}) {
      bool firstPaint = true;
      const auto initial = readerScreenRefresh::takeMode(firstPaint, scrub);
      assert(initial == (picco ? HalDisplay::FULL_REFRESH : scrub ? HalDisplay::HALF_REFRESH : HalDisplay::FAST_REFRESH));
      assert(!firstPaint);
      for (int i = 0; i < 20; ++i) {
        assert(readerScreenRefresh::takeMode(firstPaint, scrub) == HalDisplay::FAST_REFRESH);
      }
    }
  }
}
''')
    exe = tmp / "check"
    subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(tmp), "-I", str(READER),
                    str(tmp / "check.cpp"), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)

print("Reader screen refresh policy: PICCO full once, other boards unchanged")
