import SwiftUI
import AVKit
import PhotosUI

@main
struct ReelStudioApp: App {
    var body: some Scene {
        WindowGroup {
            EditorView().preferredColorScheme(.dark)
        }
    }
}
