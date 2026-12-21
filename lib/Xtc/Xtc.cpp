/**
 * Xtc.cpp
 *
 * Main XTC ebook class implementation
 * XTC ebook support for CrossPoint Reader
 */

#include "Xtc.h"

#include "XtcThumbnail.h"

#include <Bitmap.h>
#include <FsHelpers.h>
#include <HalStorage.h>
#include <Logging.h>
#include <Memory.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#include <algorithm>
#include <cstring>

namespace {
void yieldDuringThumbnail(uint8_t& rowsSinceYield) {
  if (++rowsSinceYield < 8) return;
  rowsSinceYield = 0;
  vTaskDelay(1);
}
}  // namespace


bool Xtc::load() {
  LOG_DBG("XTC", "Loading XTC: %s", filepath.c_str());

  // Initialize parser
  parser = makeUniqueNoThrow<xtc::XtcParser>();
  if (!parser) {
    LOG_ERR("XTC", "OOM: XtcParser");
    return false;
  }

  // Open XTC file
  xtc::XtcError err = parser->open(filepath.c_str());
  if (err != xtc::XtcError::OK) {
    LOG_ERR("XTC", "Failed to load: %s", xtc::errorToString(err));
    parser.reset();
    return false;
  }

  loaded = true;
  LOG_DBG("XTC", "Loaded XTC: %s (%lu pages)", filepath.c_str(), parser->getPageCount());
  return true;
}

bool Xtc::clearCache() const {
  if (!Storage.exists(cachePath.c_str())) {
    LOG_DBG("XTC", "Cache does not exist, no action needed");
    return true;
  }

  if (!Storage.removeDir(cachePath.c_str())) {
    LOG_ERR("XTC", "Failed to clear cache");
    return false;
  }

  LOG_DBG("XTC", "Cache cleared successfully");
  return true;
}

void Xtc::setupCacheDir() const {
  if (Storage.exists(cachePath.c_str())) {
    return;
  }

  // Create directories recursively
  for (size_t i = 1; i < cachePath.length(); i++) {
    if (cachePath[i] == '/') {
      Storage.mkdir(cachePath.substr(0, i).c_str());
    }
  }
  Storage.mkdir(cachePath.c_str());
}

std::string Xtc::getTitle() const {
  if (!loaded || !parser) {
    return "";
  }

  // Try to get title from XTC metadata first
  std::string title = parser->getTitle();
  if (!title.empty()) {
    return title;
  }

  // Fallback: extract filename from path as title
  size_t lastSlash = filepath.find_last_of('/');
  size_t lastDot = filepath.find_last_of('.');

  if (lastSlash == std::string::npos) {
    lastSlash = 0;
  } else {
    lastSlash++;
  }

  if (lastDot == std::string::npos || lastDot <= lastSlash) {
    return filepath.substr(lastSlash);
  }

  return filepath.substr(lastSlash, lastDot - lastSlash);
}

std::string Xtc::getAuthor() const {
  if (!loaded || !parser) {
    return "";
  }

  // Try to get author from XTC metadata
  return parser->getAuthor();
}

bool Xtc::hasChapters() const {
  if (!loaded || !parser) {
    return false;
  }
  return parser->hasChapters();
}

const std::vector<xtc::ChapterInfo>& Xtc::getChapters() {
  static const std::vector<xtc::ChapterInfo> kEmpty;
  if (!loaded || !parser) {
    return kEmpty;
  }
  return parser->getChapters();
}

std::string Xtc::getCoverBmpPath() const { return cachePath + "/cover.bmp"; }

