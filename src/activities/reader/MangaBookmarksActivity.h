#pragma once
#include <MangaPanel.h>

#include <string>
#include <vector>

#include "../../BookmarkEntry.h"
#include "activities/UiListActivity.h"
#include "components/OptionPopup.h"

// Page-based bookmarks return a zero-based page index, not a spine/xpath.
class MangaBookmarksActivity final : public UiListActivity {
  std::string bookPath;
  std::vector<manga::TocEntry> tocEntries;
  // The page reader stays on the activity stack while this list is open.
  std::vector<BookmarkEntry>& bookmarks;
  OptionPopup confirmPopup;
  bool firstPaint_ = true;
  char rowSubtitle[256]{};

  int listCount() const override { return static_cast<int>(bookmarks.size()); }
  void buildScreen(UiScreen& screen) override;
  void drawChrome() override;
  void activateIndex(int index) override;
  void onRowLongPress(int index) override;
  bool handleCustomInput() override;
  bool handleButtons() override;
  void onBackButton() override { finishCancelled(); }

  static void provideRow(void* ctx, uint16_t index, freeink::ui::ListItem& item);
  void showDeleteConfirmation(int index);
  void deleteBookmark(int index);

 public:
  explicit MangaBookmarksActivity(GfxRenderer& renderer, MappedInputManager& mappedInput, std::string bookPath,
                                  std::vector<manga::TocEntry> tocEntries, std::vector<BookmarkEntry>& bookmarks)
      : UiListActivity("MangaBookmarks", renderer, mappedInput, /*wantsTouchLongPress=*/true),
        bookPath(std::move(bookPath)),
        tocEntries(std::move(tocEntries)),
        bookmarks(bookmarks) {}
  void onEnter() override;
  void render(RenderLock&&) override;
};
