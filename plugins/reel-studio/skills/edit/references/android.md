# Reel Studio for Android

Open the repository folder `native/android` in Android Studio. Use JDK 17, Android SDK 36, Build Tools 35.0.0 and local Gradle 8.11.1. From the repository root with the SDK configured, build a debug APK with

```sh
gradle -p native/android :app:assembleDebug
python3 -B tests/test_android.py
```

The APK appears under `native/android/app/build/outputs/apk/debug/`. The first Gradle build downloads Android dependencies, including [Media3](https://developer.android.com/media/media3/transformer/multi-asset). The installed app runs on Android 10 or later without a server or network permission.

1. Choose **+ Видео** and select local videos in the system picker. Tap a segment to seek to its start. Drag the preview scrubber inside that segment and choose **Разрезать** to split.
2. **Правка** sets source in and out times in seconds, volume, caption, filter and crop. Use separate cuts for successive captions. Arrows reorder segments. Swipe the bottom toolbar horizontally for more commands, including **Отменить** for up to 20 changes this session.
3. **+ Звук** mixes a file from the beginning of the montage. **Звук** trims that source, changes volume or removes it. Playback stops at the shorter of the chosen sound and the video. Original clip audio continues at its own level.
4. Choose **9:16**, **1:1** or **16:9**. Tap **MP4** and keep the editor open through export. Check the result in **Movies/Reel Studio**. The app requests H.264 and AAC, targeting a 720-pixel short side. Hardware support and encoder fallback can change the result.

One device-local draft is saved automatically. Source copies are private, separate from the desktop project format. Unused copies are removed when the editor next opens. Clearing app data removes the draft. Keep original files and allow room for both a temporary export and its gallery copy. Each import is limited to 1 GiB and six hours. A draft can have 80 cuts of at least 0.1 seconds. Use ordinary SDR video for predictable results. Preview uses the experimental Media3 CompositionPlayer. There is no background export service, automatic transcription or cloud render in this app. The offline checks exercise editing and saved drafts, not hardware codecs.
