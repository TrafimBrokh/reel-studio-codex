// Feed only normalized geometry back to Python. Never emit OCR strings.
import Foundation
import Vision

@main
struct ReviewFaces {
    static func main() {
        do {
            try readFrames { image, _ in
                let faces = VNDetectFaceRectanglesRequest()
                let handler = VNImageRequestHandler(cgImage: image, options: [:])
                try handler.perform([faces])
                let boxes = (faces.results ?? []).filter { $0.confidence >= 0.5 }
                guard !boxes.isEmpty else { return [] }
                var rows = boxes.map { rectangle($0.boundingBox, $0.confidence) }
                let text = VNRecognizeTextRequest()
                text.recognitionLevel = .fast
                text.usesLanguageCorrection = false
                text.minimumTextHeight = 0.025
                try handler.perform([text])
                for hit in text.results ?? [] {
                    guard let best = hit.topCandidates(1).first, best.confidence >= 0.5 else { continue }
                    // Six values denote a text line, five values denote a face.
                    rows.append(rectangle(hit.boundingBox, best.confidence) + [1])
                }
                return rows
            }
        } catch {
            fputs("Vision frame review failed: \(error.localizedDescription)\n", stderr)
            exit(2)
        }
    }
}
