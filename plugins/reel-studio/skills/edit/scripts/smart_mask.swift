// Upright, tightly packed BGRA in and out. Instance numbers are local to a single frame.
import CoreImage
import Foundation
import Vision

struct MaskError: LocalizedError {
    let message: String
    init(_ text: String) { message = text }
    var errorDescription: String? { message }
}

struct Piece {
    let label: UInt8
    var cells = [Int]()
    var centre = SIMD2<Double>.zero
    var colour = SIMD3<Double>.zero
}

struct Tracker {
    let x, y: Double
    var previous: Piece?
    var velocity = SIMD2<Double>.zero
    var grid = [Bool]()
    var gridWidth = 0

    // A Vision instance can itself group multiple separate objects. Grow only connected
    // regions, then associate them by predicted overlap, scale and mean source colour.
    mutating func select(_ mask: CVPixelBuffer, _ source: [UInt8], _ width: Int,
                         _ height: Int, _ frame: Int) throws -> (UInt8, [Bool]) {
        let w = CVPixelBufferGetWidth(mask), h = CVPixelBufferGetHeight(mask)
        guard CVPixelBufferGetPixelFormatType(mask) == kCVPixelFormatType_OneComponent8,
              CVPixelBufferLockBaseAddress(mask, .readOnly) == kCVReturnSuccess else {
            throw MaskError("Cannot read Vision instance labels")
        }
        defer { CVPixelBufferUnlockBaseAddress(mask, .readOnly) }
        guard grid.isEmpty || (gridWidth == w && grid.count == w*h) else {
            throw MaskError("Instance grid changed at frame \(frame)")
        }
        gridWidth = w
        let base = CVPixelBufferGetBaseAddress(mask)!, stride = CVPixelBufferGetBytesPerRow(mask)
        var labels = [UInt8](repeating: 0, count: w*h)
        labels.withUnsafeMutableBytes { bytes in
            for row in 0..<h { memcpy(bytes.baseAddress! + row*w, base + row*stride, w) }
        }
        let seed = min(h-1, Int(y*Double(h)))*w + min(w-1, Int(x*Double(w)))
        guard previous != nil || labels[seed] != 0 else {
            throw MaskError("No foreground at this point. Click inside the subject.")
        }
        let dx = Int(velocity.x.rounded()), dy = Int(velocity.y.rounded())
        var best: Piece?, bestScore = 0.0
        var totals = [Int](repeating: 0, count: 256)
        for start in labels.indices where labels[start] != 0 {
            var part = Piece(label: labels[start])
            part.cells.append(start)
            labels[start] = 0
            var i = 0, overlap = 0
            while i < part.cells.count {
                let p = part.cells[i], u = p % w, v = p / w
                i += 1
                part.centre += SIMD2(Double(u), Double(v))
                let k = 4*((v*height/h)*width + u*width/w)
                part.colour += SIMD3(Double(source[k]), Double(source[k+1]), Double(source[k+2]))
                if !grid.isEmpty && (0..<w).contains(u-dx) && (0..<h).contains(v-dy)
                    && grid[(v-dy)*w+u-dx] { overlap += 1 }
                for yy in max(0,v-1)...min(h-1,v+1) {
                    for xx in max(0,u-1)...min(w-1,u+1) {
                        let j = yy*w + xx
                        if labels[j] == part.label {
                            part.cells.append(j)
                            labels[j] = 0
                        }
                    }
                }
            }
            totals[Int(part.label)] += i
            part.centre /= Double(i)
            part.colour /= Double(i)
            guard let prior = previous else {
                if part.cells.contains(seed) { best = part }
                continue
            }
            let scale = Double(i)/Double(prior.cells.count)
            let drift = simd_distance(part.centre, prior.centre + velocity)/sqrt(Double(prior.cells.count))
            let tint = simd_distance(part.colour, prior.colour)/255
            guard (0.45...1.85).contains(scale), drift < 1.1, tint < 0.55 else { continue }
            let dice = 2*Double(overlap)/Double(i + prior.cells.count)
            guard dice > 0.15 || (drift < 0.8 && tint < 0.18) else { continue }
            let score = dice + 0.6*(1-drift) + 0.35*(1-tint)
            if score > bestScore { best = part; bestScore = score }
        }
        guard let chosen = best else {
            throw MaskError("Lost object at frame \(frame). Split the shot and select again.")
        }
        if let prior = previous { velocity = (chosen.centre-prior.centre)*0.75 + velocity*0.25 }
        previous = chosen
        grid = [Bool](repeating: false, count: w*h)
        for p in chosen.cells { grid[p] = true }
        if totals[Int(chosen.label)] == chosen.cells.count { return (chosen.label, []) }
        // Exclude disconnected islands sharing the ID. Leave a margin for soft edges.
        var support = grid
        for p in chosen.cells {
            let u = p % w, v = p / w
            for yy in max(0,v-3)...min(h-1,v+3) {
                for xx in max(0,u-3)...min(w-1,u+3) { support[yy*w+xx] = true }
            }
        }
        return (chosen.label, support)
    }
}

