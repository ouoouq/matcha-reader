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

# Compile the actual shared end-of-book render path with minimal host doubles.
# EPUB/TXT, XTC and manga all reach this path.
for name, tag in (("EpubReaderActivity", "ERS"), ("XtcReaderActivity", "XTC"), ("MangaReaderActivity", "MRA")):
    assert f'renderEndOfBook("{tag}")' in (READER / (name + ".cpp")).read_text()

reader = (READER / "ReaderActivity.cpp").read_text()
end_of_book = "bool ReaderActivity::renderEndOfBook(" + reader.split(
    "bool ReaderActivity::renderEndOfBook(", 1
)[1].split("\nbool ReaderActivity::handleForcedRefresh(", 1)[0]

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

    (tmp / "end_of_book.cpp").write_text(r'''
#include <atomic>
#include <cassert>
#include <initializer_list>
#include <memory>
#include <string>
#include "ReaderScreenRefresh.h"

#define LOG_ERR(tag, ...) (void)(tag)
constexpr int UI_12_FONT_ID = 12;
constexpr int STR_END_OF_BOOK = 0;
const char* tr(int) { return "end of book"; }
struct EpdFontFamily { enum Style { BOLD }; };
struct GfxRenderer {
  int clears = 0, displays = 0, fallbackDraws = 0;
  HalDisplay::RefreshMode mode = HalDisplay::FAST_REFRESH;
  void clearScreen() { ++clears; }
  void displayBuffer(HalDisplay::RefreshMode m = HalDisplay::FAST_REFRESH) {
    ++displays; mode = m;
  }
  int getScreenHeight() const { return 800; }
  void drawCenteredText(int, int, const char*, bool, EpdFontFamily::Style) { ++fallbackDraws; }
};
struct EndOfBookOptions {
  explicit EndOfBookOptions(GfxRenderer&) {}
  bool loaded = false, repaint = false;
  int renders = 0;
  bool repaintSelection(GfxRenderer&) { return repaint; }
  bool menuActive() const { return loaded; }
  void loadOnce(const std::string&, const std::string&, const char*, std::string (*)(void*, int), void*) { loaded = true; }
  void render(GfxRenderer&, int) { ++renders; }
};
bool allocationFails = false;
template<class T> std::unique_ptr<T> makeUniqueNoThrow(GfxRenderer& renderer) {
  if (allocationFails) return nullptr;
  return std::make_unique<T>(renderer);
}
namespace ReaderUtils {
void flushReadingStats(int, bool, const char*, const char*, bool) {}
}
struct ReaderActivity {
  bool atEnd = true;
  std::unique_ptr<EndOfBookOptions> endOfBookOptions;
  std::atomic<bool> endOfBookOptionsReady{false};
  GfxRenderer renderer;
  std::string bookPath = "book";
  int readingSessionStartMs = 0, mappedInput = 0, rendered = 0;
  bool isAtEndOfBook() const { return atEnd; }
  std::string getBookTitle() const { return "book"; }
  const char* getBookLanguage() const { return "ja"; }
  std::string prepareEndOfBookCover(int) { return ""; }
  void markPageRendered() { ++rendered; }
  bool renderEndOfBook(const char*);
};
''' + end_of_book + r'''
int main() {
  for (bool picco : {false, true}) {
    BoardConfig::picco = picco;
    const auto fullMode = picco ? HalDisplay::FULL_REFRESH : HalDisplay::FAST_REFRESH;
    ReaderActivity reader;
    reader.atEnd = false;
    assert(!reader.renderEndOfBook("TEST"));
    assert(reader.renderer.displays == 0);
    reader.atEnd = true;
    assert(reader.renderEndOfBook("TEST"));
    assert(reader.renderer.displays == 1 && reader.renderer.clears == 1);
    assert(reader.renderer.mode == fullMode && reader.rendered == 1);
    assert(reader.endOfBookOptions->renders == 1 && reader.endOfBookOptionsReady.load());
    reader.endOfBookOptions->repaint = true;
    assert(reader.renderEndOfBook("TEST"));
    assert(reader.renderer.displays == 2 && reader.renderer.clears == 1);
    assert(reader.renderer.mode == HalDisplay::FAST_REFRESH && reader.rendered == 1);
    reader.endOfBookOptions->repaint = false;
    assert(reader.renderEndOfBook("TEST"));
    assert(reader.renderer.displays == 3 && reader.renderer.clears == 2);
    assert(reader.renderer.mode == fullMode && reader.rendered == 2);
    // Re-entry also cleans the panel, including the low-memory text fallback.
    ReaderActivity fallback;
    allocationFails = true;
    assert(fallback.renderEndOfBook("TEST"));
    assert(fallback.renderer.displays == 1 && fallback.renderer.clears == 1);
    assert(fallback.renderer.mode == fullMode && fallback.renderer.fallbackDraws == 1);
    assert(!fallback.endOfBookOptions && !fallback.endOfBookOptionsReady.load());
    allocationFails = false;
  }
}
''')
    eob_exe = tmp / "end_of_book"
    subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(tmp), "-I", str(READER),
                    str(tmp / "end_of_book.cpp"), "-o", str(eob_exe)], check=True)
    subprocess.run([str(eob_exe)], check=True)

print("Reader screen refresh policy: PICCO entry and full end-of-book renders clean, selection and other boards unchanged")
