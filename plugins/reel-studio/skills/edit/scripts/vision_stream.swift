// Read upright RGB frames from the local decoder. Each worker emits one JSON line per frame.
import CoreGraphics
import Foundation

struct VisionFailure: LocalizedError {
    var errorDescription: String?
    init(_ text: String) { errorDescription = text }
}

func readFrames(_ handle: (CGImage, Int) throws -> [[Double]]) throws {
    let args = CommandLine.arguments
    guard args.count >= 3, let width = Int(args[1]), let height = Int(args[2]),
          (1...2048).contains(width), (1...2048).contains(height) else {
        throw VisionFailure("Invalid analysis dimensions")
    }
    let count = width * height * 3
    let color = CGColorSpaceCreateDeviceRGB()
    let encoder = JSONEncoder()
    var i = 0
    while true {
        let data = FileHandle.standardInput.readData(ofLength: count)
        if data.isEmpty { break }
        try autoreleasepool {
            guard data.count == count, let stream = CGDataProvider(data: data as CFData),
                  let image = CGImage(width: width, height: height, bitsPerComponent: 8,
                        bitsPerPixel: 24, bytesPerRow: width * 3, space: color,
                        bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.none.rawValue),
                        provider: stream, decode: nil, shouldInterpolate: false, intent: .defaultIntent)
            else { throw VisionFailure("Incomplete frame \(i)") }
            let rows = try handle(image, i)
            print(String(decoding: try encoder.encode(rows), as: UTF8.self))
        }
        i += 1
    }
    guard i > 0 else { throw VisionFailure("No decoded frames") }
}

// Vision uses the bottom-left origin. The editor uses the top left.
func rectangle(_ box: CGRect, _ confidence: Float) -> [Double] {
    [Double(box.minX), Double(1-box.maxY), Double(box.width), Double(box.height), Double(confidence)]
}
