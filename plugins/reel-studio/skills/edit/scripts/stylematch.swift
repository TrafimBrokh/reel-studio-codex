// Measure the most prominent text rectangle in each sample.
import Foundation
import Vision

struct Line: Codable {
    let box: [Double]
    let glyphs: String
}

let compareFaces = CommandLine.arguments.contains("--glyphs")
func measure(_ path: String) throws -> Line {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false
    try VNImageRequestHandler(url: URL(fileURLWithPath: path), options: [:]).perform([request])
    let lines = (request.results ?? []).filter {
        let b = $0.boundingBox
        return b.width > 0.12 && b.height > 0.012 && b.height < 0.28
    }
    guard let line = lines.max(by: {
        $0.boundingBox.width * $0.boundingBox.height < $1.boundingBox.width * $1.boundingBox.height
    }) else { return Line(box: [], glyphs: "") }
    let b = line.boundingBox
    return Line(box: [Double(b.midX), Double(1-b.midY), Double(b.height), Double(b.width)],
                glyphs: compareFaces ? line.topCandidates(1).first?.string ?? "" : "")
}

do {
    let paths = try JSONDecoder().decode([String].self, from: FileHandle.standardInput.readDataToEndOfFile())
    let lines = try paths.map { path in try autoreleasepool { try measure(path) } }
    let encoder = JSONEncoder()
    let data = try compareFaces ? encoder.encode(lines) : encoder.encode(lines.map { $0.box })
    FileHandle.standardOutput.write(data)
} catch {
    FileHandle.standardError.write(Data("Text analysis failed: \(error)\n".utf8))
    exit(1)
}
