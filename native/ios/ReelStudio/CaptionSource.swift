import AVFoundation

struct CaptionSource: Identifiable {
    let id: UUID
    let label: String
    let file: String
    let start: Double
    let length: Double
    let offset: Double
    let isMovie: Bool

    static func choices(_ timeline: Timeline) -> [CaptionSource] {
        let movies = timeline.clips.enumerated().map { index, clip in
            CaptionSource(id: clip.id, label: "Видео • клип \(index + 1)", file: clip.file, start: clip.start,
                          length: clip.duration, offset: timeline.position(of: index), isMovie: true)
        }
        let audio = (timeline.audio ?? []).enumerated().compactMap { index, layer -> CaptionSource? in
            guard layer.offset < timeline.duration else { return nil }
            return CaptionSource(id: layer.id, label: "\(layer.title) • дорожка \(index + 1)", file: layer.file,
                                 start: 0, length: min(layer.length, timeline.duration - layer.offset),
                                 offset: layer.offset, isMovie: false)
        }
        return movies + audio
    }

    /// Keep each recognition request short. Conversion uses the unmixed source.
    func chunks(store: DraftStore, process: (URL, Double, Double) async throws -> Void) async throws {
        let asset = AVURLAsset(url: try store.url(for: file))
        guard let audio = try await asset.loadTracks(withMediaType: .audio).first else {
            throw EditorError("В выбранном клипе нет звука.")
        }
        let available = try await audio.load(.timeRange)
        var anchor = available.start
        if isMovie, let video = try await asset.loadTracks(withMediaType: .video).first {
            anchor = try await video.load(.timeRange).start
        }
        let origin = anchor + seconds(start)
        let range = CMTimeRange(start: origin, duration: seconds(length)).intersection(available)
        guard !range.isEmpty else { throw EditorError("В этом фрагменте нет звука.") }
        var cursor = range.start
        while cursor < range.end {
            try Task.checkCancellation()
            let size = min(seconds(45), range.end - cursor)
            if size < seconds(0.05) { break }
            let piece = AVMutableComposition()
            guard let track = piece.addMutableTrack(withMediaType: .audio,
                                                    preferredTrackID: kCMPersistentTrackID_Invalid)
            else { throw EditorError("Не удалось извлечь голос.") }
            try track.insertTimeRange(CMTimeRange(start: cursor, duration: size), of: audio, at: .zero)
            guard let export = AVAssetExportSession(asset: piece, presetName: AVAssetExportPresetAppleM4A)
            else { throw EditorError("Недоступно преобразование в M4A.") }
            let url = URL.temporaryDirectory.appendingPathComponent("\(UUID()).m4a")
            defer { try? FileManager.default.removeItem(at: url) }
            try await export.export(to: url, as: .m4a)
            try await process(url, offset + (cursor - origin).seconds, size.seconds)
            cursor = cursor + size
        }
    }
}

struct SpokenWord {
    let text: String
    let start: Double
    let duration: Double

    static func titles(_ words: [SpokenWord], offset: Double, length: Double) -> [Title] {
        var result = [Title]()
        var phrase = [SpokenWord]()
        func flush() {
            guard let first = phrase.first, let last = phrase.last else { return }
            let end = min(length, max(first.start + 0.05, last.start + last.duration))
            if first.start < end {
                result.append(Title(text: String(phrase.map(\.text).joined(separator: " ").prefix(140)),
                                    start: offset + first.start, end: offset + end))
            }
            phrase.removeAll(keepingCapacity: true)
        }
        for word in words where word.start >= 0 && word.start < length {
            if let last = phrase.last,
               phrase.count >= 6 || word.start - last.start - last.duration > 0.55 ||
                word.start - phrase[0].start > 3.5 {
                flush()
            }
            phrase.append(word)
        }
        flush()
        return result
    }
}
