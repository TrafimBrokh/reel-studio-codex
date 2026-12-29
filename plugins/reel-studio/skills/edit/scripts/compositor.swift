// Core Image operates in lower-left coordinates. All exported coordinates use
// the upper-left origin of the editor. Each render owns its own session.
import Foundation
import CoreImage

private final class Canvas {
    let context = CIContext(options: [
        .workingColorSpace: NSNull(), .outputColorSpace: NSNull(),
        .workingFormat: CIFormat.RGBAh, .cacheIntermediates: false
    ])
    let bounds: CGRect
    let base: CIImage
    var image: CIImage

    init(width: Int, height: Int, rgb: Int) {
        bounds = CGRect(x: 0, y: 0, width: width, height: height)
        let background = CIColor(red: CGFloat(rgb >> 16 & 255) / 255,
                                 green: CGFloat(rgb >> 8 & 255) / 255,
                                 blue: CGFloat(rgb & 255) / 255)
        base = CIImage(color: background).cropped(to: bounds)
        image = base
    }
}

@_cdecl("rs_create")
public func create(_ width: Int, _ height: Int, _ color: Int) -> UnsafeMutableRawPointer {
    Unmanaged.passRetained(Canvas(width: width, height: height, rgb: color)).toOpaque()
}

@_cdecl("rs_destroy")
public func destroy(_ session: UnsafeMutableRawPointer) {
    Unmanaged<Canvas>.fromOpaque(session).release()
}

private func bitmap(_ pointer: UnsafeMutableRawPointer, _ width: Int, _ height: Int, mask: Bool) -> CIImage {
    let stride = mask ? width : width * 4
    // Python keeps all active backing buffers alive until rs_draw completes.
    let data = Data(bytesNoCopy: pointer, count: stride * height, deallocator: .none)
    return CIImage(bitmapData: data, bytesPerRow: stride,
                   size: CGSize(width: width, height: height),
                   format: mask ? .L8 : .RGBA8, colorSpace: nil)
}

private func grade(_ input: CIImage, _ effect: Int, _ blur: Double) -> CIImage {
    switch effect {
    case 1:
        return input.applyingFilter("CIColorControls", parameters: [kCIInputSaturationKey: 0])
    // Combined matrices for the editor's CSS filters (in sRGB).
    case 2: // sepia(.25) saturate(1.2)
        return input.applyingFilter("CIColorMatrix", parameters: [
            "inputRVector": CIVector(x: 0.968309, y: 0.088813, z: 0.037410, w: 0),
            "inputGVector": CIVector(x: 0.055109, y: 0.963913, z: 0.031110, w: 0),
            "inputBVector": CIVector(x: 0.032009, y: 0.018313, z: 0.920010, w: 0)
        ])
    case 3: // hue-rotate(15deg) saturate(1.1)
        return input.applyingFilter("CIColorMatrix", parameters: [
            "inputRVector": CIVector(x: 0.988555, y: -0.248243, z: 0.259688, w: 0),
            "inputGVector": CIVector(x: 0.027390, y: 1.057694, z: -0.085085, w: 0),
            "inputBVector": CIVector(x: -0.237382, y: 0.158879, z: 1.078503, w: 0)
        ])
    case 4:
        return input.applyingFilter("CIColorControls", parameters: [
            kCIInputSaturationKey: 1.45, kCIInputContrastKey: 1.10
        ])
    case 5:
        return input.clampedToExtent().applyingGaussianBlur(sigma: blur).cropped(to: input.extent)
    default:
        return input
    }
}

@_cdecl("rs_layer")
public func layer(_ session: UnsafeMutableRawPointer, _ pixels: UnsafeMutableRawPointer,
                  _ mask: UnsafeMutableRawPointer?, _ width: Int, _ height: Int,
                  _ effect: Int, _ blur: Double, _ centerX: Double, _ centerY: Double,
                  _ scaleX: Double, _ scaleY: Double, _ degrees: Double, _ opacity: Double) {
    autoreleasepool {
        let c = Unmanaged<Canvas>.fromOpaque(session).takeUnretainedValue()
        var src = bitmap(pixels, width, height, mask: false).premultiplyingAlpha()
        src = grade(src, effect, blur)
        if let m = mask {
            src = src.applyingFilter("CIBlendWithMask", parameters: [
                kCIInputMaskImageKey: bitmap(m, width, height, mask: true),
                kCIInputBackgroundImageKey: CIImage.empty()
            ])
        }
        if opacity < 1 {
            src = src.applyingFilter("CIColorMatrix", parameters: [
                "inputAVector": CIVector(x: 0, y: 0, z: 0, w: opacity)
            ])
        }
        let transform = CGAffineTransform(translationX: centerX, y: c.bounds.height - centerY)
            .rotated(by: -degrees * .pi / 180)
            .scaledBy(x: scaleX, y: scaleY)
            .translatedBy(x: -Double(width)/2, y: -Double(height)/2)
        let moved = src.transformed(by: transform, highQualityDownsample: min(scaleX, scaleY) < 0.9)
        c.image = moved.composited(over: c.image).cropped(to: c.bounds)
    }
}

@_cdecl("rs_draw")
public func draw(_ session: UnsafeMutableRawPointer, _ output: UnsafeMutableRawPointer) {
    autoreleasepool {
        let c = Unmanaged<Canvas>.fromOpaque(session).takeUnretainedValue()
        c.context.render(c.image, toBitmap: output, rowBytes: Int(c.bounds.width) * 4,
                         bounds: c.bounds, format: .RGBA8, colorSpace: nil)
        c.image = c.base
    }
}