bool Xtc::generateCoverBmp() const {
  // Already generated. hasContent(), not exists(): every failure below removes the partial file,
  // but openFileForWrite() creates it before the decode runs, so a reset or power loss in that
  // window leaves a 0-byte cover that exists() would trust forever.
  if (FsHelpers::hasContent("XTC", getCoverBmpPath())) {
    return true;
  }

  if (!loaded || !parser) {
    LOG_ERR("XTC", "Cannot generate cover BMP, file not loaded");
    return false;
  }

  if (parser->getPageCount() == 0) {
    LOG_ERR("XTC", "No pages in XTC file");
    return false;
  }

  // Setup cache directory
  setupCacheDir();

  // Get first page info for cover
  xtc::PageInfo pageInfo;
  if (!parser->getPageInfo(0, pageInfo)) {
    LOG_DBG("XTC", "Failed to get first page info");
    return false;
  }

  // Get bit depth
  const uint8_t bitDepth = parser->getBitDepth();

  // Allocate buffer for page data
  // XTG (1-bit): Row-major, ((width+7)/8) * height bytes
  // XTH (2-bit): Two column-major bit planes; each column occupies ceil(height/8) bytes
  size_t bitmapSize;
  if (bitDepth == 2) {
    bitmapSize = static_cast<size_t>(pageInfo.width) * ((static_cast<size_t>(pageInfo.height) + 7) / 8) * 2;
  } else {
    bitmapSize = ((pageInfo.width + 7) / 8) * pageInfo.height;
  }
  const uint32_t rowSize2 = ((static_cast<uint32_t>(pageInfo.width) * 2 + 31) / 32) * 4;
  const size_t rowBufferSize = (bitDepth == 2) ? rowSize2 : 0;
  auto coverScratch = makeUniqueNoThrow<uint8_t[]>(bitmapSize + rowBufferSize);
  if (!coverScratch) {
    LOG_ERR("XTC", "Failed to allocate cover buffers (%lu bytes)",
            static_cast<unsigned long>(bitmapSize + rowBufferSize));
    return false;
  }
  uint8_t* pageBuffer = coverScratch.get();
  uint8_t* rowBuffer = coverScratch.get() + bitmapSize;

  // Load first page (cover)
  size_t bytesRead = const_cast<xtc::XtcParser*>(parser.get())->loadPage(0, pageBuffer, bitmapSize);
  if (bytesRead == 0) {
    LOG_ERR("XTC", "Failed to load cover page");
    return false;
  }

  // Create BMP file
  HalFile coverBmp;
  if (!Storage.openFileForWrite("XTC", getCoverBmpPath(), coverBmp)) {
    LOG_DBG("XTC", "Failed to create cover BMP file");
    return false;
  }

  if (bitDepth == 2) {
    // XTH 2-bit mode: preserve all 4 gray levels in a 2-bit BMP so the sleep
    // screen's grayscale pass can render them (a 1-bit cover would silently
    // disable it). Source is two bit planes, column-major order:
    // - Columns scanned right to left (x = width-1 down to 0)
    // - 8 vertical pixels per byte (MSB = topmost pixel in group)
    // - First plane: Bit1, Second plane: Bit2
    // - Pixel value = (bit1 << 1) | bit2: 0=white, 1=dark gray,
    //   2=light gray, 3=black
    // 70-byte 2-bit BMP header (14 file + 40 DIB + 4-entry gray palette),
    // top-down rows. Only the size and dimension fields vary; patch them in.
    // clang-format off
    uint8_t hdr[70] = {
        'B', 'M', 0, 0, 0, 0, 0, 0, 0, 0, 70, 0, 0, 0,            // file header
        40, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 2, 0,          // DIB: w/h patched
        0, 0, 0, 0, 0, 0, 0, 0, 0x13, 0x0B, 0, 0, 0x13, 0x0B, 0, 0,  // 0, 2835 DPI
        4, 0, 0, 0, 4, 0, 0, 0,                                   // 4 palette colors
        0x00, 0x00, 0x00, 0x00, 0x55, 0x55, 0x55, 0x00,           // black, dark gray
        0xAA, 0xAA, 0xAA, 0x00, 0xFF, 0xFF, 0xFF, 0x00};          // light gray, white
    // clang-format on
    const uint32_t imageSize = rowSize2 * pageInfo.height;
    const uint32_t fileSize = sizeof(hdr) + imageSize;
    const int32_t topDownHeight = -static_cast<int32_t>(pageInfo.height);
    memcpy(hdr + 2, &fileSize, 4);
    memcpy(hdr + 18, &pageInfo.width, 2);  // biWidth (upper bytes stay 0)
    memcpy(hdr + 22, &topDownHeight, 4);   // negative biHeight = top-down
    memcpy(hdr + 34, &imageSize, 4);
    coverBmp.write(hdr, sizeof(hdr));

    const size_t colBytes = (pageInfo.height + 7) / 8;  // Bytes per column
    const size_t planeSize = static_cast<size_t>(pageInfo.width) * colBytes;
    const uint8_t* plane1 = pageBuffer;              // Bit1 plane
    const uint8_t* plane2 = pageBuffer + planeSize;  // Bit2 plane

    // XTH value -> BMP palette index (palette: 0=black, 1=dark, 2=light, 3=white)
    static constexpr uint8_t kXthToBmp[4] = {3, 1, 2, 0};
    for (uint16_t y = 0; y < pageInfo.height; y++) {
      memset(rowBuffer, 0x00, rowSize2);

      for (uint16_t x = 0; x < pageInfo.width; x++) {
        // Column-major, right to left: column index = (width - 1 - x)
        const size_t colIndex = pageInfo.width - 1 - x;
        const size_t byteInCol = y / 8;
        const size_t bitInByte = 7 - (y % 8);  // MSB = topmost pixel

        const size_t byteOffset = colIndex * colBytes + byteInCol;
        const uint8_t bit1 = (plane1[byteOffset] >> bitInByte) & 1;
        const uint8_t bit2 = (plane2[byteOffset] >> bitInByte) & 1;
        const uint8_t pixelValue = (bit1 << 1) | bit2;

        const uint8_t bmpVal = kXthToBmp[pixelValue];
        rowBuffer[(x * 2) / 8] |= bmpVal << (6 - ((x * 2) % 8));
      }

      // Row buffer is rowSize2 bytes and zero-padded, write it whole
      coverBmp.write(rowBuffer, rowSize2);
    }

  } else {
    // Write 1-bit BMP header (top-down row order)
    BmpHeader bmpHeader;
    createBmpHeader(&bmpHeader, pageInfo.width, pageInfo.height, BmpRowOrder::TopDown);
    coverBmp.write(reinterpret_cast<const uint8_t*>(&bmpHeader), sizeof(bmpHeader));

    const uint32_t rowSize = ((pageInfo.width + 31) / 32) * 4;
    // 1-bit source: write directly with proper padding
    const size_t srcRowSize = (pageInfo.width + 7) / 8;

    for (uint16_t y = 0; y < pageInfo.height; y++) {
      // Write source row
      coverBmp.write(pageBuffer + y * srcRowSize, srcRowSize);

      // Pad to 4-byte boundary
      uint8_t padding[4] = {0, 0, 0, 0};
      size_t paddingSize = rowSize - srcRowSize;
      if (paddingSize > 0) {
        coverBmp.write(padding, paddingSize);
      }
    }
  }
  LOG_DBG("XTC", "Generated cover BMP: %s", getCoverBmpPath().c_str());
  return true;
}

