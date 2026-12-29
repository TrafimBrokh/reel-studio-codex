# Share a reference with Reel Studio on Android

Build and install the [native Android editor](android.md). From a browser, gallery or another app choose **Share → Reel Studio**. Review the text or the request to copy a video, then choose **Сохранить**. In the editor, swipe the bottom toolbar horizontally to **Референсы**. Select a reference to play a video or read and copy a note. **Удалить** asks for confirmation before removing the private copy.

The [Android Sharesheet](https://developer.android.com/training/sharing/receive) supplies one item per request. A plain-text note can include a URL and can contain up to 4,000 characters. URLs remain plain text. There is no automatic fetch, scraping or upload. For video the sender must grant read access to a content URI. A local copy must pass the editor’s video probe and import limits of 1 GiB and six hours. The private shelf holds up to 24 items across drafts. These references stay separate from the montage and MP4 export. Playback depends on Android codecs. No automatic style transfer runs on receipt.

Run the offline contract and storage checks from the repository root with

```sh
python3 -B tests/test_android_share.py
```

With a test device connected and the app installed, a manual test can start a share confirmation with

```sh
adb shell am start -a android.intent.action.SEND -t text/plain \
  --es android.intent.extra.TEXT https://example.org/clip -p org.reelstudio.editor
```
