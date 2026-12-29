import SwiftUI

struct LookView: View {
    @State var look: Look
    let size: CGSize
    let save: (Look) -> Void
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                Picker("Эффект", selection: $look.effect) {
                    ForEach(Look.Effect.allCases, id: \.self) { Text($0.rawValue) }
                }
                LabeledContent("Экспозиция") { Slider(value: $look.exposure, in: -2...2) }
                Section("Неподвижная маска на весь клип") {
                    Picker("Маска", selection: $look.mask) {
                        ForEach(Look.Mask.allCases, id: \.self) { Text($0.rawValue) }
                    }
                    if look.mask != .none {
                        GeometryReader { geo in
                            let w = geo.size.width, h = geo.size.height
                            Rectangle().fill(.mint.opacity(0.7))
                                .frame(width: w * look.width, height: h * look.height)
                                .offset(x: w * (1 - look.width) * look.x, y: h * (1 - look.height) * look.y)
                        }
                        .background(.black)
                        .aspectRatio(size, contentMode: .fit)
                        .frame(maxWidth: .infinity, maxHeight: 160)
                        LabeledContent("Слева") { Slider(value: $look.x) }
                        LabeledContent("Сверху") { Slider(value: $look.y) }
                        LabeledContent("Ширина") { Slider(value: $look.width, in: 0.03...1) }
                        LabeledContent("Высота") { Slider(value: $look.height, in: 0.03...1) }
                        Text("Проверьте весь клип в плеере. Маска не следует за движением.")
                            .font(.footnote).foregroundStyle(.secondary)
                    }
                }
                Button("Сбросить") { look = Look() }
            }
            .navigationTitle("Эффекты и маска")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Применить") { save(look); dismiss() } }
        }
    }
}
