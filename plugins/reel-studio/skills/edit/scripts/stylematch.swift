// Return the most prominent text rectangle in each sample, without the words.
import Foundation
import Vision

func measure(_ path: String) throws -> [Double] {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false
    try VNImageRequestHandler(url: URL(fileURLWithPath: path), options: [:]).perform([request])
    let boxes = (request.results ?? []).map { $0.boundingBox }
        .filter { $0.width > 0.12 && $0.height > 0.012 && $0.height < 0.28 }
    guard let box = boxes.max(by: { $0.width * $0.height < $1.width * $1.height }) else { return [] }
    return [Double(box.midX), Double(1 - box.midY), Double(box.height), Double(box.width)]
}

do {
    let paths = try JSONDecoder().decode([String].self, from: FileHandle.standardInput.readDataToEndOfFile())
    let boxes = try paths.map { path in try autoreleasepool { try measure(path) } }
    FileHandle.standardOutput.write(try JSONEncoder().encode(boxes))
} catch {
    FileHandle.standardError.write(Data("Text analysis failed: \(error)\n".utf8))
    exit(1)
}
