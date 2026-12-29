import AVFoundation
import SwiftUI
import UniformTypeIdentifiers

struct MixerView: View {
    @ObservedObject var editor: Editor
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    @State private var recorder: AVAudioRecorder?
    @State private var filePicker = false
    @State private var pending = false
    @State private var problem: String?
    @State private var offset: Double

    init(editor: Editor) {
        self.editor = editor
        _offset = State(initialValue: min(editor.position, max(0, editor.timeline.duration - 0.1)))
    }

    private var last: Double { max(0.01, editor.timeline.duration - 0.1) }

    var body: some View {
        NavigationStack {
            Form {
                Section("Новая дорожка") {
                    Text(String(format: "На таймлайне с %.2f с", offset))
                    Slider(value: $offset, in: 0...last).disabled(recorder != nil)
                    if recorder == nil {
                        Button("Записать голос", systemImage: "mic.fill") { run(start) }
                        Button("Из файла", systemImage: "folder") { filePicker = true }
                    } else {
                        Button("Завершить запись", systemImage: "stop.circle.fill", role: .destructive) {
                            run(stop)
                        }
                    }
                }
                Section("Дорожки") {
                    ForEach(editor.timeline.audio ?? []) { layer in
                        VStack(alignment: .leading) {
                            HStack {
                                Text(String(format: "%@ • %.1f с", layer.title, layer.length))
                                Spacer()
                                Button("Убрать", systemImage: "trash", role: .destructive) {
                                    var value = editor.timeline
                                    value.audio?.removeAll { $0.id == layer.id }
                                    editor.apply(value)
                                }.buttonStyle(.borderless)
                            }
                            LabeledContent(String(format: "Старт %.2f с", layer.offset)) {
                                Slider(value: binding(layer, \.offset), in: 0...last)
                            }
                            LabeledContent("Уровень \(Int(layer.gain * 100))%") {
                                Slider(value: binding(layer, \.gain), in: 0...1)
                            }
                            if layer.offset >= editor.timeline.duration {
                                Text("За пределами ролика").foregroundStyle(.orange)
                            }
                        }
                    }
                    Text("Громкость исходного клипа меняется в его настройках. Звук обрезается в конце видео.")
                        .font(.footnote).foregroundStyle(.secondary)
                }.disabled(recorder != nil)
                if let problem { Text(problem).foregroundStyle(.orange) }
            }
            .navigationTitle("Звук")
            .toolbar { Button("Готово") { dismiss() }.disabled(recorder != nil) }
            .disabled(pending)
            .overlay { if pending { ProgressView() } }
        }
        .interactiveDismissDisabled(recorder != nil || pending)
        .onChange(of: phase) { _, value in
            if value == .background && recorder != nil && !pending { run(stop) }
        }
        .fileImporter(isPresented: $filePicker, allowedContentTypes: [.audio, .movie]) { result in
            run {
                let url = try result.get()
                let scoped = url.startAccessingSecurityScopedResource()
                defer { if scoped { url.stopAccessingSecurityScopedResource() } }
                try await add(editor.store.copy(url), voice: false)
            }
        }
    }

    private func binding(_ layer: AudioLayer, _ key: WritableKeyPath<AudioLayer, Double>) -> Binding<Double> {
        Binding(get: { min(layer[keyPath: key], key == \.offset ? last : 1) }, set: { new in
            var value = editor.timeline
            if let i = value.audio?.firstIndex(where: { $0.id == layer.id }) {
                value.audio?[i][keyPath: key] = new
                editor.apply(value)
            }
        })
    }

    private func run(_ operation: @escaping @MainActor () async throws -> Void) {
        problem = nil
        pending = true
        Task {
            defer { pending = false }
            do { try await operation() }
            catch { problem = error.localizedDescription }
        }
    }

    private func start() async throws {
        guard await AVAudioApplication.requestRecordPermission() else {
            throw EditorError("Разрешите доступ к микрофону в настройках iPhone.")
        }
        let session = AVAudioSession.sharedInstance()
        do {
            try session.setCategory(.playAndRecord, mode: .default, options: .defaultToSpeaker)
            try session.setActive(true)
            let url = try editor.store.url(for: UUID().uuidString + ".m4a")
            let input = try AVAudioRecorder(url: url, settings: [
                AVFormatIDKey: kAudioFormatMPEG4AAC, AVSampleRateKey: 44_100, AVNumberOfChannelsKey: 1
            ])
            guard input.record() else { throw EditorError("Запись не началась.") }
            recorder = input
        } catch {
            restoreSession()
            throw error
        }
    }

    private func stop() async throws {
        guard let input = recorder else { return }
        input.stop()
        recorder = nil
        restoreSession()
        try await add(input.url.lastPathComponent, voice: true)
    }

    private func restoreSession() {
        let session = AVAudioSession.sharedInstance()
        try? session.setActive(false, options: .notifyOthersOnDeactivation)
        try? session.setCategory(.playback)
    }

    private func add(_ name: String, voice: Bool) async throws {
        let layer = try await AudioLayer.load(name, voice: voice, offset: offset, store: editor.store)
        var value = editor.timeline
        value.audio = (value.audio ?? []) + [layer]
        editor.apply(value)
    }
}
