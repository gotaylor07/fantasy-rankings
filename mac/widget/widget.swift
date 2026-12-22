// The Matchup widget: this week's fantasy game in the league last opened in the app.
import AppIntents
import SwiftUI
import WidgetKit

struct Entry: TimelineEntry {
    var date: Date
    var matchup: Matchup?
}

struct Provider: TimelineProvider {
    static let sample = Matchup(league: "My League", sport: "football", week: 15, me: "Your Team", them: "Their Team", myPts: 104.6,
                                theirPts: 98.2, note: nil, phase: .live, next: nil, updated: Date())

    func placeholder(in context: Context) -> Entry { Entry(date: Date(), matchup: Self.sample) }

    func getSnapshot(in context: Context, completion: @escaping (Entry) -> Void) {
        Task {
            let m = await Scores.current()
            completion(Entry(date: Date(), matchup: m ?? (context.isPreview ? Self.sample : nil)))
        }
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<Entry>) -> Void) {
        Task {
            let m = await Scores.current()
            // macOS decides the real pace; these are the earliest times it may look again.
            let now = Date()
            var next = now.addingTimeInterval(m?.phase == .live ? 5 * 60 : m?.stale == true ? 15 * 60 : 3600)
            if m?.phase != .live, let kick = m?.next, kick > now { next = min(next, kick.addingTimeInterval(5 * 60)) }
            completion(Timeline(entries: [Entry(date: now, matchup: m)], policy: .after(next)))
        }
    }
}

/// The refresh button. The system reloads the widget once this finishes.
struct RefreshScores: AppIntent {
    static let title: LocalizedStringResource = "Refresh Scores"
    static let isDiscoverable = false
    func perform() async throws -> some IntentResult { .result() }
}

/// The site's paper, ink and marker colors.
struct Palette {
    let ink, muted, paper, marker: Color
    init(_ scheme: ColorScheme) {
        func c(_ hex: Int) -> Color { Color(red: Double(hex >> 16) / 255, green: Double(hex >> 8 & 255) / 255, blue: Double(hex & 255) / 255) }
        (ink, muted, paper, marker) = scheme == .dark ? (c(0xefe9de), c(0xa39c90), c(0x161513), c(0xef6a5a))
                                                      : (c(0x1f1b16), c(0x6b6257), c(0xf7f4ee), c(0xc8372d))
    }
}

struct MatchupView: View {
    @Environment(\.colorScheme) var scheme
    @Environment(\.widgetFamily) var family
    let entry: Entry
    var p: Palette { Palette(scheme) }

    var body: some View {
        Group {
            if let m = entry.matchup { content(m) } else { empty }
        }
        .foregroundStyle(p.ink)
        .containerBackground(p.paper, for: .widget)
        .widgetURL(URL(string: "fantasyrankings://matchup/\(entry.matchup?.sport ?? "football")"))
    }

    var empty: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("No league yet").font(.headline)
            Text("Open a league in Fantasy Rankings and its matchup shows here.").font(.caption).foregroundStyle(p.muted)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
    }

    func content(_ m: Matchup) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .firstTextBaseline) {
                Text(m.league).font(.caption.weight(.semibold)).lineLimit(1)
                Spacer(minLength: 6)
                Text(family == .systemSmall ? "Wk \(m.week)" : "Week \(m.week)").font(.caption).foregroundStyle(p.muted).fixedSize()
            }
            Spacer(minLength: 4)
            if let them = m.them {
                if family == .systemSmall {
                    row(m.me, m.myPts, m.theirPts)
                    Spacer().frame(height: 8)
                    row(them, m.theirPts, m.myPts)
                } else {
                    HStack(alignment: .top, spacing: 12) {
                        side(m.me, m.myPts, m.theirPts, .leading)
                        side(them, m.theirPts, m.myPts, .trailing)
                    }
                }
            } else {
                Text(m.note ?? "No matchup this week").font(family == .systemSmall ? .headline : .title3.weight(.semibold)).lineLimit(2)
                Text(m.me).font(.caption).foregroundStyle(p.muted).lineLimit(1)
            }
            Spacer(minLength: 4)
            HStack(spacing: 5) {
                status(m).font(.caption2).foregroundStyle(p.muted).lineLimit(1)
                Spacer(minLength: 4)
                Button(intent: RefreshScores()) { Image(systemName: "arrow.clockwise").font(.caption2.weight(.semibold)) }
                    .buttonStyle(.plain).foregroundStyle(p.muted).accessibilityLabel("Refresh scores")
            }
        }
    }

    func row(_ name: String, _ pts: Double, _ other: Double) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(name).font(.caption).foregroundStyle(p.muted).lineLimit(1)
            score(pts, other, 24)
        }
    }

    func side(_ name: String, _ pts: Double, _ other: Double, _ edge: HorizontalAlignment) -> some View {
        VStack(alignment: edge, spacing: 2) {
            Text(name).font(.subheadline).foregroundStyle(p.muted).lineLimit(1)
            score(pts, other, 36)
        }
        .frame(maxWidth: .infinity, alignment: edge == .leading ? .leading : .trailing)
    }

    /// The leader is in full ink; a lead too small for one decimal gets two.
    func score(_ pts: Double, _ other: Double, _ size: CGFloat) -> some View {
        let close = pts != other && String(format: "%.1f", pts) == String(format: "%.1f", other)
        return Text(String(format: close ? "%.2f" : "%.1f", pts))
            .font(.system(size: size, weight: pts >= other ? .bold : .regular)).monospacedDigit()
            .foregroundStyle(pts >= other ? p.ink : p.muted).lineLimit(1).minimumScaleFactor(0.6).widgetAccentable(pts > other)
    }

    @ViewBuilder func status(_ m: Matchup) -> some View {
        let at = Text(m.updated, style: .time)
        if m.stale { Text("Last seen \(at)") }
        else {
            switch m.phase {
            case .live:
                Circle().fill(p.marker).frame(width: 6, height: 6)
                Text("Live, \(at)")
            case .final: if m.them == nil { Text("Updated \(at)") } else { Text("Final") }
            case .before, .between:
                if let n = m.next, n > entry.date { Text("\(family == .systemSmall ? "Next" : "Next game") \(n.formatted(.dateTime.weekday(.abbreviated).hour().minute()))") }
                else { Text("Updated \(at)") }
            }
        }
    }
}

struct MatchupWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "Matchup", provider: Provider()) { MatchupView(entry: $0) }
            .configurationDisplayName("Matchup")
            .description("This week’s matchup and score in the league you last opened.")
            .supportedFamilies([.systemSmall, .systemMedium])
    }
}

@main
struct Widgets: WidgetBundle {
    var body: some Widget { MatchupWidget() }
}
