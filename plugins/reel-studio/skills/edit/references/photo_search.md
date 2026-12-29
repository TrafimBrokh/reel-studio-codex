# Search iPhone videos

Open the native iOS 18+ editor in `native/ios/ReelStudio.xcodeproj`. Tap **Поиск**, enter a query and tap **Найти в «Фото»**. The first search requests [Photos access](https://developer.apple.com/documentation/photos/phphotolibrary/requestauthorization(for:handler:)). Limited access works. To import a clip without searching the library, use the separate **Фото** picker.

- Try `собака на пляже вчера`, `dog last week`, `London в прошлом месяце` or `2025-08-03`.
- Use one local date or period. Today, yesterday, the day before yesterday, this or last week and this or last month work in English and Russian. A date alone skips recognition.
- Check the thumbnails and recording dates. Tap one match and then **Импорт** to append its full video to the draft. Repeat to add another. The high-quality MOV export can re-encode video and needs free space.

Search checks 30 videos at a time, newest first. **Искать дальше** continues from the last checked video. **Остановить** stops the scan. Video requests [disable iCloud downloads](https://developer.apple.com/documentation/photos/phvideorequestoptions/isnetworkaccessallowed). Hidden, inaccessible and undecodable videos cannot be imported through search. Results stay in memory and clear when the query changes, the sheet closes or the app goes to the background.

Apple Vision checks up to three frames per video for object labels and visible text. All search terms must match, even if they occur in different frames. Matching uses whole words, common Russian and English object synonyms and the supported OCR languages on the device. It can miss brief scenes, small text and unsupported vocabulary. It does not transcribe speech.

From the repository root, run the offline query tests and iOS SDK type check with Xcode selected.

```sh
python3 -B tests/test_photo_search.py
```

For device verification, grant limited access to two test videos, search for a word visible in one, dismiss without importing and confirm the draft is unchanged. Repeat and import that result. Check the draft has exactly one additional clip.
