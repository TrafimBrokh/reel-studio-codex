import SwiftUI
import Photos
import AVFoundation
import Vision

private struct PhotoHit: Identifiable {
    let id: String
    let preview: UIImage
    let created: Date?
    let duration: TimeInterval
}

/// One reader per search keeps the order stable across pages. Frame decoding,
/// classification and text recognition run off the main actor, one video at a time.
private actor PhotoReader {
    private let query: PhotoSearchQuery
    private var videos: PHFetchResult<PHAsset>?

    init(_ query: PhotoSearchQuery) {
        self.query = query
    }

    func fetch() -> Int {
        let options = PHFetchOptions()
        options.includeHiddenAssets = false
        options.sortDescriptors = [NSSortDescriptor(key: "creationDate", ascending: false)]
        if let dates = query.dates {
            options.predicate = NSPredicate(format: "creationDate >= %@ AND creationDate < %@",
                                            dates.lowerBound as NSDate, dates.upperBound as NSDate)
        }
        let result = PHAsset.fetchAssets(with: .video, options: options)
        videos = result
        return result.count
    }

    private func localOptions() -> PHVideoRequestOptions {
        let options = PHVideoRequestOptions()
        options.isNetworkAccessAllowed = false
        options.version = .current
        options.deliveryMode = .highQualityFormat
        return options
    }

    private func recognize(_ image: CGImage) throws -> Set<String> {
        let labels = VNClassifyImageRequest()
        let text = VNRecognizeTextRequest()
        text.recognitionLevel = .accurate
        let supported = try text.supportedRecognitionLanguages()
        let languages = ["ru-RU", "en-US"].filter { supported.contains($0) }
        if !languages.isEmpty { text.recognitionLanguages = languages }
        try VNImageRequestHandler(cgImage: image).perform([labels, text])
        let tags = (labels.results ?? []).filter { $0.confidence >= 0.2 }.map(\.identifier)
        let lines = (text.results ?? []).compactMap { $0.topCandidates(1).first?.string }
        return Set(tags.flatMap(PhotoSearchQuery.words) + lines.flatMap(PhotoSearchQuery.printedWords))
    }

    /// A nil result is a non-match. Unavailable clips and decode failures count as skipped.
    func examine(_ index: Int) async throws -> PhotoHit? {
        try Task.checkCancellation()
        guard let videos, index < videos.count else { throw CocoaError(.fileReadUnknown) }
        let video = videos.object(at: index)
        let source: AVAsset? = await withCheckedContinuation { reply in
            PHImageManager.default().requestAVAsset(forVideo: video, options: localOptions()) {
                asset, _, _ in reply.resume(returning: asset)
            }
        }
        guard let source else { throw CocoaError(.fileReadUnknown) }

        let generator = AVAssetImageGenerator(asset: source)
        generator.appliesPreferredTrackTransform = true
        generator.maximumSize = CGSize(width: 720, height: 720)
        generator.requestedTimeToleranceBefore = CMTime(value: 1, timescale: 5)
        generator.requestedTimeToleranceAfter = generator.requestedTimeToleranceBefore
        let samples = query.needsVision ? [0.5, 0.12, 0.88] : [0.5]
        var evidence = Set<String>()
        var processed = false
        for fraction in samples {
            try Task.checkCancellation()
            let time = CMTime(seconds: video.duration * fraction, preferredTimescale: 600)
            guard let frame = try? await generator.image(at: time).image else { continue }
            try Task.checkCancellation()
            if query.needsVision {
                guard let words = try? autoreleasepool(invoking: { try recognize(frame) }) else { continue }
                evidence.formUnion(words)
                guard query.matches(evidence) else {
                    processed = true
                    continue
                }
            }
            let image = UIImage(cgImage: frame)
            let preview = image.preparingThumbnail(of: CGSize(width: 180, height: 180)) ?? image
            return PhotoHit(id: video.localIdentifier, preview: preview, created: video.creationDate,
                            duration: video.duration)
        }
        if !processed { throw CocoaError(.fileReadCorruptFile) }
        return nil
    }

    /// Re-fetch the chosen identifier in case Photos permissions changed mid-search.
    func exportSelection(_ id: String) async throws -> URL {
        try Task.checkCancellation()
        guard let video = PHAsset.fetchAssets(withLocalIdentifiers: [id], options: nil).firstObject,
              video.mediaType == .video, !video.isHidden else { throw CocoaError(.fileReadNoPermission) }
        let session: AVAssetExportSession? = await withCheckedContinuation { reply in
            PHImageManager.default().requestExportSession(
                forVideo: video, options: localOptions(), exportPreset: AVAssetExportPresetHighestQuality
            ) { session, _ in reply.resume(returning: session) }
        }
        guard let session else { throw CocoaError(.fileReadUnknown) }
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".mov")
        do {
            try Task.checkCancellation()
            try await session.export(to: url, as: .mov)
            try Task.checkCancellation()
            return url
        } catch {
            try? FileManager.default.removeItem(at: url)
            throw error
        }
    }
}

