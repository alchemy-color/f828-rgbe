// The Mac download's window: starts the packed desktop app (Resources/server, PyInstaller) and stops it on quit.
import Cocoa
import WebKit

let server = Bundle.main.resourceURL!.appendingPathComponent("server/f828-rgbe")
let logURL = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/F828 RGBE.log")
let panelColor = NSColor(srgbRed: 0x1b/255.0, green: 0x1b/255.0, blue: 0x1d/255.0, alpha: 1)

func portIsFree(_ port: UInt16) -> Bool {
    let s = socket(AF_INET, SOCK_STREAM, 0); defer { close(s) }
    var yes: Int32 = 1; setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &yes, 4)
    var a = sockaddr_in(); a.sin_family = sa_family_t(AF_INET); a.sin_port = port.bigEndian; a.sin_addr.s_addr = inet_addr("127.0.0.1")
    return withUnsafePointer(to: &a) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(s, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) } } == 0
}

// Folders and raws dropped on the window go to the page with their paths, which a page alone never gets
final class Web: WKWebView {
    func folders(_ s: NSDraggingInfo) -> [String] { folders(s.draggingPasteboard) }
    func folders(_ b: NSPasteboard) -> [String] {
        let u = b.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL] ?? []
        return u.filter { (try? $0.resourceValues(forKeys: [.isDirectoryKey]).isDirectory) == true || $0.pathExtension.lowercased() == "srf" }.map { $0.path }
    }
    func frame(_ on: Bool) { evaluateJavaScript("typeof dropping === 'function' && dropping(\(on))", completionHandler: nil) }
    override func draggingEntered(_ s: NSDraggingInfo) -> NSDragOperation { let ok = !folders(s).isEmpty; frame(ok); return ok ? .copy : [] }
    override func draggingUpdated(_ s: NSDraggingInfo) -> NSDragOperation { folders(s).isEmpty ? [] : .copy }
    override func draggingExited(_ s: NSDraggingInfo?) { frame(false) }
    override func prepareForDragOperation(_ s: NSDraggingInfo) -> Bool { !folders(s).isEmpty }
    override func performDragOperation(_ s: NSDraggingInfo) -> Bool {
        frame(false); add(folders(s)); return true
    }
    func add(_ f: [String]) {
        callAsyncJavaScript("await addFolders(paths)", arguments: ["paths": f], in: nil, in: .page) { _ in }
    }
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    var window: NSWindow!, web: Web!, process: Process?, pipe = Pipe(), port: UInt16 = 8828, quitting = false
    var saved: [ObjectIdentifier: URL] = [:]

    func applicationDidFinishLaunching(_ n: Notification) {
        makeMenu()
        web = Web(frame: .zero, configuration: WKWebViewConfiguration())
        web.navigationDelegate = self; web.uiDelegate = self; web.underPageBackgroundColor = panelColor
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1360, height: 900), styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "F828 RGBE"; window.appearance = NSAppearance(named: .darkAqua); window.backgroundColor = panelColor; window.titlebarAppearsTransparent = true
        window.minSize = NSSize(width: 960, height: 640); window.isReleasedWhenClosed = false; window.delegate = self; window.contentView = web
        window.center(); window.setFrameAutosaveName("main"); window.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true)
        page("Starting…", ""); start()
    }

    // ---- the server
    func start() {
        while !portIsFree(port) && port < 8848 { port += 1 }       // 8828 normally: the page's own settings belong to that address
        FileManager.default.createFile(atPath: logURL.path, contents: nil)
        let p = Process(), log = try? FileHandle(forWritingTo: logURL)
        p.executableURL = server; p.arguments = ["--serve", String(port)]      // it ends when the pipe on its standard input closes, so also after a crash
        p.currentDirectoryURL = FileManager.default.homeDirectoryForCurrentUser
        p.standardInput = pipe; if let log { p.standardOutput = log; p.standardError = log }
        p.terminationHandler = { [weak self] _ in DispatchQueue.main.async { self?.stopped() } }
        do { try p.run(); process = p; poll() } catch { page("Could not start", error.localizedDescription) }
    }
    func poll() {
        guard let p = process, p.isRunning else { return }
        let u = URL(string: "http://127.0.0.1:\(port)/")!
        URLSession.shared.dataTask(with: u) { [weak self] _, r, _ in DispatchQueue.main.async {
            guard let self else { return }
            if (r as? HTTPURLResponse)?.statusCode == 200 { self.web.load(URLRequest(url: u)) }
            else { DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) { self.poll() } }
        } }.resume()
    }
    func stopped() {
        if quitting { return }
        let log = (try? String(contentsOf: logURL, encoding: .utf8)) ?? ""
        page("The app stopped", log.split(separator: "\n").suffix(6).joined(separator: "\n") + "\n\nQuit and open it again.")
    }
    func page(_ title: String, _ text: String) {
        let esc = { (s: String) in s.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;") }
        web.loadHTMLString("<body style='margin:0;height:100vh;display:grid;place-content:center;background:#1b1b1d;color:#98989f;font:13px -apple-system;text-align:center'><div style='font-size:17px;font-weight:600;color:#f7f7f8'>\(esc(title))</div><pre style='white-space:pre-wrap;max-width:640px'>\(esc(text))</pre>", baseURL: nil)
    }

    // ---- quitting: closing the window quits; asks first while DNGs are being saved
    func windowShouldClose(_ w: NSWindow) -> Bool { NSApp.terminate(nil); return false }
    func applicationShouldTerminate(_ a: NSApplication) -> NSApplication.TerminateReply {
        guard process?.isRunning == true else { return .terminateNow }
        var answered = false
        let answer = { (ok: Bool) in if !answered { answered = true; if ok { self.quitting = true; self.process?.terminate() }; a.reply(toApplicationShouldTerminate: ok) } }
        web.evaluateJavaScript("typeof converting !== 'undefined' && !!converting") { r, _ in
            guard r as? Bool == true else { return answer(true) }
            let al = NSAlert(); al.messageText = "Photos are still being saved"; al.informativeText = "Quitting now leaves the rest unsaved."
            al.addButton(withTitle: "Keep Saving"); al.addButton(withTitle: "Quit"); answered = false; answer(al.runModal() == .alertSecondButtonReturn)
        }
        return .terminateLater
    }
    func applicationSupportsSecureRestorableState(_ a: NSApplication) -> Bool { true }

    // ---- what a browser would do: outside links, dialogs, downloads
    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if a.shouldPerformDownload { return decisionHandler(.download) }
        if let u = a.request.url, ["http", "https"].contains(u.scheme ?? ""), u.host != "127.0.0.1" { NSWorkspace.shared.open(u); return decisionHandler(.cancel) }
        decisionHandler(.allow)
    }
    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let u = a.request.url, ["http", "https"].contains(u.scheme ?? "") { NSWorkspace.shared.open(u) }; return nil
    }
    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let al = NSAlert(); al.messageText = m; al.addButton(withTitle: "OK"); al.addButton(withTitle: "Cancel")
        al.beginSheetModal(for: window) { completionHandler($0 == .alertFirstButtonReturn) }
    }
    func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let al = NSAlert(); al.messageText = m; al.beginSheetModal(for: window) { _ in completionHandler() }
    }
    func webView(_ w: WKWebView, navigationAction: WKNavigationAction, didBecome d: WKDownload) { d.delegate = self }
    func download(_ d: WKDownload, decideDestinationUsing r: URLResponse, suggestedFilename name: String, completionHandler: @escaping (URL?) -> Void) {
        let dir = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask)[0], n = name as NSString
        var u = dir.appendingPathComponent(name), k = 2
        while FileManager.default.fileExists(atPath: u.path) { u = dir.appendingPathComponent("\(n.deletingPathExtension)-\(k).\(n.pathExtension)"); k += 1 }     // never overwrites
        saved[ObjectIdentifier(d)] = u; completionHandler(u)
    }
    func downloadDidFinish(_ d: WKDownload) {
        if let u = saved.removeValue(forKey: ObjectIdentifier(d)) { DistributedNotificationCenter.default().post(name: .init("com.apple.DownloadFileFinished"), object: u.path) }   // the Dock's Downloads stack bounces
    }
    func download(_ d: WKDownload, didFailWithError e: Error, resumeData: Data?) { NSAlert(error: e).beginSheetModal(for: window) }
    func webViewWebContentProcessDidTerminate(_ w: WKWebView) { w.reload() }

    func makeMenu() {
        let bar = NSMenu()
        func menu(_ t: String, _ items: [(String, Selector?, String)]) {
            let m = NSMenu(title: t), i = NSMenuItem(); i.submenu = m; bar.addItem(i)
            for (n, s, k) in items { m.addItem(n == "-" ? .separator() : NSMenuItem(title: n, action: s, keyEquivalent: k)) }
        }
        menu("F828 RGBE", [("About F828 RGBE", #selector(NSApplication.orderFrontStandardAboutPanel(_:)), ""), ("-", nil, ""), ("Hide F828 RGBE", #selector(NSApplication.hide(_:)), "h"), ("-", nil, ""), ("Quit F828 RGBE", #selector(NSApplication.terminate(_:)), "q")])
        menu("Edit", [("Undo", Selector(("undo:")), "z"), ("Redo", Selector(("redo:")), "Z"), ("-", nil, ""), ("Cut", #selector(NSText.cut(_:)), "x"), ("Copy", #selector(NSText.copy(_:)), "c"), ("Paste", #selector(NSText.paste(_:)), "v"), ("Select All", #selector(NSText.selectAll(_:)), "a")])
        menu("View", [("Reload", #selector(WKWebView.reload(_:)), "r"), ("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f")])
        menu("Window", [("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"), ("Close", #selector(NSWindow.performClose(_:)), "w")])
        if let i = bar.item(at: 2)?.submenu?.items.last { i.keyEquivalentModifierMask = [.command, .control] }
        NSApp.mainMenu = bar
    }
}

let app = NSApplication.shared, delegate = App()
app.setActivationPolicy(.regular); app.delegate = delegate; app.run()
