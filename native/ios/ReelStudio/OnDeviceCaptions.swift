import Speech
import SwiftUI

enum OnDeviceCaptions {
    static func make(source: CaptionSource, store: DraftStore, language: String) async throws -> [Title] {
        let status = await withCheckedContinuation { continuation in
            SFSpeechRecognizer.requestAuthorization { continuation.resume(returning: $0) }
        }
        guard status == .authorized else {
            throw EditorError("Разрешите распознавание речи в настройках iPhone.")
        }
        guard let recognizer = SFSpeechRecognizer(locale: Locale(identifier: language)),
              recognizer.supportsOnDeviceRecognition, recognizer.isAvailable else {
            throw EditorError("Локальное распознавание для этого языка недоступно на устройстве.")
        }
        var titles = [Title]()
        try await source.chunks(store: store) { file, offset, length in
            let words = try await transcribe(file, using: recognizer)
            titles += SpokenWord.titles(words, offset: offset, length: length)
        }
        guard !titles.isEmpty else { throw EditorError("Не удалось распознать речь.") }
        return titles
    }

    private static func transcribe(_ file: URL, using recognizer: SFSpeechRecognizer) async throws -> [SpokenWord] {
        let request = SFSpeechURLRecognitionRequest(url: file)
        request.requiresOnDeviceRecognition = true
        request.shouldReportPartialResults = false
        let stream = AsyncThrowingStream<[SpokenWord], Error> { continuation in
            let job = recognizer.recognitionTask(with: request) { result, error in
                if let result, result.isFinal {
                    let words = result.bestTranscription.segments.map {
                        SpokenWord(text: $0.substring, start: $0.timestamp, duration: $0.duration)
                    }
                    continuation.yield(words)
                    continuation.finish()
                } else if let error {
                    continuation.finish(throwing: error)
                }
            }
            let timeout = Task {
                try await Task.sleep(for: .seconds(90))
                continuation.finish(throwing: EditorError("Распознавание заняло слишком много времени."))
            }
            continuation.onTermination = { _ in
                timeout.cancel()
                job.cancel()
            }
        }
        for try await words in stream { return words }
        throw CancellationError()
    }
}

struct CaptionsView: View {
    @ObservedObject var editor: Editor
    @Environment(\.dismiss) private var dismiss
    @State private var choice: UUID?
    @State private var language = "ru-RU"
    @State private var task: Task<Void, Never>?
    @State private var problem: String?

    private var sources: [CaptionSource] { CaptionSource.choices(editor.timeline) }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Picker("Источник", selection: $choice) {
                        ForEach(sources) { source in
                            Text(source.label).tag(Optional(source.id))
                        }
                    }
                    Picker("Язык", selection: $language) {
                        Text("Русский").tag("ru-RU")
                        Text("English (UK)").tag("en-GB")
                        Text("English (US)").tag("en-US")
                        Text("Українська").tag("uk-UA")
                        Text("Deutsch").tag("de-DE")
                        Text("Español").tag("es-ES")
                        Text("Français").tag("fr-FR")
                    }
                } footer: {
                    Text("Используется выбранный исходник до сведения. Новые субтитры добавятся к существующим. Распознавание работает только на устройстве при наличии языковой модели.")
                }
                .disabled(task != nil)
                if let problem { Text(problem).foregroundStyle(.orange) }
                if let task {
                    ProgressView("Распознавание речи")
                    Button("Остановить", role: .destructive) { task.cancel() }
                } else {
                    Button("Добавить субтитры") { generate() }.disabled(choice == nil)
                }
            }
            .navigationTitle("Автосубтитры")
            .navigationBarTitleDisplayMode(.inline)
        }
        .onAppear { choice = editor.focus ?? sources.first?.id }
        .onDisappear { task?.cancel() }
        .interactiveDismissDisabled(task != nil)
    }

    private func generate() {
        guard let source = sources.first(where: { $0.id == choice }) else { return }
        problem = nil
        task = Task {
            defer { task = nil }
            do {
                let added = try await OnDeviceCaptions.make(source: source, store: editor.store, language: language)
                try Task.checkCancellation()
                var value = editor.timeline
                value.titles = ((value.titles ?? []) + added).sorted { $0.start < $1.start }
                editor.apply(value)
                dismiss()
            } catch {
                if !Task.isCancelled { problem = error.localizedDescription }
            }
        }
    }
}
