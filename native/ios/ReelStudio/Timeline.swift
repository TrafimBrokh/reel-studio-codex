import Foundation
import CoreGraphics

enum Format: String, Codable, CaseIterable {
    case portrait = "9:16", landscape = "16:9", square = "1:1"

    var size: CGSize {
        switch self {
        case .portrait: CGSize(width: 1080, height: 1920)
        case .landscape: CGSize(width: 1920, height: 1080)
        case .square: CGSize(width: 1080, height: 1080)
        }
    }
}

struct Clip: Identifiable, Codable, Equatable {
    var id = UUID()
    let file: String
    let length: Double
    var start: Double = 0
    var end: Double
    var fill = true
    var gain = 1.0
    var look: Look?

    var duration: Double { end - start }

    func split(at offset: Double) -> [Clip] {
        guard offset >= 0.1, duration - offset >= 0.1 else { return [self] }
        var first = self, second = self
        first.end = start + offset
        second.start = first.end
        second.id = UUID()
        return [first, second]
    }
}

struct Timeline: Codable, Equatable {
    var format = Format.portrait
    var clips = [Clip]()
    var audio: [AudioLayer]?
    var titles: [Title]?

    var duration: Double { position(of: clips.count) }
    var files: Set<String> { Set(clips.map(\.file) + (audio ?? []).map(\.file)) }

    func position(of index: Int) -> Double {
        clips.prefix(index).reduce(0) { $0 + $1.duration }
    }
}

struct EditorError: LocalizedError {
    let errorDescription: String?
    init(_ message: String) { errorDescription = message }
}

/// Only generated filenames are stored. The app container may move between launches.
struct DraftStore {
    let root: URL
    var draft: URL { root.appendingPathComponent("timeline.json") }
    private var media: URL { root.appendingPathComponent("Media", isDirectory: true) }

    func url(for name: String) throws -> URL {
        guard !name.isEmpty, !name.contains("/"), name != ".", name != ".." else {
            throw EditorError("Недопустимый путь к материалу.")
        }
        try FileManager.default.createDirectory(at: media, withIntermediateDirectories: true)
        return media.appendingPathComponent(name)
    }

    func copy(_ source: URL) async throws -> String {
        let name = UUID().uuidString + "." + source.pathExtension
        let destination = try url(for: name)
        try FileManager.default.copyItem(at: source, to: destination)
        return name
    }

    func load() throws -> Timeline {
        guard FileManager.default.fileExists(atPath: draft.path) else { return Timeline() }
        return try JSONDecoder().decode(Timeline.self, from: Data(contentsOf: draft))
    }

    func save(_ timeline: Timeline) throws {
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        try JSONEncoder().encode(timeline).write(to: draft, options: .atomic)
    }

    // Only called on explicit reset. Never remove originals outside the app.
    func reset() throws {
        try save(Timeline())
        if FileManager.default.fileExists(atPath: media.path) {
            try FileManager.default.removeItem(at: media)
        }
    }
}
