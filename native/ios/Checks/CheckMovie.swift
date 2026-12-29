import Foundation
import AVFoundation

@main
struct CheckMovie {
    static func main() async throws {
        let root = URL(fileURLWithPath: CommandLine.arguments[1])
        let store = DraftStore(root: root.appendingPathComponent("Local Draft"))
        let source = root.appendingPathComponent("test movie.mp4")
        let name = try await store.copy(source)
        let clip = try await Movie.inspect(name, store: store)
        var timeline = Timeline()
        timeline.format = .square
        timeline.clips = clip.split(at: 0.4)
        precondition(timeline.clips.count == 2 && timeline.clips[0].id != timeline.clips[1].id)
        precondition(clip.split(at: 0.01) == [clip])
        timeline.clips.swapAt(0, 1)
        timeline.clips[0].end = 0.8
        timeline.clips[0].look = Look(mask: .cover)
        timeline.clips[1].fill = false
        timeline.clips[1].gain = 0
        precondition(abs(timeline.position(of: 1) - 0.4) < 0.001)
        precondition(abs(timeline.duration - 0.8) < 0.001)
        precondition((try? store.url(for: "../test movie.mp4")) == nil)
        let layer = try await AudioLayer.load(name, voice: false, offset: 0.3, store: store)
        timeline.audio = [layer]
        let caption = Title(text: "Тест • Reel Studio", start: 0.45, end: 0.75, y: 0.5)
        timeline.titles = [caption]
        let choices = CaptionSource.choices(timeline)
        precondition(choices.count == 3 && choices[2].offset == 0.3)
        precondition(choices[0].start == 0.4 && choices[1].offset == 0.4)
        var checked = false
        try await choices[1].chunks(store: store) { url, offset, length in
            let audio = AVURLAsset(url: url)
            let duration = try await audio.load(.duration)
            precondition(abs(duration.seconds - 0.4) < 0.05)
            precondition(abs(offset - 0.4) < 0.01 && abs(length - 0.4) < 0.01)
            checked = true
        }
        precondition(checked)
        let words = [SpokenWord(text: "First", start: 0.1, duration: 0.2),
                     SpokenWord(text: "phrase", start: 0.3, duration: 0.2),
                     SpokenWord(text: "Next", start: 1.3, duration: 0.8)]
        let cards = SpokenWord.titles(words, offset: 2, length: 1.8)
        precondition(cards.count == 2 && cards[0].text == "First phrase")
        precondition(cards[0].start == 2.1 && cards[1].end == 3.8)
        try store.save(timeline)
        let saved = try store.load()
        precondition(saved == timeline)
        let movie = try await Movie.make(saved, store: store)
        precondition(movie.picture.instructions.count == 2)
        precondition((movie.picture.instructions[0] as? Cut)?.titles == [])
        precondition((movie.picture.instructions[1] as? Cut)?.titles == [caption])
        precondition(movie.mix.inputParameters.count == 2)
        let tracks = try await movie.asset.loadTracks(withMediaType: .audio)
        let extra = try await tracks.last!.load(.timeRange)
        precondition(abs(extra.end.seconds - 0.8) < 0.01)
        try await movie.export(to: root.appendingPathComponent("result.mp4"))
        try store.reset()
        let reset = try store.load()
        precondition(reset.clips.isEmpty && FileManager.default.fileExists(atPath: source.path))
    }
}
