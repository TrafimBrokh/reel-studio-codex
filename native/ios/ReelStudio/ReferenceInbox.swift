import AVKit
import SwiftUI
import UniformTypeIdentifiers

struct ReferenceInbox: View {
    @ObservedObject var editor: Editor
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    @State private var library: ReferenceLibrary?
    @State private var entries = [VideoReference]()
    @State private var text = ""
    @State private var problem: String?
    @State private var consent = false

    var body: some View {
        NavigationStack {
            List {
                Section {
                    TextField("Ссылка на ролик", text: $text)
                        .autocorrectionDisabled().textInputAutocapitalization(.never).keyboardType(.URL)
                    Toggle("У меня есть право сохранить ссылку", isOn: $consent)
                    Button("Добавить ссылку") {
                        guard let library else { return }
                        Task {
                            do {
                                try await library.add(text: text, consent: consent)
                                text = ""
                                consent = false
                                refresh()
                            } catch { problem = error.localizedDescription }
                        }
                    }.disabled(!consent || text.isEmpty || library == nil)
                } footer: {
                    Text("Instagram, TikTok или YouTube. Сохраняется ссылка без скачивания видео. Чтобы передать видеофайл, выберите «Поделиться» → Reel Studio.")
                }
                if let problem { Text(problem).foregroundStyle(.red) }
                if let library {
                    Section {
                        ForEach(entries) { item in
                            NavigationLink {
                                ReferenceDetail(editor: editor, library: library, item: item, close: { dismiss() })
                            } label: {
                                Label {
                                    VStack(alignment: .leading) {
                                        Text(item.link?.absoluteString ?? "Видео").lineLimit(2)
                                        if !item.notes.isEmpty { Text(item.notes).lineLimit(1) }
                                        Text(item.created.formatted()).font(.caption).foregroundStyle(.secondary)
                                    }
                                } icon: { Image(systemName: item.movie == nil ? "link" : "film") }
                            }
                        }
                        if entries.isEmpty { Text("Здесь появятся сохранённые референсы.") }
                    } header: {
                        Text("На этом iPhone")
                    } footer: {
                        Text("Библиотека сохранится при сбросе черновика. Для удаления откройте референс.")
                    }
                }
            }
            .navigationTitle("Референсы")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Закрыть") { dismiss() } }
            .onAppear(perform: refresh)
            .onChange(of: phase) { _, value in if value == .active { refresh() } }
            .refreshable { refresh() }
        }
    }

    private func refresh() {
        do {
            let store = try ReferenceLibrary.shared()
            entries = try store.list()
            library = store
            problem = nil
        } catch { problem = error.localizedDescription }
    }
}

private struct ReferenceDetail: View {
    @ObservedObject var editor: Editor
    let library: ReferenceLibrary
    @State var item: VideoReference
    let close: () -> Void
    @Environment(\.dismiss) private var back
    @State private var player: AVPlayer?
    @State private var problem: String?
    @State private var importing = false
    @State private var picking = false
    @State private var consent = false
    @State private var removing = false

    var body: some View {
        Form {
            if let url = item.link { Link(url.absoluteString, destination: url) }
            if let video = library.movieURL(item) {
                Section {
                    VideoPlayer(player: player).frame(height: 240)
                        .task(id: video) {
                            player = AVPlayer(playerItem: AVPlayerItem(asset: ReferenceLibrary.asset(video)))
                        }
                        .onDisappear { player?.pause() }
                    Button("Добавить копию в монтаж") {
                        guard save() else { return }
                        player?.pause()
                        close()
                        editor.perform("Импорт из референсов") { try await editor.addMovie(video) }
                    }
                    ShareLink(item: video) { Label("Поделиться видео", systemImage: "square.and.arrow.up") }
                }
            } else {
                Section("Своя копия видео") {
                    Toggle("У меня есть право использовать видео", isOn: $consent)
                    Button("Прикрепить из файлов") { picking = true }.disabled(!consent)
                    if importing { ProgressView("Копирование") }
                }
            }
            Section("Стиль вручную") {
                TextField("Темп, титры, цвет и другие заметки", text: $item.notes, axis: .vertical)
                    .lineLimit(2...5)
                Picker("Эффект", selection: Binding(
                    get: { Look.Effect(rawValue: item.effect ?? "") ?? .none },
                    set: { item.effect = $0.rawValue }
                )) {
                    ForEach(Look.Effect.allCases, id: \.self) { Text($0.rawValue) }
                }
                LabeledContent("Экспозиция") { Slider(value: $item.exposure, in: -2...2) }
                Button("Сохранить стиль и заметки") { if save() { back() } }
                if let i = editor.index {
                    Button("Применить эффект и экспозицию к клипу \(i + 1)") {
                        guard save() else { return }
                        var timeline = editor.timeline
                        var look = timeline.clips[i].look ?? Look()
                        look.effect = Look.Effect(rawValue: item.effect ?? "") ?? .none
                        look.exposure = item.exposure
                        timeline.clips[i].look = look
                        editor.apply(timeline)
                        close()
                    }
                }
            }
            Button("Удалить референс", role: .destructive) { removing = true }
        }
        .navigationTitle("Референс")
        .navigationBarTitleDisplayMode(.inline)
        .disabled(importing)
        .navigationBarBackButtonHidden(importing)
        .interactiveDismissDisabled(importing)
        .confirmationDialog("Удалить референс с iPhone? Копии в монтаже сохранятся.",
                            isPresented: $removing, titleVisibility: .visible) {
            Button("Удалить", role: .destructive) {
                do {
                    player?.pause()
                    try library.remove(item)
                    back()
                } catch { problem = error.localizedDescription }
            }
        }
        .alert("Референс", isPresented: Binding(get: { problem != nil }, set: { if !$0 { problem = nil } })) {
            Button("Закрыть") {}
        } message: { Text(problem ?? "") }
        .fileImporter(isPresented: $picking, allowedContentTypes: [.movie]) { result in
            importing = true
            Task {
                defer { importing = false }
                do {
                    let source = try result.get()
                    let scoped = source.startAccessingSecurityScopedResource()
                    defer { if scoped { source.stopAccessingSecurityScopedResource() } }
                    item = try await library.attach(source, to: item, consent: consent)
                } catch { problem = error.localizedDescription }
            }
        }
    }

    private func save() -> Bool {
        do { try library.save(item); return true }
        catch { problem = error.localizedDescription; return false }
    }
}
