import AVFoundation
import CoreImage

/// One instruction per cut. Both the player and exporter request frames here.
final class Cut: NSObject, AVVideoCompositionInstructionProtocol, @unchecked Sendable {
    let timeRange: CMTimeRange
    let trackID: CMPersistentTrackID
    let transform: CGAffineTransform
    let clip: Clip
    let titles: [Title]
    let enablePostProcessing = false
    let containsTweening = true
    let passthroughTrackID = kCMPersistentTrackID_Invalid
    var requiredSourceTrackIDs: [NSValue]? { [NSNumber(value: trackID)] }

    init(timeRange: CMTimeRange, trackID: CMPersistentTrackID, transform: CGAffineTransform, clip: Clip, titles: [Title]) {
        self.timeRange = timeRange
        self.trackID = trackID
        self.transform = transform
        self.clip = clip
        let range = timeRange.start.seconds..<timeRange.end.seconds
        self.titles = titles.filter { $0.intersects(range) }
    }

    func frame(_ image: CIImage, in bounds: CGRect, at time: Double) -> CIImage {
        // AVFoundation's preferred transform uses a top-left origin. Core Image uses bottom-left.
        let upright = image.transformed(by: CGAffineTransform(scaleX: 1, y: -1))
            .transformed(by: transform)
            .transformed(by: CGAffineTransform(scaleX: 1, y: -1))
        let x = bounds.width / upright.extent.width, y = bounds.height / upright.extent.height
        let scale = clip.fill ? max(x, y) : min(x, y)
        let scaled = upright.transformed(by: CGAffineTransform(scaleX: scale, y: scale))
        let offset = CGAffineTransform(translationX: bounds.midX - scaled.extent.midX,
                                       y: bounds.midY - scaled.extent.midY)
        let black = CIImage(color: .black).cropped(to: bounds)
        let fitted = scaled.transformed(by: offset).composited(over: black).cropped(to: bounds)
        return clip.look?.render(fitted) ?? fitted
    }
}

final class FrameRenderer: NSObject, AVVideoCompositing, @unchecked Sendable {
    private let context = CIContext(options: [.cacheIntermediates: false])
    private let cards = TitleCards()
    private let color = CGColorSpaceCreateDeviceRGB()
    var sourcePixelBufferAttributes: [String: any Sendable]? {
        [kCVPixelBufferPixelFormatTypeKey as String: [kCVPixelFormatType_32BGRA]]
    }
    var requiredPixelBufferAttributesForRenderContext: [String: any Sendable] {
        [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
    }

    func renderContextChanged(_ newRenderContext: AVVideoCompositionRenderContext) {
        context.clearCaches()
    }

    func startRequest(_ request: AVAsynchronousVideoCompositionRequest) {
        autoreleasepool {
            guard let cut = request.videoCompositionInstruction as? Cut,
                  let source = request.sourceFrame(byTrackID: cut.trackID),
                  let output = request.renderContext.newPixelBuffer() else {
                request.finish(with: EditorError("Не удалось прочитать кадр."))
                return
            }
            let bounds = CGRect(origin: .zero, size: request.renderContext.size)
            let time = request.compositionTime.seconds
            var frame = cut.frame(CIImage(cvPixelBuffer: source), in: bounds, at: time)
            for title in cut.titles where title.start <= time && time < title.end {
                frame = cards.draw(title, on: frame)
            }
            context.render(frame, to: output, bounds: bounds, colorSpace: color)
            request.finish(withComposedVideoFrame: output)
        }
    }
}
