import CoreImage
import Foundation

struct Look: Codable, Equatable {
    enum Effect: String, Codable, CaseIterable {
        case none = "Без эффекта", mono = "Моно", drama = "Драма", chrome = "Хром", old = "Ретро"

        func render(_ image: CIImage) -> CIImage {
            switch self {
            case .none: image
            case .mono: image.applyingFilter("CIPhotoEffectMono")
            case .drama: image.applyingFilter("CIPhotoEffectNoir")
            case .chrome: image.applyingFilter("CIPhotoEffectChrome")
            case .old: image.applyingFilter("CIPhotoEffectInstant")
            }
        }
    }

    enum Mask: String, Codable, CaseIterable {
        case none = "Нет", cover = "Чёрная", blur = "Размытие", mosaic = "Мозаика"
    }

    var effect = Effect.none
    var exposure = 0.0
    var mask = Mask.none
    var width = 0.35, height = 0.22, x = 0.5, y = 0.5

    func render(_ input: CIImage) -> CIImage {
        let bounds = input.extent
        let image = effect.render(input).applyingFilter("CIExposureAdjust", parameters: [kCIInputEVKey: exposure])
        let overlay: CIImage
        switch mask {
        case .none: return image
        case .cover: overlay = CIImage(color: .black)
        case .blur:
            overlay = image.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: 36])
        case .mosaic:
            overlay = image.clampedToExtent().applyingFilter("CIPixellate", parameters: [kCIInputScaleKey: 45])
        }
        let rect = CGRect(x: bounds.width * (1 - width) * x, y: bounds.height * (1 - height) * (1 - y),
                          width: bounds.width * width, height: bounds.height * height)
        return overlay.cropped(to: rect.integral).composited(over: image).cropped(to: bounds)
    }
}
