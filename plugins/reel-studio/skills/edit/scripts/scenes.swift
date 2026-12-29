// Local Vision batch. stdin is a JSON array of frame paths. No network or app access.
import Foundation
import Vision

struct Visual: Encodable {
    let labels: [String]
    let ocr: String
    let vector: String
    let revision: Int
}

func analyze(_ path: String, languages: [String]) throws -> Visual {
    let classifier = VNClassifyImageRequest()
    let ocr = VNRecognizeTextRequest()
    ocr.recognitionLevel = .accurate
    ocr.recognitionLanguages = languages
    if #available(macOS 13, *) {
        ocr.automaticallyDetectsLanguage = true
    }
    let faces = VNDetectFaceRectanglesRequest()
    let feature = VNGenerateImageFeaturePrintRequest()
    let handler = VNImageRequestHandler(url: URL(fileURLWithPath: path), options: [:])
    try handler.perform([classifier, faces, ocr, feature])
    var labels = (classifier.results ?? [])
        .filter { $0.confidence >= 0.1 }
        .prefix(10)
        .map { $0.identifier }
    if !(faces.results ?? []).isEmpty {
        labels.append("face")
        if !labels.contains("people") { labels.append("people") }
    }
    let words = (ocr.results ?? []).compactMap { $0.topCandidates(1).first?.string }
    var vector = ""
    if let image = feature.results?.first, image.elementType == .float {
        vector = image.data.base64EncodedString()
    }
    return Visual(labels: labels, ocr: words.joined(separator: " "),
                  vector: vector, revision: feature.revision)
}

do {
    let paths = try JSONDecoder().decode([String].self, from: FileHandle.standardInput.readDataToEndOfFile())
    var languages = ["en-US"]
    if #available(macOS 12, *), try VNRecognizeTextRequest().supportedRecognitionLanguages().contains("ru-RU") {
        languages.insert("ru-RU", at: 0)
    }
    let results = try paths.map { path in
        try autoreleasepool { try analyze(path, languages: languages) }
    }
    FileHandle.standardOutput.write(try JSONEncoder().encode(results))
} catch {
    FileHandle.standardError.write(Data("Vision failed: \(error)\n".utf8))
    exit(1)
}