std::string Xtc::getThumbBmpPath() const { return cachePath + "/thumb_[HEIGHT].bmp"; }
std::string Xtc::getThumbBmpPath(int height) const { return cachePath + "/thumb_" + std::to_string(height) + ".bmp"; }

bool Xtc::generateThumbBmp(int height, CancelFn shouldCancel, void* cancelCtx) const {
  // Bitmap's supported height and the 2:3 cover box bound all thumbnail arithmetic.
  if (height < 2 || height > 3072 || !loaded || !parser || parser->getPageCount() == 0) return false;
  const std::string thumbPath = getThumbBmpPath(height);
  const auto cancelled = [shouldCancel, cancelCtx] { return shouldCancel && shouldCancel(cancelCtx); };
  if (cancelled()) return false;
  if (FsHelpers::hasCurrentThumbBmp("XTC", thumbPath, THUMB_FORMAT)) return true;

  xtc::PageInfo pageInfo;
  if (!parser->getPageInfo(0, pageInfo) || pageInfo.width == 0 || pageInfo.height == 0) return false;
  setupCacheDir();
  if (parser->getBitDepth() == 2) {
    return generateThumbBmpStreamed(height, pageInfo, shouldCancel, cancelCtx);
  }

  const xtc::ThumbnailGeometry geometry(pageInfo.width, pageInfo.height, height * 2 / 3, height);
  const uint32_t rowSize = (geometry.width + 31) / 32 * 4;
  const size_t srcRowBytes = (pageInfo.width + 7) / 8;
  const size_t bitmapSize = srcRowBytes * pageInfo.height;
  auto scratch = makeUniqueNoThrow<uint8_t[]>(bitmapSize + rowSize);
  FloydSteinberg1BitDitherer dither(geometry.width);
  if (!scratch || !dither.isValid()) return false;
  uint8_t* const pageBuffer = scratch.get();
  uint8_t* const rowBuffer = pageBuffer + bitmapSize;

  size_t bytesRead = 0;
  const auto readResult = loadPageStreaming(
      0,
      [&](const uint8_t* data, size_t size, size_t offset) {
        if (offset > bitmapSize || size > bitmapSize - offset) return;
        std::memcpy(pageBuffer + offset, data, size);
        bytesRead = offset + size;
      },
      4096, shouldCancel, cancelCtx);
  if (readResult != xtc::XtcError::OK || bytesRead != bitmapSize || cancelled()) return false;

  HalFile thumbBmp;
  if (!Storage.openFileForWrite("XTC", thumbPath, thumbBmp)) return false;
  bool complete = false;
  const ScopedCleanup cleanup{[&] {
    if (!complete) {
      thumbBmp.close();
      Storage.remove(thumbPath.c_str());
    }
  }};
  BmpHeader header;
  createBmpHeader(&header, geometry.width, geometry.height, BmpRowOrder::TopDown);
  header.fileHeader.bfReserved1 = THUMB_FORMAT;
  if (thumbBmp.write(reinterpret_cast<const uint8_t*>(&header), sizeof(header)) != sizeof(header)) return false;

  uint8_t rowsSinceYield = 0;
  for (uint32_t dstY = 0; dstY < geometry.height; ++dstY) {
    if (cancelled()) return false;
    memset(rowBuffer, 0, rowSize);
    const auto ys = geometry.y(dstY);
    for (uint32_t dstX = 0; dstX < geometry.width; ++dstX) {
      const auto xs = geometry.x(dstX);
      uint64_t graySum = 0;
      for (uint32_t y = ys.begin; y < ys.end; ++y) {
        for (uint32_t x = xs.begin; x < xs.end; ++x) {
          if (pageBuffer[y * srcRowBytes + x / 8] & (1u << (7 - x % 8))) graySum += 255;
        }
      }
      const uint64_t count = static_cast<uint64_t>(xs.end - xs.begin) * (ys.end - ys.begin);
      rowBuffer[dstX / 8] |= dither.processPixel(graySum / count, dstX) << (7 - dstX % 8);
    }
    dither.nextRow();
    if (thumbBmp.write(rowBuffer, rowSize) != rowSize) return false;
    yieldDuringThumbnail(rowsSinceYield);
  }
  complete = true;
  return true;
}

