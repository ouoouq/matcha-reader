#include "JapaneseReadingEdit.h"

#include <I18n.h>
#include <JapaneseReading.h>
#include <LibraryFormat.h>
#include <Memory.h>

#include "activities/Activity.h"
#include "activities/util/KeyboardEntryActivity.h"
#include "components/OptionPopup.h"

void showReadingEditor(OptionPopup& popup, Activity& host, GfxRenderer& renderer, MappedInputManager& input,
                       const std::string& path, const std::string& title, const std::string& author,
                       std::function<void()> beforeKeyboard, std::function<void(bool)> afterKeyboard) {
  const StrId options[] = {StrId::STR_TITLE, StrId::STR_AUTHOR};
  popup.show(StrId::STR_EDIT_READING, options, author.empty() ? 1 : 2, 0,
             [&popup, &host, &renderer, &input, path, title, author, beforeKeyboard, afterKeyboard](int choice) {
               const auto field = choice == 0 ? library::ReadingField::Title : library::ReadingField::Author;
               const std::string value = choice == 0 ? title : author;
               const uint64_t hash = library::clixPathHash(path.data(), path.size());
               if (beforeKeyboard) beforeKeyboard();
               RenderLock lock(host);
               std::string initial;
               {
                 library::JapaneseReading session;
                 initial = session.reading(hash, field, value);
               }
               if (library::hasKanji(initial) || initial.size() >= library::READING_KEY_BYTES) initial.clear();
               auto keyboard = makeUniqueNoThrow<KeyboardEntryActivity>(
                   renderer, input, choice == 0 ? tr(STR_TITLE_READING) : tr(STR_AUTHOR_READING), initial,
                   library::READING_KEY_BYTES - 1, InputType::LibrarySearch);
               if (!keyboard) { if (afterKeyboard) afterKeyboard(false); return; }
               host.startActivityForResult(std::move(keyboard),
                                           [&popup, &host, hash, field, value, afterKeyboard](const ActivityResult& result) {
                 RenderLock lock(host);
                 bool saved = false;
                 if (!result.isCancelled) {
                   saved = library::JapaneseReading::setManual(hash, field, value,
                                                               std::get<KeyboardResult>(result.data).text);
                 }
                 if (afterKeyboard) afterKeyboard(saved);
                 if (!result.isCancelled && !saved) {
                   const char* options[] = {tr(STR_BACK)};
                   popup.showMessage("", tr(STR_READING_SAVE_FAILED), options, 1, 0, [](int) {});
                 }
                 host.requestUpdate();
               });
             });
  host.requestUpdate();
}
