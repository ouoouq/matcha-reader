#include "ReadingPreparationActivity.h"

#include <I18n.h>
#include <Memory.h>

#include <cstdio>

#include "components/UITheme.h"
#include "fontIds.h"

void ReadingPreparationActivity::onEnter() {
  RenderLock lock(*this);
  Activity::onEnter();
  session = makeUniqueNoThrow<library::JapaneseReading>();
  requestUpdate(true);
}

void ReadingPreparationActivity::onExit() {
  session.reset();
  Activity::onExit();
}

void ReadingPreparationActivity::loop() {
  int x = 0, y = 0;
  if (mappedInput.wasReleased(MappedInputManager::Button::Back) || mappedInput.wasScreenTapped(x, y)) {
    finishCancelled();
    return;
  }
  if (!session || !session->dictionaryAvailable()) return;
  const size_t pos = done.load();
  if (pos >= count) {
    finish();
    return;
  }
  // At most one bounded field per input loop; no render mutex held during dictionary work.
  if (!authorNext) {
    title.clear();
    author.clear();
    if (!getBook(pos, hash, title, author)) {
      done = pos + 1;
    } else {
      session->reading(hash, library::ReadingField::Title, title, true);
      authorNext = true;
    }
  } else {
    session->reading(hash, library::ReadingField::Author, author, true);
    authorNext = false;
    done = pos + 1;
  }
  if (millis() - lastUpdate >= 1000 || done == count) {
    lastUpdate = millis();
    requestUpdate();
  }
}

void ReadingPreparationActivity::render(RenderLock&&) {
  renderer.clearScreen();
  const auto& metrics = UITheme::getInstance().getMetrics();
  GUI.drawHeader(renderer, Rect{0, metrics.topPadding, renderer.getScreenWidth(), metrics.headerHeight},
                 tr(STR_JAPANESE_PREPARE));
  const int middle = renderer.getScreenHeight() / 2;
  if (!session || !session->dictionaryAvailable()) {
    renderer.drawCenteredText(UI_10_FONT_ID, middle, tr(STR_JAPANESE_DICT_MISSING));
  } else {
    char progress[40];
    snprintf(progress, sizeof(progress), "%u / %u", static_cast<unsigned>(done.load()), static_cast<unsigned>(count));
    renderer.drawCenteredText(UI_12_FONT_ID, middle, progress);
  }
  renderer.drawCenteredText(SMALL_FONT_ID, middle + 2 * renderer.getLineHeight(UI_12_FONT_ID),
                            tr(STR_JAPANESE_PREPARE_CANCEL));
  renderer.displayBuffer();
}
