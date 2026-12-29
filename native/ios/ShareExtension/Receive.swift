import Foundation
import UniformTypeIdentifiers

extension ReferenceLibrary {
    func receive(_ items: [NSExtensionItem], consent: Bool) async throws {
        guard consent else { throw ReferenceError("Подтвердите право сохранить материал.") }
        let providers = items.flatMap { $0.attachments ?? [] }
        let movies = providers.filter { $0.hasItemConformingToTypeIdentifier(UTType.movie.identifier) }
        guard movies.count <= 1 else { throw ReferenceError("Отправьте одно видео за раз.") }
        if let movie = movies.first {
            let video = try await temporaryMovie(from: movie)
            defer { try? FileManager.default.removeItem(at: video) }
            try await add(video: video, consent: consent)
            return
        }
        for kind in [UTType.url, .plainText] {
            for provider in providers where provider.hasItemConformingToTypeIdentifier(kind.identifier) {
                guard let value = try? await provider.loadItem(forTypeIdentifier: kind.identifier),
                      let text = Self.text(value), VideoReference.socialLink(in: text) != nil else { continue }
                try await add(text: text, consent: consent)
                return
            }
        }
        let caption = items.compactMap { $0.attributedContentText?.string }.joined(separator: "\n")
        try await add(text: caption, consent: consent)
    }

    private static func text(_ value: NSSecureCoding) -> String? {
        if let url = value as? URL { return url.absoluteString }
        if let data = value as? Data { return String(data: data, encoding: .utf8) }
        if let text = value as? NSAttributedString { return text.string }
        return value as? String
    }

    private func temporaryMovie(from provider: NSItemProvider) async throws -> URL {
        try await withCheckedThrowingContinuation { continuation in
            provider.loadFileRepresentation(forTypeIdentifier: UTType.movie.identifier) { source, error in
                do {
                    if let error { throw error }
                    guard let source else { throw ReferenceError("Не удалось прочитать видео.") }
                    let ext = try Self.format(source)
                    // The provider may delete its file as soon as this callback returns.
                    let copy = URL.temporaryDirectory.appendingPathComponent(UUID().uuidString)
                        .appendingPathExtension(ext.rawValue)
                    try FileManager.default.copyItem(at: source, to: copy)
                    continuation.resume(returning: copy)
                } catch { continuation.resume(throwing: error) }
            }
        }
    }
}
