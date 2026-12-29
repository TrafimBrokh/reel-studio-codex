import Foundation

/// A date restricts the Photos fetch. Every remaining term must occur in a sampled
/// frame, possibly across multiple frames. Match whole words so "cat" skips "catch".
struct PhotoSearchQuery {
    enum Invalid: Error { case empty, date }

    let dates: Range<Date>?
    private let terms: [Set<String>]
    var needsVision: Bool { !terms.isEmpty }

    static func words(_ text: String) -> [String] {
        text.lowercased().replacingOccurrences(of: "ё", with: "е")
            .split { !$0.isLetter && !$0.isNumber }.map(String.init)
    }

    // Vision can read an uppercase Cyrillic sign such as ОСТАНОВКА as OCTAHOBKA.
    // Keep the original OCR tokens as well as a Cyrillic reading of lookalikes.
    private static let cyrillic = Dictionary(uniqueKeysWithValues: zip("ABCEHKMOPTX", "АВСЕНКМОРТХ"))

    static func printedWords(_ text: String) -> [String] {
        let alternative = String(text.map { cyrillic[$0] ?? $0 })
        return words(text) + (alternative == text ? [] : words(alternative))
    }

    private static let aliases = [
        "cat cats kitten кот кота котом кошка кошку кошкой котенок котята кошки",
        "dog dogs puppy собака собаку собаки собакой пес щенок",
        "animal animals pet pets животные животное питомцы",
        "beach пляж пляже пляжа", "ocean sea море моря океан",
        "mountain mountains гора горы горах", "forest woods лес лесу",
        "snow снег снегу", "sunset закат закате", "sky небо небе",
        "flower flowers цветы цветами", "tree trees дерево деревья",
        "car cars automobile машина машину машины машине машиной авто",
        "bicycle bike велосипед велосипеде", "train поезд поезде",
        "airplane plane самолет самолете", "city город городе",
        "food meal еда еду едой", "coffee кофе", "cake торт",
        "person people human люди человек людьми", "child children kid ребенок дети",
        "sports sport спорт", "water вода воду воде", "bird birds птица птицы"
    ].map { Set(words($0)) }

    init(_ text: String, now: Date = Date(), calendar: Calendar = .current) throws {
        var input = text.lowercased()
        var bounds: Range<Date>?
        if let range = input.range(of: #"\b\d{4}-\d{2}-\d{2}\b"#, options: .regularExpression) {
            let parts = input[range].split(separator: "-").compactMap { Int($0) }
            var iso = Calendar(identifier: .gregorian)
            iso.timeZone = calendar.timeZone
            guard parts.count == 3,
                  let date = iso.date(from: DateComponents(year: parts[0], month: parts[1], day: parts[2])),
                  iso.component(.month, from: date) == parts[1],
                  iso.component(.day, from: date) == parts[2],
                  let interval = iso.dateInterval(of: .day, for: date)
            else { throw Invalid.date }
            bounds = interval.start..<interval.end
            input.removeSubrange(range)
        }

        // Match a whole phrase before stripping prepositions from the remaining text.
        let periods: [(Calendar.Component, Int, [String])] = [
            (.day, 0, ["сегодня", "today"]),
            (.day, -2, ["позавчера", "day before yesterday"]),
            (.day, -1, ["вчера", "yesterday"]),
            (.weekOfYear, 0, ["на этой неделе", "эту неделю", "this week"]),
            (.weekOfYear, -1, ["на прошлой неделе", "прошлую неделю", "last week"]),
            (.month, 0, ["в этом месяце", "этот месяц", "this month"]),
            (.month, -1, ["в прошлом месяце", "прошлый месяц", "last month"])
        ]
        var phrase = " " + Self.words(input).joined(separator: " ") + " "
        for (unit, offset, names) in periods {
            for name in names {
                guard let range = phrase.range(of: " \(name) ") else { continue }
                guard bounds == nil, let anchor = calendar.date(byAdding: unit, value: offset, to: now),
                      let period = calendar.dateInterval(of: unit, for: anchor)
                else { throw Invalid.date }
                bounds = period.start..<period.end
                phrase.replaceSubrange(range, with: " ")
            }
        }

        let ignore = Set(Self.words("видео ролик клип найди покажи с со в на и за video clip find show with a the and on in from of"))
        let tokens = Self.words(phrase).filter { !ignore.contains($0) }
        guard !tokens.isEmpty || bounds != nil else { throw Invalid.empty }
        dates = bounds
        terms = tokens.map { term in Self.aliases.first { $0.contains(term) } ?? [term] }
    }

    func matches(_ evidence: Set<String>) -> Bool {
        terms.allSatisfy { !$0.isDisjoint(with: evidence) }
    }
}
