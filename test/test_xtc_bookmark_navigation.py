"""Host regression checks for paged bookmarks and XTC Jump Back.

Compile the affected production method bodies against small stand-ins for
storage, rendering and the activity stack. Real touch classification, drawing,
the full ESP32 build and SD-card persistence still need device verification.
"""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
READER = ROOT / "src/activities/reader"


def between(filename, start, end):
    text = (READER / filename).read_text()
    return start + text.split(start, 1)[1].split(end, 1)[0]


list_methods = between(
    "MangaBookmarksActivity.cpp", "void MangaBookmarksActivity::activateIndex", "bool MangaBookmarksActivity::handleCustomInput"
) + between(
    "MangaBookmarksActivity.cpp", "void MangaBookmarksActivity::showDeleteConfirmation", "void MangaBookmarksActivity::provideRow"
)
jump_method = between("XtcReaderActivity.cpp", "void XtcReaderActivity::goToPage", "void XtcReaderActivity::launchMenu")
paged_case = between(
    "PagedReaderActivity.cpp", "    case MenuAction::BOOKMARKS:", "    case MenuAction::SCREENSHOT:"
)
menu = (READER / "EpubReaderMenuActivity.cpp").read_text()
compact_menu = menu.split("  if (imageReaderMinimal) {", 1)[1].split("\n\n  items.push_back", 1)[0]
compact_menu = "  if (imageReaderMinimal) {" + compact_menu
xtc_case = between(
    "XtcReaderActivity.cpp", "    case EpubReaderMenuActivity::MenuAction::JUMP_BACK:", "    case EpubReaderMenuActivity::MenuAction::DELETE_CACHE:"
)

