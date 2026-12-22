// What the app tells the widget: the league last opened, and the page's own numbers for it.
import Foundation

struct LastLeague: Codable, Equatable {
    var key: String        // "sleeper:<id>", "espn:<id>", or "espncfg:<id>" (private: only the page has its data)
    var sport: String      // "football" or "basketball"
    var season: Int
    var league: String
    var week: Int
    var teamId: Int
    var me: String
    var them: String?      // nil: no opponent this week
    var themId: Int?
    var myPts: Double
    var theirPts: Double
    var note: String?      // why there's no opponent

    static let slot = "lastLeague"
    /// The app and the widget share storage through an app group named in both Info.plists (set by install.sh).
    static let shared = (Bundle.main.object(forInfoDictionaryKey: "FRAppGroup") as? String).flatMap { UserDefaults(suiteName: $0) }

    static func load() -> LastLeague? {
        shared?.data(forKey: slot).flatMap { try? JSONDecoder().decode(LastLeague.self, from: $0) }
    }
    func save() { LastLeague.shared?.set(try? JSONEncoder().encode(self), forKey: LastLeague.slot) }
}
