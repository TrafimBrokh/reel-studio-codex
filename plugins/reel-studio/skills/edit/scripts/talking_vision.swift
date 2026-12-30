// Read local frame paths from stdin. Only face geometry and detector status leave this worker.
import Foundation
import ImageIO
import Vision

struct Observation: Encodable {
    let faces: [[String: Double]]
    var error: String? = nil
}

func observe(_ path: String) -> Observation {
    let url = URL(fileURLWithPath: path)
    let options: [CFString: Any] = [
        kCGImageSourceCreateThumbnailFromImageAlways: true,
        kCGImageSourceCreateThumbnailWithTransform: true,
        kCGImageSourceThumbnailMaxPixelSize: 1280
    ]
    guard (try? url.resourceValues(forKeys: [.isRegularFileKey]))?.isRegularFile == true,
          let source = CGImageSourceCreateWithURL(url as CFURL, nil),
          let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary)
    else { return Observation(faces: [], error: "Could not read the sampled frame") }

    let request = VNDetectFaceRectanglesRequest()
    do {
        try VNImageRequestHandler(cgImage: image, options: [:]).perform([request])
    } catch {
        return Observation(faces: [], error: "Apple Vision could not inspect the frame")
    }
    guard let detections = request.results else {
        return Observation(faces: [], error: "Apple Vision returned no result")
    }
    let bounds = CGRect(x: 0, y: 0, width: 1, height: 1)
    var faces = [[String: Double]]()
    for detection in detections {
        let box = detection.boundingBox.intersection(bounds)
        guard !box.isEmpty, detection.confidence.isFinite else {
            return Observation(faces: [], error: "Invalid Apple Vision face observation")
        }
        // Convert Vision's bottom-left origin to the editor's top-left origin.
        faces.append(["x": Double(box.minX), "y": Double(1 - box.maxY),
                      "w": Double(box.width), "h": Double(box.height),
                      "confidence": Double(detection.confidence)])
    }
    return Observation(faces: faces)
}

let input = FileHandle.standardInput.readDataToEndOfFile()
let paths = try JSONDecoder().decode([String].self, from: input)
let rows = paths.map { path in autoreleasepool { observe(path) } }
FileHandle.standardOutput.write(try JSONEncoder().encode(rows))
