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

// Compose the same sRGB matrices as the CSS preview, including intermediate strengths.
private typealias RGB = SIMD3<Double>
private let red = RGB(1, 0, 0), green = RGB(0, 1, 0), blue = RGB(0, 0, 1)

private func colorMatrix(_ input: CIImage, _ r: RGB, _ g: RGB, _ b: RGB,
                         saturation: Double, contrast: Double = 1, brightness: Double = 1) -> CIImage {
    let luma = 0.213 * r + 0.715 * g + 0.072 * b
    func row(_ value: RGB) -> CIVector {
        let v = (luma + (value - luma) * saturation) * (brightness * contrast)
        return CIVector(x: v.x, y: v.y, z: v.z, w: 0)
    }
    let bias = (1 - contrast) * 0.5 * brightness
    return input.applyingFilter("CIColorMatrix", parameters: [
        "inputRVector": row(r), "inputGVector": row(g), "inputBVector": row(b),
        "inputBiasVector": CIVector(x: bias, y: bias, z: bias, w: 0)
    ])
}

private func grade(_ input: CIImage, _ effect: Int, _ blur: Double, _ strength: Double) -> CIImage {
    if strength == 0 { return input }
    switch effect {
    case 1:
        return input.applyingFilter("CIColorControls", parameters: [kCIInputSaturationKey: 1 - strength])
    case 2:
        let sepia = 0.25 * strength
        return colorMatrix(input,
            red + sepia * (RGB(0.393, 0.769, 0.189) - red),
            green + sepia * (RGB(0.349, 0.686, 0.168) - green),
            blue + sepia * (RGB(0.272, 0.534, 0.131) - blue),
            saturation: 1 + 0.2 * strength)
    case 3:
        let luma = RGB(0.213, 0.715, 0.072)
        let angle = strength * .pi / 12
        func rotate(_ channel: RGB, _ offset: RGB) -> RGB {
            luma + (channel - luma) * cos(angle) + offset * sin(angle)
        }
        return colorMatrix(input,
            rotate(red, RGB(-0.213, -0.715, 0.928)),
            rotate(green, RGB(0.143, 0.140, -0.283)),
            rotate(blue, RGB(-0.787, 0.715, 0.072)),
            saturation: 1 + 0.1 * strength)
    case 4:
        return input.applyingFilter("CIColorControls", parameters: [
            kCIInputSaturationKey: 1 + 0.45 * strength, kCIInputContrastKey: 1 + 0.10 * strength
        ])
    case 5:
        return input.clampedToExtent().applyingGaussianBlur(sigma: blur * strength).cropped(to: input.extent)
    default:
        return input
    }
}

@_cdecl("rs_layer")
public func layer(_ session: UnsafeMutableRawPointer, _ pixels: UnsafeMutableRawPointer,
                  _ mask: UnsafeMutableRawPointer?, _ width: Int, _ height: Int,
                  _ effect: Int, _ blur: Double, _ centerX: Double, _ centerY: Double,
                  _ scaleX: Double, _ scaleY: Double, _ degrees: Double, _ opacity: Double,
                  _ strength: Double, _ saturation: Double, _ contrast: Double, _ brightness: Double) {
    autoreleasepool {
        let c = Unmanaged<Canvas>.fromOpaque(session).takeUnretainedValue()
        var src = bitmap(pixels, width, height, mask: false).premultiplyingAlpha()
        src = grade(src, effect, blur, strength)
        if saturation != 1 || contrast != 1 || brightness != 1 {
            src = colorMatrix(src, red, green, blue, saturation: saturation,
                              contrast: contrast, brightness: brightness)
        }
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
