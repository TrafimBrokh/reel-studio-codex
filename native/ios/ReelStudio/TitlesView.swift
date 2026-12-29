import SwiftUI

struct TitlesView: View {
    @ObservedObject var editor: Editor
    @Environment(\.dismiss) private var dismiss
    @State private var draft: Title?
    @State private var auto = false

    var body: some View {
        NavigationStack {
            List {
                Button("Титр у курсора", systemImage: "plus") {
                    let end = editor.timeline.duration
                    let start = min(editor.position, max(0, end - 0.1))
                    draft = Title(start: start, end: min(end, start + 2.5))
                }
                Button("Автосубтитры", systemImage: "captions.bubble") { auto = true }
                Section("Титры и субтитры") {
                    ForEach(editor.timeline.titles ?? []) { title in
                        Button {
                            draft = title
                        } label: {
                            VStack(alignment: .leading) {
                                Text(title.text).foregroundStyle(.primary)
                                Text(String(format: "%.2f – %.2f с", title.start, title.end))
                                    .font(.caption).foregroundStyle(.secondary)
                                if title.start >= editor.timeline.duration {
                                    Text("За пределами ролика").foregroundStyle(.orange)
                                }
                            }
                        }.swipeActions {
                            Button("Удалить", role: .destructive) {
                                var value = editor.timeline
                                value.titles?.removeAll { $0.id == title.id }
                                editor.apply(value)
                            }
                        }
                    }
                }
            }
            .navigationTitle("Текст")
            .toolbar { Button("Готово") { dismiss() } }
        }
        .sheet(isPresented: $auto) { CaptionsView(editor: editor) }
        .sheet(item: $draft) { original in
            TitleDetail(title: original, duration: editor.timeline.duration) { changed in
                var value = editor.timeline
                value.titles = ((value.titles ?? []).filter { $0.id != changed.id } + [changed])
                    .sorted { $0.start < $1.start }
                editor.apply(value)
            }
        }
    }
}

private struct TitleDetail: View {
    @Environment(\.dismiss) private var dismiss
    @State var title: Title
    let duration: Double
    let save: (Title) -> Void

    var body: some View {
        NavigationStack {
            Form {
                TextField("Введите текст", text: $title.text, axis: .vertical)
                    .lineLimit(2...6)
                Text("\(title.text.count) / 140").foregroundStyle(.secondary)
                Section("На таймлайне") {
                    Text(String(format: "Начало  %.2f с", title.start))
                    Slider(value: $title.start, in: 0...max(0.001, title.end - 0.05))
                    Text(String(format: "Конец  %.2f с", title.end))
                    Slider(value: $title.end, in: min(duration - 0.001, title.start + 0.05)...duration)
                }
                LabeledContent("Размер") { Slider(value: $title.size, in: 0.03...0.1) }
                LabeledContent("Сверху") { Slider(value: $title.y) }
            }
            .onAppear {
                title.end = min(duration, max(0.05, title.end))
                title.start = min(title.start, title.end - 0.05)
            }
            .navigationTitle("Титр")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                Button("Сохранить") { save(title); dismiss() }
                    .disabled(title.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ||
                              title.text.count > 140 || title.end <= title.start)
            }
        }
    }
}
