import Foundation
import Vision

// Emit a single prominent head per frame. Leave missing pose estimates missing.
@main
struct TakePose {
    static func main() {
        do {
            try readFrames { image, _ in
                let request = VNDetectFaceRectanglesRequest()
                if #available(macOS 12, *) {
                    request.revision = VNDetectFaceRectanglesRequestRevision3
                }
                try VNImageRequestHandler(cgImage: image, options: [:]).perform([request])
                let faces = (request.results ?? []).filter {
                    $0.confidence >= 0.5 && $0.boundingBox.width * $0.boundingBox.height >= 0.01
                }.sorted {
                    $0.boundingBox.width * $0.boundingBox.height > $1.boundingBox.width * $1.boundingBox.height
                }
                guard let face = faces.first, let yaw = face.yaw else { return [] }
                let box = face.boundingBox
                if faces.count > 1 {
                    let other = faces[1].boundingBox
                    if other.width * other.height >= 0.6 * box.width * box.height { return [] }
                }
                var head = [Double(box.midX), Double(box.midY), Double(box.width), Double(box.height),
                            yaw.doubleValue * 180 / .pi]
                if #available(macOS 12, *), let pitch = face.pitch {
                    head.append(pitch.doubleValue * 180 / .pi)
                }
                return [head]
            }
        } catch {
            fputs("Take pose analysis failed\n", stderr)
            exit(2)
        }
    }
}
