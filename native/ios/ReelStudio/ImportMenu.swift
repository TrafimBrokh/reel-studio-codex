import AVFoundation
import PhotosUI
import SwiftUI
import UniformTypeIdentifiers

struct PickedMovie: Transferable {
    let url: URL

    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(importedContentType: .movie) { file in
            let destination = URL.temporaryDirectory.appendingPathComponent(UUID().uuidString)
                .appendingPathExtension(file.file.pathExtension)
            try FileManager.default.copyItem(at: file.file, to: destination)
            return PickedMovie(url: destination)
        }
    }
}

struct ImportMenu: View {
    @ObservedObject var editor: Editor
    @State private var selection = [PhotosPickerItem]()
    @State private var files = false
    @State private var search = false
    @State private var references = false

    var body: some View {
        HStack(spacing: 8) {
            PhotosPicker(selection: $selection, selectionBehavior: .ordered, matching: .videos) {
                Label("Фото", systemImage: "photo.on.rectangle")
            }
            Button("Поиск", systemImage: "magnifyingglass") {
                editor.player.pause()
                search = true
            }
            Button("Файлы", systemImage: "folder") { files = true }
        }
        .buttonStyle(.bordered)
        .onChange(of: selection) { _, items in
            guard !items.isEmpty else { return }
            selection = []
            editor.perform("Импорт из Фото") {
                for item in items {
                    guard let movie = try await item.loadTransferable(type: PickedMovie.self) else {
                        throw EditorError("Видео недоступно.")
                    }
                    try await editor.addMovie(movie.url, temporary: true)
                }
            }
        }
        .sheet(isPresented: $search) {
            PhotoSearch { url in
                guard editor.busy == nil else {
                    try? FileManager.default.removeItem(at: url)
                    editor.message = "Дождитесь завершения операции и повторите импорт."
                    return
                }
                editor.perform("Импорт из Фото") {
                    try await editor.addMovie(url, temporary: true)
                }
            }
        }
        .fileImporter(isPresented: $files, allowedContentTypes: [.movie], allowsMultipleSelection: true) { result in
            editor.perform("Импорт видео") {
                for url in try result.get() { try await editor.addMovie(url) }
            }
        }
        Button("Референсы", systemImage: "tray.and.arrow.down") {
            editor.player.pause()
            references = true
        }
        .sheet(isPresented: $references) {
            ReferenceInbox(editor: editor)
        }
    }
}
