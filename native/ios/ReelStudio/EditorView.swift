import AVKit
import SwiftUI

struct EditorView: View {
    @StateObject private var editor = Editor()
    @State private var reset = false
    @State private var trimming: Clip?
    @State private var styling: Clip?
    @State private var mixing = false
    @State private var titles = false

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 16) {
                    if editor.timeline.clips.isEmpty {
                        ContentUnavailableView("Первый кадр", systemImage: "film.stack",
                            description: Text("Выберите видео в порядке монтажа. Черновик сохранится на iPhone."))
                    } else {
                        workspace
                    }
                    ImportMenu(editor: editor).disabled(editor.loadFailed)
                    if let file = editor.exported {
                        HStack {
                            ShareLink(item: file) { Label("Поделиться", systemImage: "square.and.arrow.up") }
                            Button("В Фото", systemImage: "square.and.arrow.down") { editor.saveToPhotos(file) }
                        }.buttonStyle(.borderedProminent)
                    }
                }
                .padding()
            }
            .navigationTitle("Reel Studio")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItemGroup(placement: .topBarLeading) {
                    Button("Отменить", systemImage: "arrow.uturn.backward", action: editor.undo)
                        .disabled(!editor.canUndo)
                    Button("Вернуть", systemImage: "arrow.uturn.forward", action: editor.redo)
                        .disabled(!editor.canRedo)
                }
                ToolbarItemGroup(placement: .topBarTrailing) {
                    Button("Экспорт", systemImage: "square.and.arrow.up", action: editor.export)
                        .disabled(editor.timeline.clips.isEmpty)
                    Menu {
                        Button("Новый проект", systemImage: "trash", role: .destructive) { reset = true }
                    } label: { Label("Проект", systemImage: "ellipsis.circle") }
                }
            }
        }
        .tint(.mint)
        .disabled(editor.busy != nil)
        .overlay {
            if let progress = editor.busy {
                VStack(spacing: 12) {
                    ProgressView(progress)
                    if progress != "Запись в Фото" { Button("Остановить", action: editor.cancel) }
                }.padding(32).background(.regularMaterial, in: RoundedRectangle(cornerRadius: 16))
            }
        }
        .confirmationDialog("Удалить черновик и копии материалов с iPhone?", isPresented: $reset,
                            titleVisibility: .visible) {
            Button("Удалить черновик", role: .destructive, action: editor.reset)
        }
        .alert("Reel Studio", isPresented: Binding(get: { editor.message != nil },
                                                 set: { if !$0 { editor.message = nil } })) {
            Button("Закрыть") {}
        } message: { Text(editor.message ?? "") }
        .sheet(isPresented: $titles) { TitlesView(editor: editor) }
        .sheet(isPresented: $mixing) { MixerView(editor: editor) }
        .sheet(item: $styling) { clip in
            LookView(look: clip.look ?? Look(), size: editor.timeline.format.size) { look in
                guard let i = editor.index else { return }
                var value = editor.timeline
                value.clips[i].look = look
                editor.apply(value)
            }
        }
        .sheet(item: $trimming) { clip in
            TrimView(clip: clip) { changed in
                guard let i = editor.index else { return }
                var value = editor.timeline
                value.clips[i] = changed
                editor.apply(value)
            }.presentationDetents([.medium, .large])
        }
        .task(id: editor.timeline) { await editor.refresh() }
    }

    private var workspace: some View {
        VStack(spacing: 12) {
            Picker("Формат", selection: Binding(get: { editor.timeline.format }, set: { format in
                var changed = editor.timeline
                changed.format = format
                editor.apply(changed)
            })) {
                ForEach(Format.allCases, id: \.self) { Text($0.rawValue) }
            }
            .pickerStyle(.segmented)
            VideoPlayer(player: editor.player)
                .frame(height: editor.timeline.format == .portrait ? 330 : 228)
                .background(.black, in: RoundedRectangle(cornerRadius: 12))
            if let problem = editor.previewError { Text(problem).foregroundStyle(.orange) }
            HStack {
                Text("Монтаж").font(.headline)
                Spacer()
                Text(String(format: "%.2f с", editor.timeline.duration)).monospacedDigit()
            }
            strip
            if let index = editor.index {
                operations(index)
                HStack(spacing: 20) {
                    Button("Текст", systemImage: "textformat") {
                        editor.player.pause()
                        titles = true
                    }
                    Button("Звук", systemImage: "waveform") {
                        editor.player.pause()
                        mixing = true
                    }
                    Button("Стиль", systemImage: "wand.and.stars") {
                        editor.player.pause()
                        styling = editor.timeline.clips[index]
                    }
                }
                .font(.subheadline)
            }
        }
    }

    private var strip: some View {
        ScrollViewReader { reader in
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    ForEach(Array(editor.timeline.clips.enumerated()), id: \.element.id) { index, clip in
                        Button {
                            editor.focus = clip.id
                            editor.seekToSelection()
                        } label: {
                            VStack(alignment: .leading, spacing: 6) {
                                Label("Клип \(index + 1)", systemImage: "film")
                                Text(String(format: "%.2f с", clip.duration)).monospacedDigit()
                            }
                            .font(.subheadline)
                            .padding(12)
                            .frame(minWidth: min(230, 104 + clip.duration * 3), alignment: .leading)
                            .foregroundStyle(clip.id == editor.focus ? Color.black : Color.white)
                            .background(clip.id == editor.focus ? Color.mint : Color(white: 0.18),
                                        in: RoundedRectangle(cornerRadius: 10))
                        }.id(clip.id)
                    }
                }
            }
            .onChange(of: editor.timeline.clips) { _, _ in
                if let id = editor.focus { withAnimation { reader.scrollTo(id, anchor: .center) } }
            }
        }
    }

    private func operations(_ i: Int) -> some View {
        let timeline = editor.timeline
        let clip = timeline.clips[i]
        return HStack {
            Button("Раньше", systemImage: "arrow.left") {
                var value = timeline
                value.clips.swapAt(i, i - 1)
                editor.apply(value)
            }.disabled(i == 0)
            Button("Обрезать", systemImage: "slider.horizontal.3") {
                editor.player.pause()
                trimming = clip
            }
            Button("Разрезать по курсору", systemImage: "scissors") {
                let clips = clip.split(at: editor.position - timeline.position(of: i))
                guard clips.count == 2 else {
                    editor.message = "Поставьте курсор внутри выбранного клипа, оставив не менее 0,1 с по краям."
                    return
                }
                var value = timeline
                value.clips.replaceSubrange(i...i, with: clips)
                editor.focus = clips.last?.id
                editor.apply(value)
            }
            Button("Удалить", systemImage: "trash", role: .destructive) {
                var value = timeline
                value.clips.remove(at: i)
                editor.apply(value)
            }
            Button("Позже", systemImage: "arrow.right") {
                var value = timeline
                value.clips.swapAt(i, i + 1)
                editor.apply(value)
            }.disabled(i + 1 == timeline.clips.count)
        }
        .labelStyle(.iconOnly)
        .buttonStyle(.bordered)
    }
}

struct TrimView: View {
    @Environment(\.dismiss) private var dismiss
    @State var clip: Clip
    let apply: (Clip) -> Void

    var body: some View {
        NavigationStack {
            Form {
                Section("Границы в исходнике") {
                    Text(String(format: "Начало  %.2f с", clip.start))
                    Slider(value: $clip.start, in: 0...max(0.001, clip.end - 0.1))
                    Text(String(format: "Конец  %.2f с", clip.end))
                    Slider(value: $clip.end, in: min(clip.length - 0.001, clip.start + 0.1)...clip.length)
                    Button("Весь клип") { clip.start = 0; clip.end = clip.length }
                }
                Toggle("Заполнить кадр", isOn: $clip.fill)
                Section("Громкость оригинала") {
                    Slider(value: $clip.gain, in: 0...1)
                }
            }
            .navigationTitle("Фрагмент")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                Button("Готово") { apply(clip); dismiss() }
            }
        }
    }
}
