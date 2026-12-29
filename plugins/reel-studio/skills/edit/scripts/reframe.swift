import Foundation
import Vision

@main
struct FaceLocations {
    static func main() {
        do {
            try readFrames { image, _ in
                let request = VNDetectFaceRectanglesRequest()
                try VNImageRequestHandler(cgImage: image, options: [:]).perform([request])
                return (request.results ?? []).map { rectangle($0.boundingBox, $0.confidence) }
            }
        } catch {
            fputs("Vision error: \(error.localizedDescription)\n", stderr)
            exit(2)
        }
    }
}