harness = r"""
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <functional>
#include <memory>
#include <optional>
#include <string>
#include <variant>
#include <vector>
#include "src/BookmarkEntry.h"
#include "src/activities/ActivityResult.h"
#define tr(x) #x
#define LOG_ERR(...) ((void)0)
struct RenderLock { template <class T> explicit RenderLock(T&) {} };
struct BookmarkFile {
  static inline bool saveSucceeds = true;
  static inline std::vector<BookmarkEntry> saved;
  static bool save(const std::string&, const std::vector<BookmarkEntry>& items) {
    if (!saveSucceeds) return false;
    saved = items;
    return true;
  }
};
struct OptionPopup {
  bool active = false;
  int defaultChoice = -1;
  std::string title;
  std::function<void(int)> callback;
  bool isActive() const { return active; }
  void show(const char* caption, const char* const*, int, int initial, std::function<void(int)> cb) {
    active = true; defaultChoice = initial; title = caption; callback = std::move(cb);
  }
  void show(const char* caption, const char*, const char* const* labels, int count, int initial,
            std::function<void(int)> cb) { show(caption, labels, count, initial, std::move(cb)); }
  void choose(int choice) { active = false; auto cb = std::move(callback); cb(choice); }
};
struct MangaBookmarksActivity {
  explicit MangaBookmarksActivity(std::vector<BookmarkEntry>& entries) : bookmarks(entries) {}
  MangaBookmarksActivity(int, int, std::string, int, std::vector<BookmarkEntry>& entries) : bookmarks(entries) {}
  std::string bookPath = "book.xtc";
  std::vector<BookmarkEntry>& bookmarks;
  OptionPopup confirmPopup;
  struct { void clearTapFlash() {} } app;
  struct { int selected = 0; void follow(int) {} } nav;
  bool finished = false, routingClosed = false;
  ActivityResult result;
  int listCount() const { return static_cast<int>(bookmarks.size()); }
  void setResult(ActivityResult r) { result = std::move(r); }
  void finish() { finished = true; }
  void finishCancelled() { result.isCancelled = true; finish(); }
  void requestUpdate() {}
  void closeRouting() { routingClosed = true; }
  void activateIndex(int);
  void onRowLongPress(int);
  void showDeleteConfirmation(int);
  void deleteBookmark(int);
};
template <class T, class... A> std::unique_ptr<T> makeUniqueNoThrow(A&&... args) {
  return std::make_unique<T>(std::forward<A>(args)...);
}
struct EpubReaderMenuActivity {
  enum class MenuAction { SELECT_CHAPTER, JUMP_BACK, GO_TO_PERCENT, TOGGLE_BOOKMARK,
    BOOKMARKS, SCREENSHOT, SYNC, DELETE_CACHE };
};
using MenuAction = EpubReaderMenuActivity::MenuAction;
enum class StrId { STR_SELECT_CHAPTER, STR_JUMP_BACK, STR_GO_TO_PERCENT, STR_TOGGLE_BOOKMARK,
    STR_BOOKMARKS, STR_SCREENSHOT_BUTTON, STR_SYNC_PROGRESS, STR_DELETE_CACHE };
struct MenuItem { MenuAction action; StrId labelId; };
struct PagedReaderActivity {
  uint32_t currentPage = 0, total = 200;
  int renderer = 0, mappedInput = 0;
  std::vector<BookmarkEntry> cachedBookmarks;
  ActivityResultHandler childResult;
  std::unique_ptr<MangaBookmarksActivity> child;
  bool bookmarkFlag = false;
  virtual void goToPage(uint32_t page) { currentPage = page; }
  uint32_t pageCount() const { return total; }
  bool hasBook() const { return total != 0; }
  std::string positionKey() const { return "book.xtc"; }
  int chapters() const { return 0; }
  void updateBookmarkFlag() {
    bookmarkFlag = std::any_of(cachedBookmarks.begin(), cachedBookmarks.end(), [this](const BookmarkEntry& b) {
      return b.computedChapterProgress == currentPage;
    });
  }
  void startActivityForResult(std::unique_ptr<MangaBookmarksActivity> activity, ActivityResultHandler handler) {
    child = std::move(activity);
    childResult = std::move(handler);
  }
  void requestUpdate() {}
  bool openBookmarks(MenuAction action) {
    switch (action) {
""" + paged_case + r"""
      default: return false;
    }
  }
};
struct XtcReaderActivity : PagedReaderActivity {
  std::optional<uint32_t> jumpOrigin;
  void goToPage(uint32_t) override;
  void selectedMenu(MenuAction action) {
    switch (action) {
""" + xtc_case + r"""
      default: return;
    }
  }
};
""" + list_methods + jump_method + r"""
std::vector<MenuItem> menu(bool hasFootnotes, bool hasBookmarks, bool hasJumpBack) {
  bool imageReaderMinimal = true;
  std::vector<MenuItem> items;
""" + compact_menu + r"""
  return items;
}
BookmarkEntry bookmark(uint16_t page) {
  BookmarkEntry b;
  b.computedChapterProgress = page;
  b.computedChapterPageCount = 200;
  return b;
}
int main() {
  std::vector<BookmarkEntry> entries = {bookmark(0), bookmark(125), bookmark(199)};
  MangaBookmarksActivity list(entries);
  list.activateIndex(1);
  assert(list.finished && std::get<PageResult>(list.result.data).page == 125);
  list.finished = false;
  list.onRowLongPress(0);
  assert(list.confirmPopup.isActive() && list.confirmPopup.defaultChoice == 0);
  list.activateIndex(2); // modal owns input
  assert(!list.finished);
  list.confirmPopup.choose(0);
  assert(list.bookmarks.size() == 3 && !list.finished);
  list.onRowLongPress(1);
  BookmarkFile::saveSucceeds = false;
  list.confirmPopup.choose(1);
  assert(list.bookmarks.size() == 3 && list.bookmarks[1].computedChapterProgress == 125);
  assert(list.confirmPopup.isActive());
  list.confirmPopup.choose(0);
  BookmarkFile::saveSucceeds = true;
  list.onRowLongPress(2);
  list.confirmPopup.choose(1);
  assert(list.routingClosed && list.bookmarks.size() == 2 && list.nav.selected == 1);
  assert(BookmarkFile::saved.size() == 2);
  list.onRowLongPress(1);
  list.confirmPopup.choose(1);
  assert(list.bookmarks.size() == 1 && list.nav.selected == 0);
  list.onRowLongPress(0);
  list.confirmPopup.choose(1);
  assert(list.finished && list.result.isCancelled && BookmarkFile::saved.empty());

  XtcReaderActivity reader;
  reader.currentPage = 20;
  reader.cachedBookmarks = {bookmark(20), bookmark(125)};
  BookmarkFile::saved = reader.cachedBookmarks;
  reader.updateBookmarkFlag();
  assert(reader.bookmarkFlag);
  assert(reader.openBookmarks(MenuAction::BOOKMARKS));
  reader.child->onRowLongPress(0);
  reader.child->confirmPopup.choose(1);
  ActivityResult cancelled;
  cancelled.isCancelled = true;
  reader.childResult(cancelled);
  assert(reader.cachedBookmarks.size() == 1 && reader.currentPage == 20 && !reader.jumpOrigin && !reader.bookmarkFlag);
  assert(BookmarkFile::saved.size() == 1 && BookmarkFile::saved[0].computedChapterProgress == 125);
  reader.openBookmarks(MenuAction::BOOKMARKS);
  reader.childResult(PageResult{125});
  assert(reader.currentPage == 125 && reader.jumpOrigin == 20);
  reader.currentPage++; // ordinary page turn retains the origin
  reader.selectedMenu(MenuAction::JUMP_BACK);
  assert(reader.currentPage == 20 && reader.jumpOrigin == 126);
  reader.selectedMenu(MenuAction::JUMP_BACK);
  assert(reader.currentPage == 126 && reader.jumpOrigin == 20);
  reader.openBookmarks(MenuAction::BOOKMARKS);
  reader.childResult(PageResult{200}); // invalid page rejected
  reader.childResult(PageResult{126}); // same page leaves origin untouched
  assert(reader.currentPage == 126 && reader.jumpOrigin == 20);
  reader.openBookmarks(MenuAction::BOOKMARKS);
  reader.childResult(PageResult{0});
  assert(reader.currentPage == 0 && reader.jumpOrigin == 126);
  for (bool hasChapters : {false, true}) {
    for (bool hasBookmarks : {false, true}) {
      for (bool hasOrigin : {false, true}) {
        auto items = menu(hasChapters, hasBookmarks, hasOrigin);
        auto has = [&items](MenuAction action) {
          return std::any_of(items.begin(), items.end(), [action](const MenuItem& row) {return row.action == action;});
        };
        assert(has(MenuAction::JUMP_BACK) == hasOrigin);
        assert(has(MenuAction::SELECT_CHAPTER) == hasChapters);
        assert(has(MenuAction::BOOKMARKS) == hasBookmarks);
      }
    }
  }
}
"""

with tempfile.TemporaryDirectory() as directory:
    cpp = Path(directory) / "xtc_bookmarks.cpp"
    executable = Path(directory) / "xtc_bookmarks"
    cpp.write_text(harness)
    subprocess.run(["c++", "-std=c++20", "-Wall", "-Wextra", "-pedantic", "-I", str(ROOT),
                    str(cpp), "-o", str(executable)], check=True)
    subprocess.run([str(executable)], check=True)
print("XTC bookmark navigation, delete confirmation, save rollback and Jump Back checks passed")