struct PhotoSearch: View {
    let onImport: (URL) -> Void
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    @State private var input = ""
    @State private var job: Task<Void, Never>?
    @State private var reader: PhotoReader?
    @State private var hits: [PhotoHit] = []
    @State private var selection: String?
    @State private var total = 0
    @State private var checked = 0
    @State private var skipped = 0
    @State private var importing = false
    @State private var message = ""
    @State private var showSettings = false

    var body: some View {
        NavigationStack {
            List {
                Section {
                    TextField("Например, собака вчера", text: $input)
                        .submitLabel(.search).onSubmit(start)
                        .onChange(of: input) { clear() }
                        .disabled(importing)
                    if job == nil {
                        Button("Найти в «Фото»", systemImage: "magnifyingglass", action: start)
                    } else {
                        HStack {
                            ProgressView()
                            Text(importing ? "Импорт…" : "Поиск…")
                            Spacer()
                            Button("Остановить", action: stop)
                        }
                    }
                } footer: {
                    Text("Поиск по предметам, надписям и дате. Например, «море в прошлом месяце» или «2025-08-03». Кадры проверяются на iPhone. Видео из iCloud не скачиваются.")
                }
                if !message.isEmpty { Text(message) }
                if showSettings, let url = URL(string: UIApplication.openSettingsURLString) {
                    Link("Настроить доступ к «Фото»", destination: url)
                }
                if reader != nil {
                    Section {
                        Text("Проверено \(checked) из \(total) · Найдено \(hits.count)")
                        if skipped > 0 {
                            Text("Недоступны на устройстве или не распознаны — \(skipped)")
                                .font(.footnote).foregroundStyle(.secondary)
                        }
                        ForEach(hits) { hit in
                            Button { selection = hit.id } label: {
                                HStack {
                                    Image(uiImage: hit.preview).resizable().scaledToFit()
                                        .frame(width: 84, height: 76)
                                    VStack(alignment: .leading) {
                                        if let date = hit.created {
                                            Text(date.formatted(date: .abbreviated, time: .shortened))
                                        }
                                        Text(Duration.seconds(hit.duration).formatted(.time(pattern: .minuteSecond)))
                                            .foregroundStyle(.secondary)
                                    }
                                    Spacer()
                                    Image(systemName: selection == hit.id ? "checkmark.circle.fill" : "circle")
                                }
                            }.disabled(importing)
                        }
                        if checked < total, job == nil, let reader {
                            Button("Искать дальше") {
                                job = Task { await scanPage(reader) }
                            }
                        }
                    }
                }
            }
            .navigationTitle("Поиск видео")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Закрыть") { stop(); dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Импорт", action: importSelection).disabled(selection == nil || importing)
                }
            }
        }
        .onDisappear { clear() }
        .onChange(of: phase) { if phase == .background { clear() } }
    }

    private func stop() {
        job?.cancel()
        job = nil
        importing = false
    }

    private func clear() {
        stop()
        hits.removeAll()
        selection = nil
        reader = nil
        total = 0
        checked = 0
        skipped = 0
        message = ""
        showSettings = false
    }

    private func start() {
        clear()
        let query: PhotoSearchQuery
        do {
            query = try PhotoSearchQuery(input)
        } catch PhotoSearchQuery.Invalid.date {
            message = "Укажите одну дату в формате ГГГГ-ММ-ДД или один период."
            return
        } catch {
            message = "Введите предмет, надпись или дату."
            return
        }
        job = Task {
            let status = await PHPhotoLibrary.requestAuthorization(for: .readWrite)
            guard !Task.isCancelled else { return }
            showSettings = status == .denied || status == .limited
            guard status == .authorized || status == .limited else {
                message = "Нет доступа к медиатеке."
                job = nil
                return
            }
            if status == .limited { message = "Поиск только среди разрешённых видео." }
            let search = PhotoReader(query)
            let count = await search.fetch()
            guard !Task.isCancelled else { return }
            reader = search
            total = count
            await scanPage(search)
        }
    }

    private func scanPage(_ search: PhotoReader) async {
        let end = min(total, checked + 30)
        while checked < end {
            do {
                let hit = try await search.examine(checked)
                guard !Task.isCancelled else { return }
                if let hit { hits.append(hit) }
            } catch {
                guard !Task.isCancelled else { return }
                skipped += 1
            }
            checked += 1
        }
        if !Task.isCancelled { job = nil }
    }

    private func importSelection() {
        guard let reader, let selection else { return }
        stop()
        importing = true
        job = Task {
            do {
                let file = try await reader.exportSelection(selection)
                guard !Task.isCancelled else {
                    try? FileManager.default.removeItem(at: file)
                    return
                }
                onImport(file)
                dismiss()
            } catch {
                guard !Task.isCancelled else { return }
                message = "Импорт не удался. Проверьте доступ к видео и свободное место."
            }
            importing = false
            job = nil
        }
    }
}
