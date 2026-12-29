# Native iPhone editor

Open `native/ios/ReelStudio.xcodeproj` from the source repository with Xcode 16 or newer.
Choose the ReelStudio scheme. For your own iPhone choose a signing team and a unique
bundle identifier. When building with the ReelShare extension, set the project's
`REEL_BASE_ID` in both configurations, use the same team for both targets and enable
the matching App Group `group.$(REEL_BASE_ID)`. See [Share extension](ios_share.md).
The iPhone editor requires iOS 18 or newer. It works independently of the web app
and has no package dependencies or server requirement.

From the repository root, build without signing and run a synthetic render on a Mac
with macOS 15+, Swift and FFmpeg.

```sh
xcodebuild -project native/ios/ReelStudio.xcodeproj -scheme ReelStudio \
  -destination 'generic/platform=iOS Simulator' -configuration Debug \
  -derivedDataPath "$(mktemp -d)" -jobs 2 CODE_SIGNING_ALLOWED=NO build
python3 -B tests/test_ios.py
```

Choose movies in Фото or Файлы. Pick the canvas, tap a clip and use the arrows,
trim controls, scissors at the playback cursor or trash. Trim also sets cover versus
fit and original volume. Undo and redo retain up to 40 edits during this session.
The top export button renders a 30 fps MP4 with a 1080-pixel short edge on the phone.
Keep the app open. Choose Поделиться to save a file or В Фото to add a copy to Photos.

One local draft and copies of imported files survive restarts. Clip removal keeps
the copy for undo. Новый проект clears the draft and its media after confirmation.
The native draft format is private to the app. It does not import desktop projects.
Output is SDR. No background export or automatic transfer to a Mac is included.

Use Стиль for a per-clip photo effect, exposure and a fixed rectangle in canvas
coordinates. Choose solid black, blur or mosaic. Apply and check the whole clip in
the player. Masks do not follow motion and blur or mosaic may leave details visible.

Звук imports an audio file or a movie's first audio track, or records a voiceover
after microphone permission. Recording starts at the selected timeline offset with
playback paused. Adjust the offset and level of each layer. Layers stay at absolute
timeline times when cuts move. Material after the video ends is excluded.

Текст adds an editable title at the current playback time. Adjust text (up to 140
characters), timing, size and vertical position. Swipe an entry to delete it.
The player and MP4 both use the same burned-in cards. Titles stay at absolute
timeline times and overlapping cards may obscure each other.

Текст → Автосубтитры uses either a trimmed movie clip, a recording or an imported
audio layer before mixing. Select a language and start recognition. Apple Speech
permission and an available on-device model are required. The app does not fall
back to online recognition. Each 45-second chunk is extracted locally and deleted
after use. Phrases may split at chunk boundaries. Inspect the new editable cards
before export. Recognition failure leaves existing titles unchanged.