// XTH stores two column-major bit planes. Read bounded blocks from BOTH planes and
// average source pixels before dithering down each output column (the transposed
// Floyd-Steinberg pass). No full-page allocation and no low-memory loss of gray levels.
bool Xtc::generateThumbBmpStreamed(int height, const xtc::PageInfo& pageInfo, CancelFn shouldCancel,
                                   void* cancelCtx) const {
  const auto cancelled = [shouldCancel, cancelCtx] { return shouldCancel && shouldCancel(cancelCtx); };
  const xtc::ThumbnailGeometry geometry(pageInfo.width, pageInfo.height, height * 2 / 3, height);
  const size_t colBytes = (static_cast<size_t>(pageInfo.height) + 7) / 8;
  const size_t planeSize = static_cast<size_t>(pageInfo.width) * colBytes;
  const uint32_t blockCols = std::max<size_t>(1, 4096 / colBytes);
  const size_t blockBytes = blockCols * colBytes;
  const uint32_t rowSize = (geometry.width + 31) / 32 * 4;
  const size_t pixelsSize = static_cast<size_t>(rowSize) * geometry.height;
  auto planes = makeUniqueNoThrow<uint8_t[]>(2 * blockBytes);
  auto thumb = makeUniqueNoThrow<uint8_t[]>(pixelsSize);
  auto sums = makeUniqueNoThrow<uint64_t[]>(geometry.height);
  FloydSteinberg1BitDitherer dither(geometry.height);
  if (!planes || !thumb || !sums || !dither.isValid()) return false;

  uint32_t blockStart = 0, blockEnd = 0;
  // The source columns are stored in reverse order. Load the block ending at
  // the requested column, so the next (left-to-right) source column is cached.
  const auto ensureColumn = [&](const uint32_t col) {
    if (col >= blockStart && col < blockEnd) return true;
    blockEnd = col + 1;
    blockStart = blockEnd > blockCols ? blockEnd - blockCols : 0;
    const size_t length = (blockEnd - blockStart) * colBytes;
    for (size_t plane = 0; plane < 2; ++plane) {
      const size_t start = plane * planeSize + blockStart * colBytes;
      uint8_t* const dest = planes.get() + plane * blockBytes;
      size_t bytesRead = 0;
      const auto result = loadPageStreaming(
          0, [&](const uint8_t* data, size_t size, size_t offset) {
            if (offset < start || offset - start > length || size > length - (offset - start)) return;
            std::memcpy(dest + (offset - start), data, size);
            bytesRead = offset - start + size;
          },
          4096, shouldCancel, cancelCtx, start, length);
      if (result != xtc::XtcError::OK || bytesRead != length || cancelled()) return false;
    }
    return true;
  };

  uint8_t colsSinceYield = 0;
  for (uint32_t dstX = 0; dstX < geometry.width; ++dstX) {
    if (cancelled()) return false;
    std::fill_n(sums.get(), geometry.height, uint64_t{0});
    const auto xs = geometry.x(dstX);
    for (uint32_t x = xs.begin; x < xs.end; ++x) {
      if (cancelled()) return false;
      const uint32_t col = pageInfo.width - 1 - x;
      if (!ensureColumn(col)) return false;
      const uint8_t* const p1 = planes.get() + (col - blockStart) * colBytes;
      const uint8_t* const p2 = p1 + blockBytes;
      for (uint32_t dstY = 0; dstY < geometry.height; ++dstY) {
        const auto ys = geometry.y(dstY);
        for (uint32_t y = ys.begin; y < ys.end; ++y) {
          sums[dstY] += xtc::xthGray(p1[y / 8], p2[y / 8], y);
        }
      }
    }
    for (uint32_t dstY = 0; dstY < geometry.height; ++dstY) {
      const auto ys = geometry.y(dstY);
      const uint64_t count = static_cast<uint64_t>(xs.end - xs.begin) * (ys.end - ys.begin);
      thumb[dstY * rowSize + dstX / 8] |= dither.processPixel(sums[dstY] / count, dstY) << (7 - dstX % 8);
    }
    dither.nextRow();
    yieldDuringThumbnail(colsSinceYield);
  }

  if (cancelled()) return false;
  const std::string thumbPath = getThumbBmpPath(height);
  HalFile thumbBmp;
  if (!Storage.openFileForWrite("XTC", thumbPath, thumbBmp)) return false;
  BmpHeader header;
  createBmpHeader(&header, geometry.width, geometry.height, BmpRowOrder::TopDown);
  header.fileHeader.bfReserved1 = THUMB_FORMAT;
  if (thumbBmp.write(reinterpret_cast<const uint8_t*>(&header), sizeof(header)) != sizeof(header) ||
      thumbBmp.write(thumb.get(), pixelsSize) != pixelsSize) {
    thumbBmp.close();
    Storage.remove(thumbPath.c_str());
    return false;
  }
  return true;
}

