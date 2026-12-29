import AVFoundation

func seconds(_ value: Double) -> CMTime { CMTime(seconds: value, preferredTimescale: 60_000) }

struct Movie {
    let asset: AVComposition
    let picture: AVVideoComposition
    let mix: AVAudioMix

    static func inspect(_ name: String, store: DraftStore) async throws -> Clip {
        let source = AVURLAsset(url: try store.url(for: name))
        guard let video = try await source.loadTracks(withMediaType: .video).first else {
            throw EditorError("В файле нет видеодорожки.")
        }
        let length = try await video.load(.timeRange).duration.seconds
        guard length.isFinite, length >= 0.2 else { throw EditorError("Видео короче 0,2 с.") }
        return Clip(file: name, length: length, end: length)
    }

    static func make(_ timeline: Timeline, store: DraftStore) async throws -> Movie {
        let movie = AVMutableComposition()
        let picture = AVMutableVideoComposition()
        let mix = AVMutableAudioMix()
        picture.customVideoCompositorClass = FrameRenderer.self
        picture.renderSize = timeline.format.size
        picture.frameDuration = CMTime(value: 1, timescale: 30)
        var cuts = [Cut]()
        var cursor = CMTime.zero
        guard !timeline.clips.isEmpty,
              let footage = movie.addMutableTrack(withMediaType: .video, preferredTrackID: kCMPersistentTrackID_Invalid)
        else { throw EditorError("Нужно хотя бы одно видео.") }
        var sound: AVMutableCompositionTrack?
        var level: AVMutableAudioMixInputParameters?
        for clip in timeline.clips {
            try Task.checkCancellation()
            let source = AVURLAsset(url: try store.url(for: clip.file))
            guard let video = try await source.loadTracks(withMediaType: .video).first else {
                throw EditorError("Видеодорожка недоступна.")
            }
            let trackRange = try await video.load(.timeRange)
            let start = trackRange.start + seconds(clip.start)
            let end = min(trackRange.end, trackRange.start + seconds(clip.end))
            let range = CMTimeRange(start: start, end: end)
            guard range.duration > .zero else { throw EditorError("Пустой фрагмент.") }
            try footage.insertTimeRange(range, of: video, at: cursor)
            let span = CMTimeRange(start: cursor, duration: range.duration)
            let transform = try await video.load(.preferredTransform)
            cuts.append(Cut(timeRange: span, trackID: footage.trackID, transform: transform,
                            clip: clip, titles: timeline.titles ?? []))
            if let audio = try await source.loadTracks(withMediaType: .audio).first {
                let overlap = range.intersection(try await audio.load(.timeRange))
                if !overlap.isEmpty {
                    if sound == nil {
                        sound = movie.addMutableTrack(withMediaType: .audio, preferredTrackID: kCMPersistentTrackID_Invalid)
                        level = AVMutableAudioMixInputParameters(track: sound)
                    }
                    guard let sound, let level else { throw EditorError("Не удалось добавить звук.") }
                    let at = cursor + (overlap.start - start)
                    try sound.insertTimeRange(overlap, of: audio, at: at)
                    level.setVolume(Float(clip.gain), at: at)
                }
            }
            cursor = span.end
        }
        picture.instructions = cuts
        var levels: [AVAudioMixInputParameters] = [level].compactMap { $0 }
        for layer in timeline.audio ?? [] {
            if let level = try await layer.insert(into: movie, store: store, end: cursor) {
                levels.append(level)
            }
        }
        mix.inputParameters = levels
        return Movie(asset: movie, picture: picture, mix: mix)
    }

    func playerItem() -> AVPlayerItem {
        let item = AVPlayerItem(asset: asset)
        item.videoComposition = picture
        item.audioMix = mix
        return item
    }

    func export(to url: URL) async throws {
        guard let job = AVAssetExportSession(asset: asset, presetName: AVAssetExportPresetHighestQuality),
              job.supportedFileTypes.contains(.mp4) else { throw EditorError("Экспорт MP4 недоступен.") }
        job.videoComposition = picture
        job.audioMix = mix
        job.shouldOptimizeForNetworkUse = true
        try await job.export(to: url, as: .mp4)
    }
}
