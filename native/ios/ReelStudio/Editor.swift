import AVFoundation
import Photos
import SwiftUI

@MainActor
final class Editor: ObservableObject {
    let store = DraftStore(root: URL.applicationSupportDirectory.appendingPathComponent("ReelStudio"))
    let player = AVPlayer()
    @Published private(set) var timeline = Timeline()
    @Published var focus: UUID?
    @Published var message: String?
    @Published var busy: String?
    @Published var exported: URL?
    @Published var previewError: String?
    @Published private(set) var loadFailed = false
    private var undoStack = [Timeline]()
    private var redoStack = [Timeline]()
    private var job: Task<Void, Never>?

    init() {
        do { timeline = try store.load() }
        catch {
            loadFailed = true
            message = "Черновик не открылся. Для нового проекта сбросьте черновик."
        }
        focus = timeline.clips.first?.id
    }

    var index: Int? { timeline.clips.firstIndex { $0.id == focus } }
    var canUndo: Bool { !undoStack.isEmpty }
    var canRedo: Bool { !redoStack.isEmpty }
    var position: Double {
        let t = player.currentTime().seconds
        return t.isFinite ? min(max(0, t), timeline.duration) : 0
    }

    func apply(_ value: Timeline) {
        guard timeline != value else { return }
        undoStack = Array(undoStack.suffix(39)) + [timeline]
        redoStack.removeAll()
        set(value)
    }

    private func set(_ value: Timeline) {
        timeline = value
        exported = nil
        if index == nil { focus = timeline.clips.first?.id }
        do { try store.save(value) }
        catch { message = "Не удалось сохранить черновик. " + error.localizedDescription }
    }

    func undo() {
        guard let value = undoStack.popLast() else { return }
        redoStack.append(timeline)
        set(value)
    }

    func redo() {
        guard let value = redoStack.popLast() else { return }
        undoStack.append(timeline)
        set(value)
    }

    func reset() {
        do {
            try store.reset()
            undoStack.removeAll()
            redoStack.removeAll()
            timeline = Timeline()
            loadFailed = false
            focus = nil
            exported = nil
        } catch { message = error.localizedDescription }
    }

    func perform(_ title: String, action: @escaping @MainActor () async throws -> Void) {
        guard job == nil else { return }
        busy = title
        player.pause()
        job = Task {
            defer { busy = nil; job = nil }
            do { try await action() }
            catch { if !Task.isCancelled { message = error.localizedDescription } }
        }
    }

    func cancel() { job?.cancel() }

    func addMovie(_ url: URL, temporary: Bool = false) async throws {
        let scoped = !temporary && url.startAccessingSecurityScopedResource()
        defer {
            if scoped { url.stopAccessingSecurityScopedResource() }
            if temporary { try? FileManager.default.removeItem(at: url) }
        }
        try Task.checkCancellation()
        let name = try await store.copy(url)
        do {
            let clip = try await Movie.inspect(name, store: store)
            try Task.checkCancellation()
            var value = timeline
            value.clips.append(clip)
            focus = clip.id
            apply(value)
        } catch {
            try? FileManager.default.removeItem(at: store.url(for: name))
            throw error
        }
    }

    func refresh() async {
        let value = timeline
        player.pause()
        previewError = nil
        guard !value.clips.isEmpty else {
            player.replaceCurrentItem(with: nil)
            return
        }
        do {
            let movie = try await Movie.make(value, store: store)
            try Task.checkCancellation()
            player.replaceCurrentItem(with: movie.playerItem())
            seekToSelection()
        } catch {
            if !Task.isCancelled {
                player.replaceCurrentItem(with: nil)
                previewError = error.localizedDescription
            }
        }
    }

    func seekToSelection() {
        let time = timeline.position(of: index ?? 0)
        player.seek(to: seconds(time), toleranceBefore: .zero, toleranceAfter: .zero)
    }

    func export() {
        perform("Экспорт MP4") { [self] in
            let url = URL.temporaryDirectory.appendingPathComponent("Reel-\(UUID()).mp4")
            let movie = try await Movie.make(timeline, store: store)
            try await movie.export(to: url)
            exported = url
        }
    }

    func saveToPhotos(_ url: URL) {
        perform("Запись в Фото") { [self] in
            let status = await PHPhotoLibrary.requestAuthorization(for: .addOnly)
            guard status == .authorized || status == .limited else {
                throw EditorError("Разрешите добавлять видео в Фото или сохраните файл через «Поделиться».")
            }
            try await PHPhotoLibrary.shared().performChanges {
                PHAssetChangeRequest.creationRequestForAssetFromVideo(atFileURL: url)
            }
            message = "Ролик сохранён в Фото."
        }
    }
}
