import Foundation
import UniformTypeIdentifiers

@main
struct CheckShare {
    static func rejects(_ work: () async throws -> Void) async {
        do { try await work(); fatalError("Unexpected import") }
        catch {}
    }

    static func main() async throws {
        let root = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
        let store = ReferenceLibrary(root: root.appendingPathComponent("Shared References"))
        let movie = root.appendingPathComponent("sample clip.mp4")
        let bad = root.appendingPathComponent("bad.mp4")
        try Data("invalid".utf8).write(to: bad)
        let shortcut = root.appendingPathComponent("shortcut.mov")
        try FileManager.default.createSymbolicLink(at: shortcut, withDestinationURL: movie)

        for text in ["https://youtube.com.fake.invalid/x", "http://youtu.be/test",
                     "https://example.com@youtube.com/shorts/x", "https://www.youtube.com/watch?si=abc",
                     "https://instagram.com:8000/p/x", "file:///test.mp4"] {
            precondition(VideoReference.socialLink(in: text) == nil)
        }
        let watch = "https://www.youtube.com/watch?v=abc&si=tracking#frag"
        precondition(VideoReference.socialLink(in: watch)?.absoluteString == "https://www.youtube.com/watch?v=abc")
        let link = NSExtensionItem()
        link.attachments = [NSItemProvider(object: NSURL(string: "https://www.instagram.com/reel/demo/?igsh=x")!)]
        await rejects { try await store.receive([link], consent: false) }
        await rejects { try await store.add(video: bad, consent: true) }
        await rejects { try await store.add(video: shortcut, consent: true) }
        await rejects { try await store.add(video: movie, consent: false) }
        var entries = try store.list()
        precondition(entries.isEmpty)

        try await store.receive([link], consent: true)
        entries = try store.list()
        precondition(entries.count == 1 && entries[0].link?.absoluteString == "https://www.instagram.com/reel/demo/")
        var item = entries[0]
        await rejects { _ = try await store.attach(movie, to: item, consent: false) }
        item = try await store.attach(movie, to: item, consent: true)
        await rejects { _ = try await store.attach(movie, to: item, consent: true) }
        item.notes = "Темп и яркость"
        item.effect = "Моно"
        item.exposure = -1
        try store.save(item)
        entries = try store.list()
        precondition(entries[0].notes == item.notes && entries[0].exposure == -1 && entries[0].effect == "Моно")
        let video = store.movieURL(entries[0])!
        precondition(FileManager.default.contentsEqual(atPath: movie.path, andPath: video.path))
        try store.remove(item)
        precondition(!FileManager.default.fileExists(atPath: video.path))

        let text = NSExtensionItem()
        text.attachments = [NSItemProvider(object: "Клип https://vm.tiktok.com/xyz/?tracking=1" as NSString)]
        try await store.receive([text], consent: true)
        entries = try store.list()
        precondition(entries[0].link?.absoluteString == "https://vm.tiktok.com/xyz/")
        try store.remove(entries[0])

        let media = NSExtensionItem()
        let provider = NSItemProvider()
        provider.registerFileRepresentation(forTypeIdentifier: UTType.mpeg4Movie.identifier,
                                            fileOptions: [], visibility: .all) { completion in
            completion(movie, false, nil)
            return nil
        }
        media.attachments = [provider]
        await rejects { try await store.receive([media, media], consent: true) }
        try await store.receive([media], consent: true)
        entries = try store.list()
        precondition(entries.count == 1 && entries[0].movie == .mp4)
        precondition(FileManager.default.contentsEqual(atPath: movie.path, andPath: store.movieURL(entries[0])!.path))
        try store.remove(entries[0])
        precondition(FileManager.default.fileExists(atPath: movie.path))
    }
}
