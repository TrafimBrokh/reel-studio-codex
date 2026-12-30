// Native, user-initiated setup. The only network request reads Google's model metadata.
import SwiftUI
import Security

private let model = "gemini-helium"
private let service = "reel-studio.gemini"
private let account = "GEMINI_API_KEY"

private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

private enum SetupIssue: Error {
    case badKey, denied, busy, missing, unavailable, save
    var explanation: String {
        switch self {
        case .badKey: return "Скопируй ключ целиком, без кавычек и пробелов."
        case .denied: return "Google отклонил ключ. Если он новый, подожди минуту. Проверь доступ к Gemini API в проекте."
        case .busy: return "Google ограничил частоту запросов. Повтори проверку позже."
        case .missing: return "Модель Gemini Helium недоступна для этого проекта. Проверь доступ в AI Studio."
        case .unavailable: return "Нет подтверждения от Google. Проверь подключение и повтори попытку."
        case .save: return "Не удалось записать ключ. Проверь доступ к Связке ключей на этом Mac."
        }
    }
}

private func lookupRequest(_ token: String) throws -> URLRequest {
    guard !token.isEmpty, token.utf8.count <= 256,
          token.range(of: "[^a-zA-Z0-9._-]", options: .regularExpression) == nil
    else { throw SetupIssue.badKey }
    let url = URL(string: "https://generativelanguage.googleapis.com/v1beta/models/\(model)")!
    var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 15)
    request.httpMethod = "GET"
    request.setValue(token, forHTTPHeaderField: "x-goog-api-key")
    return request
}

private func verifyResponse(_ status: Int, _ data: Data) throws {
    switch status {
    case 400, 401, 403: throw SetupIssue.denied
    case 404: throw SetupIssue.missing
    case 429: throw SetupIssue.busy
    case 200: break
    default: throw SetupIssue.unavailable
    }
    guard let info = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
          info["name"] as? String == "models/\(model)",
          let methods = info["supportedGenerationMethods"] as? [String],
          methods.contains("generateContent")
    else { throw SetupIssue.missing }
}

private func verify(_ token: String) async throws {
    let request = try lookupRequest(token)
    let options = URLSessionConfiguration.ephemeral
    options.urlCache = nil
    options.httpCookieStorage = nil
    options.urlCredentialStorage = nil
    let session = URLSession(configuration: options, delegate: NoRedirect(), delegateQueue: nil)
    defer { session.invalidateAndCancel() }
    let (data, response) = try await session.data(for: request)
    guard let http = response as? HTTPURLResponse, http.url == request.url else {
        throw SetupIssue.unavailable
    }
    try verifyResponse(http.statusCode, data)
}

private func save(_ token: String, replace: Bool) throws -> Bool {
    // Traditional local Keychain item, also readable via macOS security after permission.
    let item: [String: Any] = [kSecClass as String: kSecClassGenericPassword,
        kSecAttrService as String: service, kSecAttrAccount as String: account]
    let secret = [kSecValueData as String: Data(token.utf8)]
    let status: OSStatus
    if replace {
        status = SecItemUpdate(item as CFDictionary, secret as CFDictionary)
    } else {
        let added = item.merging(secret) { _, value in value }
        status = SecItemAdd(added as CFDictionary, nil)
        if status == errSecDuplicateItem { return false }
    }
    guard status == errSecSuccess else { throw SetupIssue.save }
    return true
}

