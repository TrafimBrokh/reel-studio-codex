# Save a reference on iPhone

The [native editor](ios.md) embeds the ReelShare extension. In Xcode set the
project build setting `REEL_BASE_ID` in Debug and Release to your own unique app ID.
Use one signing team for ReelStudio and ReelShare. Register the App Group
`group.<your app ID>` and enable it for both targets. The shared entitlements
file uses `group.$(REEL_BASE_ID)`. The extension ID ends in `.share`.
Provisioning and installation on an iPhone are separate steps.

Send one permitted MOV, MP4 or M4V up to 512 MiB through Поделиться → Reel Studio.
You can also share an HTTPS link or text containing a link to Instagram, TikTok
or YouTube. Confirm your rights and save. Open Референсы in Reel Studio.
Here you can also paste a link, attach your own video from Files and preview it.
External links open only on tap. Only the URL is saved, with fragments and query
parameters removed except the YouTube watch ID. No social video is downloaded.
If an app sends both a video and a link, only the video is imported.

Record notes and set the effect and exposure manually. Save these settings for
later or apply them to the selected clip. This keeps its mask and supports undo.
Adding a copy to the edit is separate. References survive a draft reset until
deleted individually. Deleting a reference leaves the original and timeline copies
alone. For automatic analysis, use Поделиться видео to transfer an authorised
copy to a Mac and follow [style matching](stylematch.md).

From the repository root, verify the configuration, exercise the provider with
synthetic media on macOS 15+ with Swift and FFmpeg, then build without signing.

```sh
python3 -B tests/test_ios_share.py
xcodebuild -project native/ios/ReelStudio.xcodeproj -scheme ReelStudio \
  -destination 'generic/platform=iOS Simulator' -configuration Debug \
  -derivedDataPath "$(mktemp -d)" -jobs 2 CODE_SIGNING_ALLOWED=NO build
```

These checks do not verify device provisioning or the system share sheet. Some
apps share only links or unsupported file types. Sharing from the extension
requires enough free space for a temporary copy and the saved video.
