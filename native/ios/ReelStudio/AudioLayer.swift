import AVFoundation

struct AudioLayer: Codable, Equatable, Identifiable {
    var id = UUID()
    let file: String
    let voice: Bool
    let length: Double
    var offset: Double
    var gain = 1.0

    var title: String { voice ? "Озвучка" : "Файл" }

    static func load(_ file: String, voice: Bool, offset: Double, store: DraftStore) async throws -> AudioLayer {
        let asset = AVURLAsset(url: try store.url(for: file))
        guard let source = try await asset.loadTracks(withMediaType: .audio).first else {
            throw EditorError("В выбранном файле нет звука.")
        }
        let length = try await source.load(.timeRange).duration.seconds
        guard length.isFinite, length > 0 else { throw EditorError("Пустая запись.") }
        return AudioLayer(file: file, voice: voice, length: length, offset: offset)
    }

    func insert(into movie: AVMutableComposition, store: DraftStore,
                end: CMTime) async throws -> AVAudioMixInputParameters? {
        let at = seconds(offset)
        guard at < end else { return nil }
        let asset = AVURLAsset(url: try store.url(for: file))
        guard let source = try await asset.loadTracks(withMediaType: .audio).first,
              let track = movie.addMutableTrack(withMediaType: .audio, preferredTrackID: kCMPersistentTrackID_Invalid)
        else { throw EditorError("Не удалось прочитать звуковую дорожку.") }
        let span = try await source.load(.timeRange)
        let range = CMTimeRange(start: span.start, duration: min(span.duration, end - at))
        try track.insertTimeRange(range, of: source, at: at)
        let level = AVMutableAudioMixInputParameters(track: track)
        level.setVolume(Float(gain), at: at)
        return level
    }
}
