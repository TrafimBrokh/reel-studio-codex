import Foundation
import Vision

@main
struct ObjectTracker {
    static func main() {
        do {
            let inputs = CommandLine.arguments.dropFirst(3).compactMap(Double.init)
            guard inputs.count == 4 else { throw VisionFailure("Expected x y width height") }
            let seed = CGRect(x: inputs[0], y: 1-inputs[1]-inputs[3], width: inputs[2], height: inputs[3])
            let request = VNTrackObjectRequest(detectedObjectObservation: VNDetectedObjectObservation(boundingBox: seed))
            request.trackingLevel = .accurate
            let sequence = VNSequenceRequestHandler()
            try readFrames { image, frame in
                try sequence.perform([request], on: image)
                guard let hit = request.results?.first as? VNDetectedObjectObservation else {
                    throw VisionFailure("Object lost at frame \(frame). Choose a shorter continuous shot.")
                }
                request.inputObservation = hit
                return [frame == 0 ? rectangle(seed, 1) : rectangle(hit.boundingBox, hit.confidence)]
            }
        } catch {
            fputs("Vision error: \(error.localizedDescription)\n", stderr)
            exit(2)
        }
    }
}
