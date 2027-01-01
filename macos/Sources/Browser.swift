import Cocoa
import WebKit

/// One window with one web view. A terminal window shows the ZEUS server; a book window shows
/// the options book from inside the app, or its pages on the web.
final class Browser: NSObject, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    enum Kind: String { case terminal, book }

    let kind: Kind
    let window: NSWindow
    let web: WKWebView
    let app: AppDelegate                    // lives as long as the app does
    var isPlaceholder = false               // the "starting" or the "did not start" page is showing
    var settled: ((String) -> Void)?        // --check: called when a load finishes or fails
    private var titleWatch: NSKeyValueObservation?
    private var destinations: [ObjectIdentifier: URL] = [:]
    private var bookAccess = false          // this web view may read the book's folder
    private var lastBringUp = Date.distantPast
    private var subtitleToken = 0
    private var updateBar: NSTitlebarAccessoryViewController?
    private var doing = ""                  // the line on the "starting" page
    private var processEnds: [Date] = []    // when the page's process ended, to stop a reload that never works

    init(app: AppDelegate, kind: Kind, configuration: WKWebViewConfiguration, frameName: String?, near: NSWindow?) {
        self.app = app
        self.kind = kind
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 1440, height: 900), configuration: configuration)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: kind == .book ? 1100 : 1440, height: 900),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        super.init()

        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = true
        web.allowsMagnification = true
        if #available(macOS 13.3, *) { web.isInspectable = true }
        let dark = NSColor(srgbRed: 14 / 255, green: 15 / 255, blue: 17 / 255, alpha: 1)
        web.underPageBackgroundColor = dark
        web.pageZoom = app.zoom(for: kind)

        window.isReleasedWhenClosed = false
        window.delegate = self
        window.minSize = NSSize(width: 520, height: 380)
        window.backgroundColor = dark
        window.title = defaultTitle
        window.tabbingMode = .disallowed
        window.contentView = web
        if app.settings.hidden {                                      // a test run: nothing for a person to see or click
            window.alphaValue = 0
            window.ignoresMouseEvents = true
        }
        if let name = frameName {
            if !window.setFrameUsingName(name) { window.center() }
            if !app.settings.hidden { window.setFrameAutosaveName(name) }   // a test run leaves the saved place alone
        } else if let near = near {
            var frame = near.frame
            frame.origin.x += 28
            frame.origin.y -= 28
            window.setFrame(frame, display: false)
        } else {
            window.center()
        }
        titleWatch = web.observe(\.title, options: [.new]) { [weak self] web, _ in
            guard let self = self else { return }
            let title = web.title ?? ""
            self.window.title = title.isEmpty ? self.defaultTitle : title
        }
    }

    var defaultTitle: String { kind == .book ? L("Options Book", "期权书") : "ZEUS Terminal" }

    // MARK: loading

    func load(_ url: URL) {
        isPlaceholder = false
        doing = ""
        if url.isFileURL {
            bookAccess = true
            web.loadFileURL(url, allowingReadAccessTo: app.bookRoot)
        } else {
            web.load(URLRequest(url: url))
        }
    }

    func showPage(_ html: String) {
        isPlaceholder = true
        web.loadHTMLString(html, baseURL: nil)
    }

    /// What the "starting" page says is going on.
    func say(_ text: String) {
        doing = text
        guard isPlaceholder, let data = try? JSONSerialization.data(withJSONObject: [text]) else { return }
        web.evaluateJavaScript("window.zeusSay && zeusSay(\(String(decoding: data, as: UTF8.self))[0])")
    }

    func updateButton(_ show: Bool) {
        if !show {
            if let old = updateBar { window.removeTitlebarAccessoryViewController(at: window.titlebarAccessoryViewControllers.firstIndex(of: old) ?? 0) }
            updateBar = nil
            return
        }
        guard updateBar == nil else { return }
        let button = NSButton(title: L("Update", "更新"), target: app, action: #selector(AppDelegate.offerUpdate(_:)))
        button.bezelStyle = .rounded
        button.controlSize = .small
        button.font = .systemFont(ofSize: NSFont.smallSystemFontSize)
        button.toolTip = L("A newer ZEUS is on GitHub", "GitHub 上有新版本")
        button.sizeToFit()
        let holder = NSView(frame: NSRect(x: 0, y: 0, width: button.frame.width + 10, height: 28))
        button.setFrameOrigin(NSPoint(x: 0, y: (holder.frame.height - button.frame.height) / 2))
        button.autoresizingMask = [.minYMargin, .maxYMargin]
        holder.addSubview(button)
        let bar = NSTitlebarAccessoryViewController()
        bar.layoutAttribute = .right
        bar.view = holder
        window.addTitlebarAccessoryViewController(bar)
        updateBar = bar
    }

    func reload() {
        if isPlaceholder && kind == .terminal { app.bringUp(self) } else { web.reload() }
    }

    func note(_ text: String) {
        subtitleToken += 1
        let token = subtitleToken
        window.subtitle = text
        DispatchQueue.main.asyncAfter(deadline: .now() + 8) { [weak self] in
            if let self = self, self.subtitleToken == token { self.window.subtitle = "" }
        }
    }

    // MARK: where a link goes

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, preferences: WKWebpagePreferences,
                 decisionHandler: @escaping (WKNavigationActionPolicy, WKWebpagePreferences) -> Void) {
        guard let url = navigationAction.request.url else { decisionHandler(.allow, preferences); return }
        if url.scheme == "zeusapp" {                                  // the buttons on the app's own pages
            decisionHandler(.cancel, preferences)
            app.command(url.host ?? "", from: self)
            return
        }
        if navigationAction.shouldPerformDownload { decisionHandler(.download, preferences); return }   // <a download>
        // no target frame: the link wants a new window, and createWebViewWith decides
        guard let frame = navigationAction.targetFrame, frame.isMainFrame else { decisionHandler(.allow, preferences); return }
        if url.isFileURL {
            guard app.isBook(url) else { decisionHandler(.cancel, preferences); return }
            let fixed = app.bookURL(for: url)                         // a folder becomes its index.html
            if fixed != url || !bookAccess {
                decisionHandler(.cancel, preferences)
                load(fixed)
                return
            }
        } else if !app.isInApp(url) {                               // another site: the default browser
            decisionHandler(.cancel, preferences)
            app.openExternal(url)
            return
        }
        decisionHandler(.allow, preferences)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationResponse: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        if let http = navigationResponse.response as? HTTPURLResponse,
           let disposition = http.value(forHTTPHeaderField: "Content-Disposition"),
           disposition.lowercased().hasPrefix("attachment") {
            decisionHandler(.download)
            return
        }
        decisionHandler(navigationResponse.canShowMIMEType ? .allow : .download)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if isPlaceholder && !doing.isEmpty { say(doing) }             // said before the page was ready
        settled?("finished")
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        let e = error as NSError
        if e.domain == NSURLErrorDomain && e.code == NSURLErrorCancelled { return }
        if e.domain == "WebKitErrorDomain" { return }
        settled?("failed: \(e.domain) \(e.code)")
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        let e = error as NSError
        if e.domain == NSURLErrorDomain && e.code == NSURLErrorCancelled { return }
        if e.domain == "WebKitErrorDomain" { return }                 // 102: the load became a download or went elsewhere
        let failing = (e.userInfo[NSURLErrorFailingURLErrorKey] as? URL) ?? webView.url
        if kind == .terminal, let url = failing, app.isServer(url), Date().timeIntervalSince(lastBringUp) > 8 {
            lastBringUp = Date()                                      // the server is gone: bring it back, then open the page
            app.bringUp(self, then: url)
            return
        }
        showPage(Pages.unreachable(failing?.absoluteString ?? "", reason: e.localizedDescription))
        settled?("failed: \(e.domain) \(e.code)")
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        if let checker = app.checker { checker.pageErrors.append("[\(checker.step)] the page's process ended") }
        let now = Date()
        processEnds = processEnds.filter { now.timeIntervalSince($0) < 30 } + [now]
        if processEnds.count > 3 {                                    // it keeps ending: say so instead of reloading for ever
            showPage(Pages.unreachable(webView.url?.absoluteString ?? "",
                                       reason: L("The page stopped working several times in a row.", "页面连续几次停止工作。")))
            return
        }
        reload()
    }

    // MARK: downloads go to ~/Downloads

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }

    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        download.delegate = self
    }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String,
                  completionHandler: @escaping (URL?) -> Void) {
        let fm = FileManager.default
        let folder = URL(fileURLWithPath: app.settings.downloadsPath, isDirectory: true)
        try? fm.createDirectory(at: folder, withIntermediateDirectories: true)
        let name = suggestedFilename.isEmpty ? "download" : suggestedFilename.replacingOccurrences(of: "/", with: "_")
        var target = folder.appendingPathComponent(name)
        let stem = target.deletingPathExtension().lastPathComponent
        let ext = target.pathExtension
        var n = 1
        while fm.fileExists(atPath: target.path) {                    // WKDownload refuses to overwrite
            n += 1
            target = folder.appendingPathComponent(ext.isEmpty ? "\(stem) \(n)" : "\(stem) \(n).\(ext)")
        }
        destinations[ObjectIdentifier(download)] = target
        completionHandler(target)
    }

    func downloadDidFinish(_ download: WKDownload) {
        guard let target = destinations.removeValue(forKey: ObjectIdentifier(download)) else { return }
        app.downloaded(target, in: self)
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        let target = destinations.removeValue(forKey: ObjectIdentifier(download))
        app.downloadFailed(target, error, in: self)
    }

    // MARK: alert, confirm, prompt, file chooser, new windows

    /// The page's dialogs are shown as the app's own modal alerts, one at a time. They are not sheets:
    /// a sheet asked for while the one before it is still closing never appears, and its question
    /// comes back answered "OK" (seen with two confirm() calls in a row).
    private func present(_ alert: NSAlert, _ done: @escaping (NSApplication.ModalResponse) -> Void) {
        if window.isMiniaturized { window.deminiaturize(nil) }
        window.makeKeyAndOrderFront(nil)
        app.checker?.answer(alert, on: window)                          // --check-native presses a button by itself
        done(alert.runModal())
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping () -> Void) {
        if let checker = app.checker, !checker.native { checker.dialogs.append("alert: \(message)"); completionHandler(); return }   // --check answers by itself
        let alert = NSAlert()
        alert.messageText = window.title
        alert.informativeText = message
        alert.addButton(withTitle: L("OK", "好"))
        present(alert) { _ in completionHandler() }
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (Bool) -> Void) {
        if let checker = app.checker, !checker.native {             // yes to the check's own question, no to the page's
            checker.dialogs.append("confirm: \(message)")
            completionHandler(message.hasPrefix("zeus check:"))
            return
        }
        let alert = NSAlert()
        alert.messageText = window.title
        alert.informativeText = message
        alert.addButton(withTitle: L("OK", "好"))
        alert.addButton(withTitle: L("Cancel", "取消"))
        present(alert) { completionHandler($0 == .alertFirstButtonReturn) }
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String, defaultText: String?,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (String?) -> Void) {
        if let checker = app.checker, !checker.native {
            checker.dialogs.append("prompt: \(prompt)")
            completionHandler(prompt.hasPrefix("zeus check:") ? (defaultText ?? "") : nil)
            return
        }
        let alert = NSAlert()
        alert.messageText = window.title
        alert.informativeText = prompt
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 340, height: 24))
        field.stringValue = defaultText ?? ""
        alert.accessoryView = field
        alert.addButton(withTitle: L("OK", "好"))
        alert.addButton(withTitle: L("Cancel", "取消"))
        alert.window.initialFirstResponder = field
        present(alert) { completionHandler($0 == .alertFirstButtonReturn ? field.stringValue : nil) }
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping ([URL]?) -> Void) {
        if let checker = app.checker, !checker.native {             // hands over the check's own file, and only to the check's own field
            checker.dialogs.append("file chooser")
            completionHandler(checker.takeUpload())
            return
        }
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        app.checker?.answer(panel, on: window)
        completionHandler(panel.runModal() == .OK ? panel.urls : nil)
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for navigationAction: WKNavigationAction,
                 windowFeatures: WKWindowFeatures) -> WKWebView? {
        let url = navigationAction.request.url
        if let url = url, !url.absoluteString.isEmpty, !app.isInApp(url) {
            app.openExternal(url)                                     // another site: the default browser
            return nil
        }
        let wanted: Kind = (url.map { app.isBook($0) } ?? false) ? .book : kind
        let child = app.addBrowser(kind: wanted, configuration: configuration, frameName: nil, near: window)
        return child.web                                              // WebKit loads the link in it
    }

    func webViewDidClose(_ webView: WKWebView) {
        window.close()
    }

    func windowWillClose(_ notification: Notification) {
        titleWatch = nil
        app.closed(self)
    }
}
