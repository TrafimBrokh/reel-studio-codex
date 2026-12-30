// swift cover_vision.swift IMAGE...  One result per image, in input order.
import Foundation
import ImageIO
import Vision

// Estimate the lid gap perpendicular to the longest span, allowing for head tilt.
// The ratio is a ranking hint, not a calibrated probability.
func openness(_ eye: VNFaceLandmarkRegion2D?, _ size: CGSize) -> Double? {
    guard let points = eye?.pointsInImage(imageSize: size), points.count >= 4 else { return nil }
    var axis = CGPoint.zero
    var span2: CGFloat = 0
    for a in points {
        for b in points {
            let dx = a.x - b.x, dy = a.y - b.y
            let d2 = dx * dx + dy * dy
            if d2 > span2 {
                span2 = d2
                axis = CGPoint(x: dx, y: dy)
            }
        }
    }
    guard span2 >= 36 else { return nil }
    let projections = points.map { axis.x * $0.y - axis.y * $0.x }
    guard let low = projections.min(), let high = projections.max() else { return nil }
    let ratio = (high - low) / span2
    return ratio.isFinite ? Double(min(1, max(0, (ratio - 0.08) / 0.24))) : nil
}

func analyze(_ path: String) -> [String: Any]? {
    let url = URL(fileURLWithPath: path)
    let options: [CFString: Any] = [
        kCGImageSourceCreateThumbnailFromImageAlways: true,
        kCGImageSourceCreateThumbnailWithTransform: true,
        kCGImageSourceThumbnailMaxPixelSize: 1280
    ]
    guard (try? url.resourceValues(forKeys: [.isRegularFileKey]))?.isRegularFile == true,
          let source = CGImageSourceCreateWithURL(url as CFURL, nil),
          let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary)
    else { return nil }

    let handler = VNImageRequestHandler(cgImage: image, options: [:])
    let detect = VNDetectFaceRectanglesRequest()
    do { try handler.perform([detect]) } catch { return nil }
    let face = detect.results?.max {
        $0.boundingBox.width * $0.boundingBox.height < $1.boundingBox.width * $1.boundingBox.height
    }
    guard let face = face else { return nil }
    let box = face.boundingBox.intersection(CGRect(x: 0, y: 0, width: 1, height: 1))
    guard !box.isEmpty else { return nil }
    var row: [String: Any] = [
        "box": [box.minX, 1 - box.maxY, box.width, box.height],
        "eyes": NSNull(), "quality": NSNull()
    ]
    // Keep the face box even if either secondary request fails.
    let quality = VNDetectFaceCaptureQualityRequest()
    quality.inputFaceObservations = [face]
    try? handler.perform([quality])
    if let score = quality.results?.first?.faceCaptureQuality, score.isFinite {
        row["quality"] = min(1, max(0, score))
    }
    let features = VNDetectFaceLandmarksRequest()
    features.inputFaceObservations = [face]
    try? handler.perform([features])
    if let marks = features.results?.first?.landmarks {
        let size = CGSize(width: image.width, height: image.height)
        let scores = [marks.leftEye, marks.rightEye].compactMap { openness($0, size) }
        if !scores.isEmpty { row["eyes"] = scores.reduce(0, +) / Double(scores.count) }
    }
    return row
}

let rows = CommandLine.arguments.dropFirst().map { path -> Any in
    autoreleasepool { analyze(path) as Any? ?? NSNull() }
}
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: rows))
