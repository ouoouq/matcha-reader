#pragma once

#include <JapaneseReading.h>

#include <atomic>
#include <functional>
#include <memory>

#include "activities/Activity.h"

// The parent supplies one record at a time while suspended; no copy of the shelf.
class ReadingPreparationActivity : public Activity {
 public:
  using GetBook = std::function<bool(size_t, uint64_t&, std::string&, std::string&)>;
  ReadingPreparationActivity(GfxRenderer& renderer, MappedInputManager& input, size_t count, GetBook getBook)
      : Activity("ReadingPreparation", renderer, input), count(count), getBook(std::move(getBook)) {}
  void onEnter() override;
  void onExit() override;
  void loop() override;
  void render(RenderLock&&) override;
  bool preventAutoSleep() override { return true; }

 private:
  size_t count;
  GetBook getBook;
  std::unique_ptr<library::JapaneseReading> session;
  std::atomic<size_t> done{0};
  bool authorNext = false;
  uint64_t hash = 0;
  std::string title;
  std::string author;
  unsigned long lastUpdate = 0;
};
