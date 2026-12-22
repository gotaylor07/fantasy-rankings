// Fantasy Rankings for Mac: the live site in its own window. Build and install with mac/install.sh.
import Cocoa
import WebKit
import WidgetKit

let home = URL(string: "https://gotaylor07.github.io/fantasy-rankings/")!
let basketball = home.appendingPathComponent("basketball.html")
let staleAfter: TimeInterval = 6 * 3600   // the site rebuilds daily; an app left open picks that up

/// Runs in the page: reports the league on screen (template.html's leagueCtx) and its matchup whenever they change.
let reportLeague = """
(() => {
  let sent = '';
  setInterval(() => {
    try {
      if (typeof leagueCtx === 'undefined' || !leagueCtx || leagueCtx.active.key === 'demo') return;
      const {L, A, me, active} = leagueCtx;
      const week = curWeek(L), m = weekMatchup(L, me.id, week);
      const mine = m && m.a === me.id;
      const them = m && L.teams.find(t => t.id === (mine ? m.b : m.a));
      let note = null;
      if (!them) { try { const s = playoffStatus(L, A, me.id); note = s.state === 'bye' ? 'Bye this week' : null; } catch (e) {} }
      const msg = JSON.stringify({
        key: active.key, sport: NBA ? 'basketball' : 'football', season: Number(NBA && !active.key.startsWith('sleeper:') ? D.espn_season : D.season),
        league: L.name || '', week, teamId: me.id, me: me.name, them: them ? them.name : null, themId: them ? them.id : null,
        myPts: m ? (mine ? m.ap : m.bp) : 0, theirPts: m ? (mine ? m.bp : m.ap) : 0, note});
      if (msg !== sent) { sent = msg; webkit.messageHandlers.league.postMessage(msg); }
    } catch (e) { /* the page changed: the widget keeps the last league */ }
  }, 2000);
})();
"""

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    var window: NSWindow!
    var web: WKWebView!
    var wanted = home
    var loadedAt = Date.distantPast
    var triedCache = false

    func applicationDidFinishLaunching(_ note: Notification) {
        buildMenu()
        // The default data store is kept on disk, so connected leagues and settings are remembered.
        let config = WKWebViewConfiguration()
        config.userContentController.addUserScript(WKUserScript(source: reportLeague, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        config.userContentController.add(self, name: "league")
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = true
        web.allowsMagnification = true
        web.underPageBackgroundColor = .windowBackgroundColor

        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1280, height: 860),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Fantasy Rankings"
        window.minSize = NSSize(width: 400, height: 500)
        window.isReleasedWhenClosed = false
        window.contentView = web
        window.center()
        window.setFrameAutosaveName("main")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        open(wanted)
    }

    // The league on screen changed, or its score did: tell the widget.
    func userContentController(_ c: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let url = message.frameInfo.request.url, isOurs(url),
              let text = message.body as? String,
              let league = try? JSONDecoder().decode(LastLeague.self, from: Data(text.utf8)), league != LastLeague.load() else { return }
        league.save()
        WidgetCenter.shared.reloadAllTimelines()
    }

    // A click on the widget: fantasyrankings://matchup/<sport> opens that league's Matchup tab.
    func application(_ app: NSApplication, open urls: [URL]) {
        guard let url = urls.first, url.host == "matchup" else { return }
        let page = url.lastPathComponent == "basketball" ? basketball : home
        let target = URL(string: page.absoluteString + "#league&sub=matchup")!
        if web == nil { wanted = target; return }   // still launching
        window.makeKeyAndOrderFront(nil)
        // Already on that sport's page: switch tabs in place (a change after # alone wouldn't load anything).
        let here = web.url?.lastPathComponent == "basketball.html"
        if let url = web.url, isOurs(url), here == (page == basketball), !web.isLoading {
            web.evaluateJavaScript("leagueSub = 'matchup'; setHash({sub: 'matchup'}); show('league'); 1") { _, error in
                if error != nil { self.open(target) }
            }
        } else { open(target) }
    }

    // Closing the window keeps the app in the Dock; clicking the icon brings the window back.
    func applicationShouldHandleReopen(_ app: NSApplication, hasVisibleWindows: Bool) -> Bool {
        if !hasVisibleWindows { window.makeKeyAndOrderFront(nil) }
        return true
    }

    func applicationDidBecomeActive(_ note: Notification) {
        if web != nil, loadedAt != .distantPast, Date().timeIntervalSince(loadedAt) > staleAfter { reload(nil) }
    }

    func open(_ url: URL) {
        wanted = url
        triedCache = false
        web.load(URLRequest(url: url, cachePolicy: .reloadRevalidatingCacheData))
    }

    @objc func reload(_ sender: Any?) { open(web.url.flatMap { isOurs($0) ? $0 : nil } ?? wanted) }
    @objc func showFootball(_ sender: Any?) { window.makeKeyAndOrderFront(nil); open(home) }
    @objc func showBasketball(_ sender: Any?) { window.makeKeyAndOrderFront(nil); open(basketball) }
    @objc func zoomIn(_ sender: Any?) { web.pageZoom = min(web.pageZoom + 0.1, 2.5) }
    @objc func zoomOut(_ sender: Any?) { web.pageZoom = max(web.pageZoom - 0.1, 0.5) }
    @objc func zoomReset(_ sender: Any?) { web.pageZoom = 1 }

    func isOurs(_ url: URL) -> Bool { url.host == home.host && url.path.hasPrefix("/fantasy-rankings") }

    // MARK: Navigation

    func openOutside(_ url: URL) {
        if ["http", "https", "mailto"].contains(url.scheme ?? "") { NSWorkspace.shared.open(url) }
    }

    // Links that leave the site open in the default browser.
    func webView(_ web: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
        if let url = action.request.url, action.targetFrame?.isMainFrame == true,
           url.scheme != "about", !isOurs(url) {
            openOutside(url)
            return decisionHandler(.cancel)
        }
        decisionHandler(.allow)
    }

    func webView(_ web: WKWebView, createWebViewWith config: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = action.request.url { openOutside(url) }
        return nil
    }

    func webView(_ web: WKWebView, didFinish nav: WKNavigation!) {
        if let url = web.url, isOurs(url) { wanted = url; loadedAt = Date() }
    }

    func webView(_ web: WKWebView, didFailProvisionalNavigation nav: WKNavigation!, withError error: Error) {
        if (error as NSError).code == NSURLErrorCancelled || (error as NSError).domain == "WebKitErrorDomain" { return }
        if !triedCache {   // offline: the last copy this Mac loaded
            triedCache = true
            web.load(URLRequest(url: wanted, cachePolicy: .returnCacheDataDontLoad))
            return
        }
        let alert = NSAlert()
        alert.messageText = "Can’t load the rankings"
        alert.informativeText = "Check your internet connection, then try again."
        alert.addButton(withTitle: "Try Again")
        alert.addButton(withTitle: "Cancel")
        alert.beginSheetModal(for: window) { if $0 == .alertFirstButtonReturn { self.open(self.wanted) } }
    }

    func webViewWebContentProcessDidTerminate(_ web: WKWebView) { reload(nil) }

    // MARK: The page's own alert() and confirm()

    func webView(_ web: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor () -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.beginSheetModal(for: window) { _ in completionHandler() }
    }

    func webView(_ web: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.addButton(withTitle: "OK")
        alert.addButton(withTitle: "Cancel")
        alert.beginSheetModal(for: window) { completionHandler($0 == .alertFirstButtonReturn) }
    }

    // MARK: Menus

    func buildMenu() {
        let bar = NSMenu()
        func menu(_ title: String, _ items: [NSMenuItem]) -> NSMenu {
            let top = NSMenuItem(), sub = NSMenu(title: title)
            items.forEach(sub.addItem)
            top.submenu = sub
            bar.addItem(top)
            return sub
        }
        func item(_ title: String, _ action: Selector, _ key: String = "",
                  _ mods: NSEvent.ModifierFlags = .command) -> NSMenuItem {
            let i = NSMenuItem(title: title, action: action, keyEquivalent: key)
            i.keyEquivalentModifierMask = mods
            return i
        }
        _ = menu("Fantasy Rankings", [
            item("About Fantasy Rankings", #selector(NSApplication.orderFrontStandardAboutPanel(_:))), .separator(),
            item("Hide Fantasy Rankings", #selector(NSApplication.hide(_:)), "h"),
            item("Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]), .separator(),
            item("Quit Fantasy Rankings", #selector(NSApplication.terminate(_:)), "q")])
        _ = menu("Edit", [
            item("Undo", Selector(("undo:")), "z"), item("Redo", Selector(("redo:")), "z", [.command, .shift]), .separator(),
            item("Cut", #selector(NSText.cut(_:)), "x"), item("Copy", #selector(NSText.copy(_:)), "c"),
            item("Paste", #selector(NSText.paste(_:)), "v"), item("Select All", #selector(NSText.selectAll(_:)), "a")])
        _ = menu("View", [
            item("Football", #selector(showFootball(_:)), "1"), item("Basketball", #selector(showBasketball(_:)), "2"), .separator(),
            item("Reload", #selector(reload(_:)), "r"), .separator(),
            item("Actual Size", #selector(zoomReset(_:)), "0"), item("Zoom In", #selector(zoomIn(_:)), "="),
            item("Zoom Out", #selector(zoomOut(_:)), "-"), .separator(),
            item("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control])])
        NSApp.windowsMenu = menu("Window", [
            item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"),
            item("Close", #selector(NSWindow.performClose(_:)), "w")])
        NSApp.mainMenu = bar
    }

    // Right-click the Dock icon to jump to a sport.
    func applicationDockMenu(_ app: NSApplication) -> NSMenu? {
        let m = NSMenu()
        m.addItem(withTitle: "Football", action: #selector(showFootball(_:)), keyEquivalent: "")
        m.addItem(withTitle: "Basketball", action: #selector(showBasketball(_:)), keyEquivalent: "")
        return m
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
