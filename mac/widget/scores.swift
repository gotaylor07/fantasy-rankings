// The widget's own score fetching, so it works with the app closed. Follows the page's rules (template.html:
// loadSleeper, parseEspn, sleeperRounds) for which game counts as this week's.
import Foundation

struct Matchup: Codable {
    enum Phase: String, Codable { case before, live, between, final }
    var league: String
    var sport: String
    var week: Int
    var me: String
    var them: String?
    var myPts: Double
    var theirPts: Double
    var note: String?
    var phase: Phase
    var next: Date?        // next kickoff or tip-off
    var updated: Date
    var stale = false      // couldn't refresh: these are the last scores seen
}

enum Scores {
    struct Failed: Error {}
    typealias Obj = [String: Any]

    static func current() async -> Matchup? {
        guard let last = LastLeague.load() else { return nil }
        let slot = "matchup|\(last.key)|\(last.teamId)"
        do {
            let m = try await fetch(last)
            LastLeague.shared?.set(try? JSONEncoder().encode(m), forKey: slot)
            return m
        } catch {
            if var old = LastLeague.shared?.data(forKey: slot).flatMap({ try? JSONDecoder().decode(Matchup.self, from: $0) }) {
                old.stale = true
                if old.phase == .live { old.phase = .between }
                return old
            }
            var m = fromPage(last)
            m.stale = true
            return m
        }
    }

    static func fromPage(_ l: LastLeague) -> Matchup {
        Matchup(league: l.league, sport: l.sport, week: l.week, me: l.me, them: l.them, myPts: l.myPts, theirPts: l.theirPts,
                note: l.note, phase: l.myPts + l.theirPts > 0 ? .between : .before, next: nil, updated: Date())
    }

    static func fetch(_ l: LastLeague) async throws -> Matchup {
        let id = String(l.key.drop { $0 != ":" }.dropFirst())
        guard !id.isEmpty, id.allSatisfy(\.isNumber) else { throw Failed() }
        let nfl = l.sport == "football"
        guard let state = try await json("https://api.sleeper.app/v1/state/\(nfl ? "nfl" : "nba")") as? Obj,
              let week = int(state["display_week"]) ?? int(state["week"]) else { throw Failed() }
        var m: Matchup
        if l.key.hasPrefix("sleeper:") { m = try await sleeper(l, id, week) }
        else if l.key.hasPrefix("espn:") { m = try await espn(l, id, week) }
        else { m = fromPage(l); m.stale = true }   // a private league: only as fresh as the site's last build
        if let g = try? await games(nfl, m.week) {
            m.next = g.next
            m.phase = g.live ? .live : nfl && g.done ? .final : m.myPts + m.theirPts > 0 ? .between : .before
        }
        return m
    }

    // MARK: Sleeper

    static func sleeper(_ l: LastLeague, _ id: String, _ week: Int) async throws -> Matchup {
        let base = "https://api.sleeper.app/v1/league/\(id)"
        async let leagueJ = json(base), usersJ = json(base + "/users"), rostersJ = json(base + "/rosters")
        async let rowsJ = json(base + "/matchups/\(week)")
        guard let league = try await leagueJ as? Obj, let users = try await usersJ as? [Obj],
              let rosters = try await rostersJ as? [Obj], let rows = try await rowsJ as? [Obj] else { throw Failed() }

        func name(_ roster: Int) -> String {
            let owner = rosters.first { int($0["roster_id"]) == roster }?["owner_id"] as? String
            let u = users.first { $0["user_id"] as? String == owner }
            let team = (u?["metadata"] as? Obj)?["team_name"] as? String
            return team.flatMap { $0.isEmpty ? nil : $0 } ?? u?["display_name"] as? String ?? "Team \(roster)"
        }
        // A two-week playoff round adds up both weeks.
        var lists = [rows]
        let st = league["settings"] as? Obj ?? [:]
        if let first = roundStart(st, week), first < week, let earlier = try await json(base + "/matchups/\(first)") as? [Obj] { lists.append(earlier) }
        func points(_ roster: Int) -> Double {
            lists.reduce(0) { $0 + (num($1.first { int($0["roster_id"]) == roster }?["points"]) ?? 0) }
        }

        let mine = rows.first { int($0["roster_id"]) == l.teamId }
        var opponent: Int?
        if l.week == week { opponent = l.themId }   // the page also reads the playoff bracket
        if opponent == nil, let game = int(mine?["matchup_id"]) {
            opponent = rows.first { int($0["matchup_id"]) == game && int($0["roster_id"]) != l.teamId }.flatMap { int($0["roster_id"]) }
        }
        return Matchup(league: league["name"] as? String ?? l.league, sport: l.sport, week: week, me: name(l.teamId),
                       them: opponent.map(name), myPts: points(l.teamId), theirPts: opponent.map(points) ?? 0,
                       note: l.week == week ? l.note : nil, phase: .before, next: nil, updated: Date())
    }