@available(macOS 14.0, *)
func process() throws {
    let args = CommandLine.arguments
    guard args.count == 5, let w = Int(args[1]), let h = Int(args[2]),
          (1...8192).contains(w), (1...8192).contains(h),
          let x = Double(args[3]), let y = Double(args[4]),
          (0...1).contains(x), (0...1).contains(y) else {
        throw MaskError("Expected dimensions and normalized x y")
    }
    var tracker = Tracker(x: x, y: y)
    let context = CIContext(options: [.workingColorSpace: NSNull(), .cacheIntermediates: false])
    var pixels = [UInt8](repeating: 0, count: w*h*4)
    var alpha = [UInt8](repeating: 0, count: w*h)
    var frame = 0
    while true {
        let bytes = fread(&pixels, 1, w*h*4, stdin)
        if bytes == 0 && feof(stdin) != 0 { break }
        guard bytes == w*h*4 else { throw MaskError("Incomplete frame \(frame)") }
        try autoreleasepool {
            var buffer: CVPixelBuffer?
            let options = [kCVPixelBufferIOSurfacePropertiesKey: [:]] as CFDictionary
            guard CVPixelBufferCreate(nil, w, h, kCVPixelFormatType_32BGRA, options, &buffer)
                  == kCVReturnSuccess, let image = buffer,
                  CVPixelBufferLockBaseAddress(image, []) == kCVReturnSuccess else {
                throw MaskError("Frame allocation failed")
            }
            let base = CVPixelBufferGetBaseAddress(image)!, pitch = CVPixelBufferGetBytesPerRow(image)
            pixels.withUnsafeBytes { bytes in
                for row in 0..<h { memcpy(base + row*pitch, bytes.baseAddress! + row*w*4, w*4) }
            }
            CVPixelBufferUnlockBaseAddress(image, [])
            let handler = VNImageRequestHandler(cvPixelBuffer: image)
            let request = VNGenerateForegroundInstanceMaskRequest()
            try handler.perform([request])
            guard let hit = request.results?.first, !hit.allInstances.isEmpty else {
                throw MaskError("No foreground at frame \(frame). Choose a shorter shot.")
            }
            let (label, support) = try tracker.select(hit.instanceMask, pixels, w, h, frame)
            let result = try hit.generateScaledMaskForImage(forInstances: IndexSet(integer: Int(label)),
                                                            from: handler)
            context.render(CIImage(cvPixelBuffer: result), toBitmap: &alpha, rowBytes: w,
                           bounds: CGRect(x: 0, y: 0, width: w, height: h), format: .L8, colorSpace: nil)
            let gw = tracker.gridWidth, gh = support.count/gw
            var visible = false
            for i in alpha.indices {
                let k = 4*i
                if !support.isEmpty && !support[(i/w*gh/h)*gw + (i%w)*gw/w] { alpha[i] = 0 }
                let a = UInt8((Int(alpha[i])*Int(pixels[k+3])+127)/255)
                pixels[k+3] = a
                if a == 0 { pixels[k] = 0; pixels[k+1] = 0; pixels[k+2] = 0 }
                else { visible = true }
            }
            guard visible else { throw MaskError("Empty alpha at frame \(frame)") }
        }
        guard fwrite(pixels, 1, w*h*4, stdout) == w*h*4 else { throw MaskError("Output pipe failed") }
        frame += 1
    }
    guard frame > 0 && fflush(stdout) == 0 else { throw MaskError("Incomplete video") }
    fputs("Smart Mask tracked \(frame) frames.\n", stderr)
}

do {
    if #available(macOS 14.0, *) { try process() }
    else { throw MaskError("Smart Mask requires macOS 14+") }
} catch {
    fputs("Smart Mask failed. \(error.localizedDescription)\n", stderr)
    exit(2)
}