uint32_t Xtc::getPageCount() const {
  if (!loaded || !parser) {
    return 0;
  }
  return parser->getPageCount();
}

uint16_t Xtc::getPageWidth() const {
  if (!loaded || !parser) {
    return 0;
  }
  return parser->getWidth();
}

uint16_t Xtc::getPageHeight() const {
  if (!loaded || !parser) {
    return 0;
  }
  return parser->getHeight();
}

uint8_t Xtc::getBitDepth() const {
  if (!loaded || !parser) {
    return 1;  // Default to 1-bit
  }
  return parser->getBitDepth();
}

size_t Xtc::loadPage(uint32_t pageIndex, uint8_t* buffer, size_t bufferSize) const {
  if (!loaded || !parser) {
    return 0;
  }
  return const_cast<xtc::XtcParser*>(parser.get())->loadPage(pageIndex, buffer, bufferSize);
}

xtc::XtcError Xtc::loadPageStreaming(uint32_t pageIndex,
                                     std::function<void(const uint8_t* data, size_t size, size_t offset)> callback,
                                     size_t chunkSize, CancelFn shouldCancel, void* cancelCtx, size_t startOffset,
                                     size_t length) const {
  if (!loaded || !parser) {
    return xtc::XtcError::FILE_NOT_FOUND;
  }
  return const_cast<xtc::XtcParser*>(parser.get())
      ->loadPageStreaming(pageIndex, callback, chunkSize, shouldCancel, cancelCtx, startOffset, length);
}

uint8_t Xtc::calculateProgress(uint32_t currentPage) const {
  if (!loaded || !parser || parser->getPageCount() == 0) {
    return 0;
  }
  return static_cast<uint8_t>((currentPage + 1) * 100 / parser->getPageCount());
}

xtc::XtcError Xtc::getLastError() const {
  if (!parser) {
    return xtc::XtcError::FILE_NOT_FOUND;
  }
  return parser->getLastError();
}
