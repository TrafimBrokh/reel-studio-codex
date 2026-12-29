import SwiftUI
import UniformTypeIdentifiers
import UIKit

final class ShareViewController: UIViewController {
    override func viewDidLoad() {
        super.viewDidLoad()
        let form = ShareForm(save: { [weak self] consent in
            guard let context = self?.extensionContext else {
                throw ReferenceError("Повторите отправку из исходного приложения.")
            }
            let items = context.inputItems.compactMap { $0 as? NSExtensionItem }
            try await ReferenceLibrary.shared().receive(items, consent: consent)
            context.completeRequest(returningItems: nil)
        }, cancel: { [weak self] in
            self?.extensionContext?.cancelRequest(withError: CocoaError(.userCancelled))
        })
        let host = UIHostingController(rootView: form)
        addChild(host)
        host.view.frame = view.bounds
        host.view.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        view.addSubview(host.view)
        host.didMove(toParent: self)
    }
}

private struct ShareForm: View {
    let save: (Bool) async throws -> Void
    let cancel: () -> Void
    @State private var consent = false
    @State private var saving = false
    @State private var problem: String?

    var body: some View {
        NavigationStack {
            Form {
                Section("Референс на этом iPhone") {
                    Text("Сохраните одно видео до 512 МБ или ссылку на Instagram, TikTok или YouTube. Видео по ссылке не скачивается.")
                    Text("Затем откройте «Референсы» в Reel Studio.")
                    Toggle("У меня есть право сохранить этот материал", isOn: $consent)
                    if let problem { Text(problem).foregroundStyle(.red) }
                    if saving {
                        ProgressView("Сохранение")
                    } else {
                        Button("Сохранить референс") {
                            guard consent, !saving else { return }
                            saving = true
                            problem = nil
                            Task {
                                do { try await save(consent) }
                                catch {
                                    problem = error.localizedDescription
                                    saving = false
                                }
                            }
                        }.disabled(!consent)
                    }
                }
            }
            .navigationTitle("Reel Studio")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Отмена", action: cancel) } }
            .disabled(saving)
        }
    }
}
