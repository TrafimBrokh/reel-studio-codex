import AVFoundation
import Foundation

struct ReferenceError: LocalizedError {
    let errorDescription: String?
    init(_ message: String) { errorDescription = message }
}

struct VideoReference: Codable, Identifiable {
    enum Movie: String, Codable { case mp4, mov, m4v }

    let id: UUID
    let created: Date
    let link: URL?
    var movie: Movie?
    var notes = ""
    var effect: String?
    var exposure = 0.0

    // Social apps can share a caption with a link. Discard the caption, fragments
    // and tracking parameters, retaining YouTube's video ID for watch links.
    static func socialLink(in text: String) -> URL? {
        guard text.utf8.count <= 32_768 else { return nil }
        for word in text.split(whereSeparator: { $0.isWhitespace || "<>\"'".contains($0) }) {
            guard let start = word.range(of: "https://", options: .caseInsensitive) else { continue }
            let raw = String(word[start.lowerBound...]).trimmingCharacters(in: CharacterSet(charactersIn: ".,!?()[]«»"))
            guard raw.utf8.count <= 4096,
                  var parts = URLComponents(string: raw),
                  parts.scheme?.lowercased() == "https",
                  parts.port == nil, parts.user == nil, parts.password == nil,
                  let host = parts.host?.lowercased(),
                  ["youtube.com", "youtu.be", "tiktok.com", "instagram.com"].contains(where: {
                      host == $0 || host.hasSuffix("." + $0)
                  }), parts.path.count > 1 else { continue }
            let video = parts.queryItems?.first(where: { $0.name == "v" })
            parts.queryItems = nil
            parts.fragment = nil
            if (host == "youtube.com" || host.hasSuffix(".youtube.com")) && parts.path == "/watch" {
                guard let video, video.value?.isEmpty == false else { continue }
                parts.queryItems = [video]
            }
            return parts.url
        }
        return nil
    }
}

struct ReferenceLibrary {
    let root: URL
    private let files = FileManager.default

    static func shared() throws -> ReferenceLibrary {
        guard var bundle = Bundle.main.bundleIdentifier else { throw ReferenceError("Неизвестный пакет.") }
        if Bundle.main.bundleURL.pathExtension == "appex" {
            bundle = String(bundle.dropLast(".share".count))
        }
        guard let container = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: "group." + bundle)
        else { throw ReferenceError("Проверьте настройку App Groups в обоих пакетах.") }
        return ReferenceLibrary(root: container.appendingPathComponent("References", isDirectory: true))
    }

    private func folder(_ id: UUID) -> URL { root.appendingPathComponent(id.uuidString, isDirectory: true) }

    func movieURL(_ reference: VideoReference) -> URL? {
        reference.movie.map { folder(reference.id).appendingPathComponent("video." + $0.rawValue) }
    }

    private func prepare() throws {
        try files.createDirectory(at: root, withIntermediateDirectories: true)
        var directory = root
        var attributes = URLResourceValues()
        attributes.isExcludedFromBackup = true
        try directory.setResourceValues(attributes)
    }

    func list() throws -> [VideoReference] {
        try prepare()
        return try files.contentsOfDirectory(at: root, includingPropertiesForKeys: nil).compactMap { dir in
            guard let id = UUID(uuidString: dir.lastPathComponent),
                  let data = try? Data(contentsOf: dir.appendingPathComponent("reference.json")),
                  let item = try? JSONDecoder().decode(VideoReference.self, from: data), item.id == id,
                  item.link.map({ VideoReference.socialLink(in: $0.absoluteString) == $0 }) ?? true
            else { return nil }
            return item
        }.sorted { $0.created > $1.created }
    }

    func save(_ item: VideoReference) throws {
        let path = folder(item.id).appendingPathComponent("reference.json")
        try JSONEncoder().encode(item).write(to: path, options: .atomic)
    }

    func remove(_ item: VideoReference) throws { try files.removeItem(at: folder(item.id)) }

    @discardableResult
    func add(text: String = "", video: URL? = nil, consent: Bool) async throws -> VideoReference {
        guard consent else { throw ReferenceError("Подтвердите право сохранить материал.") }
        let link = VideoReference.socialLink(in: text)
        guard link != nil || video != nil else {
            throw ReferenceError("Нужна HTTPS-ссылка на Instagram, TikTok или YouTube либо файл видео.")
        }
        let item = VideoReference(id: UUID(), created: Date(), link: link)
        try prepare()
        try files.createDirectory(at: folder(item.id), withIntermediateDirectories: false)
        do {
            if let video { return try await attach(video, to: item, consent: consent) }
            try save(item)
            return item
        } catch {
            try? remove(item)
            throw error
        }
    }

    static func format(_ source: URL) throws -> VideoReference.Movie {
        guard source.isFileURL, let movie = VideoReference.Movie(rawValue: source.pathExtension.lowercased()) else {
            throw ReferenceError("Выберите локальный файл MOV, MP4 или M4V.")
        }
        let values = try source.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey])
        guard values.isRegularFile == true, values.isSymbolicLink != true, let size = values.fileSize,
              size > 0, size <= 512 * 1024 * 1024 else {
            throw ReferenceError("Выберите непустое видео до 512 МБ.")
        }
        return movie
    }

    static func asset(_ url: URL) -> AVURLAsset {
        AVURLAsset(url: url, options: [AVURLAssetReferenceRestrictionsKey: AVAssetReferenceRestrictions.forbidAll.rawValue])
    }

    func attach(_ source: URL, to item: VideoReference, consent: Bool) async throws -> VideoReference {
        guard consent, item.movie == nil else { throw ReferenceError("Проверьте права на видео и референс.") }
        var updated = item
        updated.movie = try Self.format(source)
        guard let target = movieURL(updated) else { throw ReferenceError("Неверное имя видео.") }
        try files.copyItem(at: source, to: target)
        do {
            let media = Self.asset(target)
            guard try await media.load(.isPlayable), try await !media.load(.hasProtectedContent),
                  try await !media.loadTracks(withMediaType: .video).isEmpty else {
                throw ReferenceError("Это видео недоступно для редактирования.")
            }
            try Task.checkCancellation()
            // The manifest is committed last. Readers never see a partially copied movie.
            try save(updated)
            return updated
        } catch {
            try? files.removeItem(at: target)
            throw error
        }
    }
}
