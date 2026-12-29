import Foundation
import CoreImage
import CoreText

struct Title: Codable, Equatable, Identifiable {
    var id = UUID()
    var text = ""
    var start: Double
    var end: Double
    var y = 0.78
    var size = 0.058

    func intersects(_ range: Range<Double>) -> Bool { end > range.lowerBound && start < range.upperBound }
}

/// Cache visible title cards only. Long transcripts should not keep every bitmap alive.
final class TitleCards: @unchecked Sendable {
    private let cache = NSCache<NSString, CIImage>()

    init() { cache.countLimit = 12 }

    func draw(_ title: Title, on frame: CIImage) -> CIImage {
        let bounds = frame.extent
        let width = min(bounds.width, bounds.height)
        let key = "\(width)-\(title.size)-\(title.text)" as NSString
        let card: CIImage
        if let cached = cache.object(forKey: key) {
            card = cached
        } else {
            guard let image = render(title.text, width: width, size: title.size) else { return frame }
            cache.setObject(image, forKey: key)
            card = image
        }
        let target = CGAffineTransform(translationX: (bounds.midX - card.extent.midX).rounded(),
                                       y: ((bounds.height - card.extent.height) * (1 - title.y)).rounded())
        return card.transformed(by: target).composited(over: frame)
    }

    private func render(_ text: String, width: CGFloat, size: CGFloat) -> CIImage? {
        let font = CTFontCreateWithName("HelveticaNeue-Bold" as CFString, width * size, nil)
        let attrs: [NSAttributedString.Key: Any] = [
            NSAttributedString.Key(kCTFontAttributeName as String): font,
            NSAttributedString.Key(kCTForegroundColorAttributeName as String): CGColor(gray: 1, alpha: 1)
        ]
        let setter = CTFramesetterCreateWithAttributedString(NSAttributedString(string: text, attributes: attrs))
        let limit = CGSize(width: width * 0.86, height: .greatestFiniteMagnitude)
        let range = CFRange(location: 0, length: 0)
        let measured = CTFramesetterSuggestFrameSizeWithConstraints(setter, range, nil, limit, nil)
        let w = Int(ceil(measured.width)) + 48, h = Int(ceil(measured.height)) + 36
        guard let context = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8,
                                      bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
        else { return nil }
        context.setFillColor(CGColor(gray: 0, alpha: 0.82))
        context.fill(CGRect(x: 0, y: 0, width: w, height: h))
        let box = CGRect(x: 22, y: 14, width: w - 44, height: h - 28)
        CTFrameDraw(CTFramesetterCreateFrame(setter, range, CGPath(rect: box, transform: nil), nil), context)
        guard let bitmap = context.makeImage() else { return nil }
        let scale = min(1, width * 0.85 / CGFloat(h))
        return CIImage(cgImage: bitmap).transformed(by: CGAffineTransform(scaleX: scale, y: scale))
    }
}
