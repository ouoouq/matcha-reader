#include "MangaBookmarksActivity.h"

#include <GfxRenderer.h>
#include <I18n.h>
#include <Logging.h>
#include <Utf8.h>

#include <algorithm>
#include <cstdio>
#include <cstring>

#include "MappedInputManager.h"
#include "components/UITheme.h"
#include "components/UiAppHelpers.h"
#include "fontIds.h"
#include "util/BookmarkFile.h"

namespace fui = freeink::ui;

namespace {
constexpr int ENTER_DELETE_MODE_MS = 700;
}  // namespace

void MangaBookmarksActivity::onEnter() {
  LOG_DBG("MNG", "Showing %d bookmarks for book: %s", listCount(), bookPath.c_str());
  UiListActivity::onEnter();
}

void MangaBookmarksActivity::activateIndex(const int index) {
  if (confirmPopup.isActive() || index < 0 || index >= listCount()) return;
  app.clearTapFlash();
  setResult(PageResult{bookmarks[index].computedChapterProgress});
  finish();
}

void MangaBookmarksActivity::onRowLongPress(const int index) { showDeleteConfirmation(index); }

bool MangaBookmarksActivity::handleCustomInput() {
  return confirmPopup.handleInput(mappedInput, [this] { requestUpdate(); });
}

bool MangaBookmarksActivity::handleButtons() {
  if (mappedInput.wasLongPressed(MappedInputManager::Button::Confirm, ENTER_DELETE_MODE_MS)) {
    showDeleteConfirmation(nav.selected);
    return true;
  }
  return UiListActivity::handleButtons();
}

void MangaBookmarksActivity::showDeleteConfirmation(const int index) {
  if (confirmPopup.isActive() || index < 0 || index >= listCount()) return;
  app.clearTapFlash();
  nav.selected = index;
  const char* options[] = {tr(STR_CANCEL), tr(STR_DELETE)};
  const auto& bookmark = bookmarks[index];
  const char* label = bookmark.name.empty() ? bookmark.summary.c_str() : bookmark.name.c_str();
  confirmPopup.show(tr(STR_CONFIRM_DELETE_BOOKMARK), label, options, 2, 0, [this, index](int choice) {
    if (choice == 1) deleteBookmark(index);
    requestUpdate();
  });
  requestUpdate();
}

void MangaBookmarksActivity::deleteBookmark(const int index) {
  if (index < 0 || index >= listCount()) return;
  RenderLock lock(*this);
  closeRouting();  // The published row indices are stale until the next frame.
  BookmarkEntry removed = std::move(bookmarks[index]);
  bookmarks.erase(bookmarks.begin() + index);
  if (!BookmarkFile::save(bookPath, bookmarks)) {
    LOG_ERR("MNG", "Failed to save bookmarks after delete");
    bookmarks.insert(bookmarks.begin() + index, std::move(removed));
    const char* options[] = {tr(STR_OK_BUTTON)};
    confirmPopup.show(tr(STR_MINING_SAVE_FAILED), options, 1, 0, [](int) {});
    return;
  }
  if (bookmarks.empty()) {
    finishCancelled();
    return;
  }
  nav.selected = std::min(index, listCount() - 1);
  nav.follow(listCount());
}

void MangaBookmarksActivity::provideRow(void* ctx, const uint16_t index, fui::ListItem& item) {
  auto* self = static_cast<MangaBookmarksActivity*>(ctx);
  if (index >= self->bookmarks.size()) return;
  const auto& bookmark = self->bookmarks[index];
  const char* chapterTitle = tr(STR_UNNAMED);
  for (const auto& entry : self->tocEntries) {
    if (entry.pageIndex > bookmark.computedChapterProgress) break;
    chapterTitle = entry.title.c_str();
  }
  snprintf(self->rowSubtitle, sizeof(self->rowSubtitle), "%u/%u%s%s",
           static_cast<unsigned>(bookmark.computedChapterProgress) + 1,
           static_cast<unsigned>(bookmark.computedChapterPageCount), self->tocEntries.empty() ? "" : " - ",
           self->tocEntries.empty() ? "" : chapterTitle);
  self->rowSubtitle[utf8SafeTruncateBuffer(self->rowSubtitle, static_cast<int>(strlen(self->rowSubtitle)))] = '\0';
  item.label = bookmark.name.empty() ? bookmark.summary.c_str() : bookmark.name.c_str();
  item.subtitle = self->rowSubtitle;
  item.icon = listIconFor(UIIcon::Bookmark, 32);
  item.actionValue = static_cast<int16_t>(index);
}

void MangaBookmarksActivity::buildScreen(UiScreen& screen) {
  const auto& metrics = UITheme::getInstance().getMetrics();
  const Rect safe = UITheme::getInstance().getScreenSafeArea(renderer, true, false);
  screen.setContentMarginFromScreen(fui::Insets{
      static_cast<int16_t>(safe.y + metrics.topPadding + metrics.headerHeight),
      static_cast<int16_t>(renderer.getScreenWidth() - (safe.x + safe.width)),
      static_cast<int16_t>(renderer.getScreenHeight() - (safe.y + safe.height)), static_cast<int16_t>(safe.x)});
  screen.spacer(static_cast<int16_t>(UITheme::gapBelowHeader()));

  if (bookmarks.empty()) {
    screen.centeredText(tr(STR_NO_BOOKMARKS), screen.theme().bodyText);
    return;
  }

  const int helpLineHeight = renderer.getLineHeight(SMALL_FONT_ID);
  const fui::Rect band = screen.takeBottom(static_cast<int16_t>(helpLineHeight + metrics.verticalSpacing));
  GUI.drawHelpText(renderer, Rect{band.x, band.y + metrics.verticalSpacing, band.width, helpLineHeight},
                   mappedInput.hasTouch() ? tr(STR_HOLD_BOOKMARK_TO_DELETE) : tr(STR_HOLD_OPEN_TO_DELETE));

  fui::ListProps props;
  props.rowProvider = &MangaBookmarksActivity::provideRow;
  props.rowProviderCtx = this;
  props.count = static_cast<uint16_t>(listCount());
  props.action = ACTION_ROW;
  props.inputMask = fui::InputTouch | fui::InputLongPress;
  syncListViewport(screen, props);
  screen.list(props);
}

void MangaBookmarksActivity::drawChrome() {
  GUI.drawHeader(renderer, UITheme::getInstance().getHeaderRect(renderer, true, false), tr(STR_BOOKMARKS));
}

void MangaBookmarksActivity::render(RenderLock&&) {
  renderer.clearScreen();
  drawChrome();
  renderUi();
  if (confirmPopup.processRender(renderer, mappedInput)) return;
  drawFooter();

  // The underlying image page can leave gray charge, so scrub the first paint.
  const bool scrub = firstPaint_;
  firstPaint_ = false;
  renderer.displayBuffer(scrub ? HalDisplay::HALF_REFRESH : HalDisplay::FAST_REFRESH);
}