    /// First week of the playoff round that covers this week.
    static func roundStart(_ st: Obj, _ week: Int) -> Int? {
        let start = int(st["playoff_week_start"]) ?? 0, type = int(st["playoff_round_type"]) ?? 0
        guard start > 0, week >= start else { return nil }
        let rounds = max(1, Int(ceil(log2(Double(max(2, int(st["playoff_teams"]) ?? 6))))))
        var w = start
        for r in 0..<rounds {
            let length = type == 2 || (type == 1 && r == rounds - 1) ? 2 : 1
            if week < w + length { return w }
            w += length
        }
        return nil
    }

    // MARK: ESPN (public leagues)

    static func espn(_ l: LastLeague, _ id: String, _ week: Int) async throws -> Matchup {
        let game = l.sport == "football" ? "ffl" : "fba"
        let views = ["mSettings", "mTeam", "mMatchupScore", "mLiveScoring", "mStatus"].map { "view=" + $0 }.joined(separator: "&")
        guard let raw = try await json("https://lm-api-reads.fantasy.espn.com/apis/v3/games/\(game)/seasons/\(l.season)/segments/0/leagues/\(id)?\(views)") as? Obj,
              let teams = raw["teams"] as? [Obj], let schedule = raw["schedule"] as? [Obj] else { throw Failed() }
        let settings = raw["settings"] as? Obj ?? [:]
        var period = int((raw["status"] as? Obj)?["currentMatchupPeriod"]) ?? week
        if l.sport == "football", let periods = (settings["scheduleSettings"] as? Obj)?["matchupPeriods"] as? [String: [Int]],
           let p = periods.first(where: { $0.value.contains(week) }) { period = Int(p.key) ?? period }

        func name(_ team: Int?) -> String {
            guard let t = teams.first(where: { int($0["id"]) == team }) else { return "Team \(team ?? 0)" }
            if let n = t["name"] as? String, !n.isEmpty { return n }
            let n = [t["location"], t["nickname"]].compactMap { $0 as? String }.joined(separator: " ").trimmingCharacters(in: .whitespaces)
            return n.isEmpty ? "Team \(team ?? 0)" : n
        }
        // totalPoints stays 0 until a week is final; the running score is totalPointsLive.
        func points(_ side: Obj?) -> Double { max(num(side?["totalPoints"]) ?? 0, num(side?["totalPointsLive"]) ?? 0) }

        var m = Matchup(league: settings["name"] as? String ?? l.league, sport: l.sport, week: l.sport == "football" ? week : period,
                        me: name(l.teamId), them: nil, myPts: 0, theirPts: 0, note: l.week == week ? l.note : nil,
                        phase: .before, next: nil, updated: Date())
        for g in schedule where int(g["matchupPeriodId"]) == period {
            let home = g["home"] as? Obj, away = g["away"] as? Obj
            guard let h = int(home?["teamId"]) else { continue }
            let a = int(away?["teamId"])
            guard h == l.teamId || a == l.teamId else { continue }
            let (mine, theirs) = h == l.teamId ? (home, away) : (away, home)
            m.myPts = points(mine)
            if let t = int(theirs?["teamId"]) { m.them = name(t); m.theirPts = points(theirs) }
            break
        }
        return m
    }

    // MARK: Real games, for "Live" and for when to look again

    static func games(_ nfl: Bool, _ week: Int) async throws -> (live: Bool, done: Bool, next: Date?) {
        let base = "https://site.api.espn.com/apis/site/v2/sports/"
        let url = nfl ? base + "football/nfl/scoreboard?seasontype=2&week=\(week)" : base + "basketball/nba/scoreboard"
        guard let events = (try await json(url) as? Obj)?["events"] as? [Obj] else { throw Failed() }
        let parse = ISO8601DateFormatter()
        parse.formatOptions = [.withInternetDateTime]
        let list = events.map { e -> (String, Date?) in
            let s = ((e["status"] as? Obj)?["type"] as? Obj)?["state"] as? String ?? ""
            return (s, (e["date"] as? String).flatMap { parse.date(from: $0.replacingOccurrences(of: "Z", with: ":00Z")) ?? parse.date(from: $0) })
        }
        return (list.contains { $0.0 == "in" }, !list.isEmpty && list.allSatisfy { $0.0 == "post" },
                list.filter { $0.0 == "pre" }.compactMap(\.1).min())
    }

    // MARK: Helpers

    static func int(_ v: Any?) -> Int? { (v as? NSNumber)?.intValue }
    static func num(_ v: Any?) -> Double? { (v as? NSNumber)?.doubleValue }

    static func json(_ url: String) async throws -> Any {
        var u = url
        // Sleeper's CDN can hold scores for minutes; a changing parameter gets fresh ones (as the page does).
        if u.contains("/matchups/") { u += "?_=\(Int(Date().timeIntervalSince1970))" }
        var req = URLRequest(url: URL(string: u)!, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 12)
        req.httpShouldHandleCookies = false
        let (data, resp) = try await URLSession.shared.data(for: req)
        guard (resp as? HTTPURLResponse)?.statusCode == 200 else { throw Failed() }
        return try JSONSerialization.jsonObject(with: data)
    }
}
