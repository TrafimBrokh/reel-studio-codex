// Local frame processor. The pipes carry tightly packed, upright BGRA video.
import CoreImage
import CoreVideo
import Darwin
import Foundation
import Vision

struct MatteError: LocalizedError {
    var errorDescription: String?
    init(_ text: String) { errorDescription = text }
}

@available(macOS 12.0, *)
func run() throws {
    let args = CommandLine.arguments
    guard args.count == 5, let width = Int(args[1]), let height = Int(args[2]),
          (1...8192).contains(width), (1...8192).contains(height) else {
        throw MatteError("Expected width, height, mode and quality")
    }
    let count = width * height
    let ctx = CIContext(options: [.cacheIntermediates: false, .workingColorSpace: NSNull()])
    let sequence = VNSequenceRequestHandler()
    let people = VNGeneratePersonSegmentationRequest()
    people.qualityLevel = args[4] == "fast" ? .fast : (args[4] == "balanced" ? .balanced : .accurate)
    people.outputPixelFormat = kCVPixelFormatType_OneComponent8

    func mask(for pixel: CVPixelBuffer) throws -> CVPixelBuffer? {
        if args[3] == "person" {
            try sequence.perform([people], on: pixel)
            return people.results?.first?.pixelBuffer
        }
        guard #available(macOS 14.0, *) else { throw MatteError("Object mode needs macOS 14+") }
        let handler = VNImageRequestHandler(cvPixelBuffer: pixel)
        let request = VNGenerateForegroundInstanceMaskRequest()
        try handler.perform([request])
        guard let found = request.results?.first, !found.allInstances.isEmpty else { return nil }
        return try found.generateScaledMaskForImage(forInstances: found.allInstances, from: handler)
    }

    var input = [UInt8](repeating: 0, count: count * 4)
    var alpha = [UInt8](repeating: 0, count: count)
    var frames = 0, visible = 0
    while true {
        let bytes = fread(&input, 1, count * 4, stdin)
        if bytes == 0 && feof(stdin) != 0 { break }
        guard bytes == count * 4 else { throw MatteError("Truncated input at frame \(frames)") }
        try autoreleasepool {
            var buffer: CVPixelBuffer?
            let options = [kCVPixelBufferIOSurfacePropertiesKey: [:]] as CFDictionary
            guard CVPixelBufferCreate(nil, width, height, kCVPixelFormatType_32BGRA, options, &buffer)
                  == kCVReturnSuccess, let pixel = buffer else { throw MatteError("Frame allocation failed") }
            guard CVPixelBufferLockBaseAddress(pixel, []) == kCVReturnSuccess else {
                throw MatteError("Frame lock failed")
            }
            let pitch = CVPixelBufferGetBytesPerRow(pixel)
            let base = CVPixelBufferGetBaseAddress(pixel)!
            input.withUnsafeBytes { bytes in
                for y in 0..<height {
                    memcpy(base + y*pitch, bytes.baseAddress! + y*width*4, width*4)
                }
            }
            CVPixelBufferUnlockBaseAddress(pixel, [])
            if let result = try mask(for: pixel) {
                let image = CIImage(cvPixelBuffer: result)
                let scale = CGAffineTransform(scaleX: CGFloat(width)/image.extent.width,
                                              y: CGFloat(height)/image.extent.height)
                ctx.render(image.transformed(by: scale), toBitmap: &alpha, rowBytes: width,
                           bounds: CGRect(x: 0, y: 0, width: width, height: height),
                           format: .L8, colorSpace: nil)
            } else {
                memset(&alpha, 0, count)
            }
        }
        // Keep straight colours for compositing, clear fully transparent pixels.
        var solid = 0
        for i in 0..<count {
            let k = 4*i
            let a = UInt8((Int(alpha[i]) * Int(input[k+3]) + 127) / 255)
            input[k+3] = a
            if a >= 128 { solid += 1 }
            if a == 0 { input[k] = 0; input[k+1] = 0; input[k+2] = 0 }
        }
        if solid >= max(1, count/1000) { visible += 1 }
        else { memset(&input, 0, count * 4) }
        guard fwrite(input, 1, count*4, stdout) == count*4 else { throw MatteError("Output pipe failed") }
        frames += 1
    }
    guard fflush(stdout) == 0 else { throw MatteError("Could not finish mask stream") }
    guard frames > 0 else { throw MatteError("No frames to process") }
    guard visible > 0 else { throw MatteError("No \(args[3]) foreground detected in \(frames) frames") }
    fputs("Vision kept foreground in \(visible)/\(frames) frames.\n", stderr)
}

do {
    if #available(macOS 12.0, *) { try run() }
    else { throw MatteError("Person mode needs macOS 12+") }
} catch {
    fputs("Vision error: \(error.localizedDescription)\n", stderr)
    exit(2)
}
