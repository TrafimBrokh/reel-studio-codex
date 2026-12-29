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

    var body: some View {
        HStack(spacing: 16) {
            PhotosPicker(selection: $selection, selectionBehavior: .ordered, matching: .videos) {
                Label("Фото", systemImage: "photo.on.rectangle")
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
        .fileImporter(isPresented: $files, allowedContentTypes: [.movie], allowsMultipleSelection: true) { result in
            editor.perform("Импорт видео") {
                for url in try result.get() { try await editor.addMovie(url) }
            }
        }
    }
}
