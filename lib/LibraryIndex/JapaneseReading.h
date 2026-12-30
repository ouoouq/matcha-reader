#pragma once

#include <HalStorage.h>

#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace library {

// A sorted, bounded SD lookup table. Only the index record and selected
// candidate bytes enter RAM; no dictionary-sized allocation.
class JapaneseLexicon {
 public:
  explicit JapaneseLexicon(const char* path);
  bool available() const { return count != 0; }
  uint64_t version() const { return generation; }
  std::vector<std::string> lookup(std::string_view key, size_t limit = 8);

 private:
  HalFile file;
  uint32_t count = 0;
  uint32_t dataStart = 0;
  uint32_t fileBytes = 0;
  uint64_t generation = 0;
};

enum class ReadingField : uint8_t { Title, Author };
inline constexpr size_t READING_KEY_BYTES = 192;

// One session per shelf operation. Automatic readings are cached on SD and
// invalidated by the dictionary generation and the original metadata hash.
// Manual readings are separate and survive dictionary replacement.
// Interactive callers use cached values; only preparation permits SD dictionary inference.
class JapaneseReading {
 public:
  JapaneseReading();
  bool available() const { return lexicon.available() || hasManual; }
  bool dictionaryAvailable() const { return lexicon.available(); }
  std::string reading(uint64_t pathHash, ReadingField field, std::string_view text, bool prepare = false);
  static bool setManual(uint64_t pathHash, ReadingField field, std::string_view text, std::string_view reading);

 private:
  JapaneseLexicon lexicon;
  bool hasManual;
  bool hasCache;
  std::string infer(std::string_view text);
};

bool hasKanji(std::string_view text);
void copyReadingKey(char* dest, std::string_view reading);
std::vector<std::string> kanjiCandidates(std::string_view input);

}  // namespace library