#if SETUP_TEST
@main struct SelfTest {
    static func main() throws {
        for bad in ["", "a b", "a\nb", String(repeating: "a", count: 257)] {
            precondition((try? lookupRequest(bad)) == nil)
        }
        let req = try lookupRequest("test-only")
        precondition(req.httpMethod == "GET" && req.httpBody == nil)
        precondition(req.url?.absoluteString == "https://generativelanguage.googleapis.com/v1beta/models/gemini-helium")
        precondition(req.value(forHTTPHeaderField: "x-goog-api-key") == "test-only")
        let good = Data(#"{"name":"models/gemini-helium","supportedGenerationMethods":["generateContent"]}"#.utf8)
        try verifyResponse(200, good)
        for status in [301, 307, 400, 401, 403, 404, 429, 500] {
            precondition((try? verifyResponse(status, good)) == nil)
        }
        for bad in [Data(), Data("{}".utf8), Data(#"{"name":"models/gemini-helium"}"#.utf8)] {
            precondition((try? verifyResponse(200, bad)) == nil)
        }
        print("Gemini setup checks passed offline")
    }
}
#else
private struct SettingsView: View {
    @State private var key = ""
    @State private var problem = ""
    @State private var checking = false
    @State private var confirm = false
    @State private var connected = false

    private func storeKey(replace: Bool) {
        do {
            if try save(key, replace: replace) {
                key = ""
                connected = true
            } else {
                confirm = true
            }
        } catch { problem = SetupIssue.save.explanation }
    }

    private func connect() {
        key = key.trimmingCharacters(in: .whitespacesAndNewlines)
        checking = true
        problem = ""
        Task { @MainActor in
            defer { checking = false }
            do {
                try await verify(key)
                storeKey(replace: false)
            } catch {
                problem = ((error as? SetupIssue) ?? .unavailable).explanation
            }
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Label("Reel Studio", systemImage: "film").font(.headline).foregroundStyle(.secondary)
            if connected {
                Label("Gemini подключён", systemImage: "checkmark.circle.fill")
                    .font(.title.bold()).foregroundStyle(.green)
                Text("Google подтвердил доступ к модели. Ключ сохранён в Связке ключей этого Mac. Видео не отправлялось.")
                Text("В редакторе открой «Инструменты → Проект → Проверка ролика» и выбери Google Gemini. Отправка каждого видео требует подтверждения.")
                Button("Готово") { NSApplication.shared.terminate(nil) }.keyboardShortcut(.defaultAction)
            } else {
                Text("Подключить Gemini").font(.title.bold())
                Text("Выбери проект с пометкой Free Tier. Проверь тариф в Google AI Studio перед использованием API.")
                HStack(spacing: 20) {
                    Link("Получить API-ключ ↗", destination: URL(string: "https://aistudio.google.com/apikey")!)
                    Link("Проверить тариф ↗", destination: URL(string: "https://aistudio.google.com/billing")!)
                }
                SecureField("API-ключ Google Gemini", text: $key)
                    .textFieldStyle(.roundedBorder).controlSize(.large).disabled(checking)
                Text("При проверке ключ отправится только в Google для запроса сведений о модели Gemini Helium. После проверки он сохранится в Связке ключей macOS. Видео останутся на Mac.")
                    .foregroundStyle(.secondary)
                if !problem.isEmpty {
                    Text(problem).foregroundStyle(.red)
                }
                HStack {
                    if checking { ProgressView().controlSize(.small) }
                    Spacer()
                    Button("Отмена") { NSApplication.shared.terminate(nil) }.keyboardShortcut(.cancelAction)
                    Button(checking ? "Проверка…" : "Проверить и сохранить", action: connect)
                        .keyboardShortcut(.defaultAction).disabled(checking || key.isEmpty)
                }
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .padding(28).frame(width: 496)
        .alert("Заменить сохранённый ключ Reel Studio?", isPresented: $confirm) {
            Button("Заменить") { storeKey(replace: true) }
            Button("Отмена", role: .cancel) { key = "" }
        }
    }
}

private final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApplication.shared.setActivationPolicy(.regular)
        NSApplication.shared.activate(ignoringOtherApps: true)
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

@main struct SetupApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    var body: some Scene {
        Window("Reel Studio · Gemini", id: "setup") {
            SettingsView()
        }.windowResizability(.contentSize)
    }
}
#endif
