import Cocoa
import WebKit

final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuItemValidation, WKScriptMessageHandler {
    let settings: Settings
    let server: Server
    let updater: Updater
    private let bundledBook: URL                 // Contents/Resources/book: the book's web pages as of the build
    var browsers: [Browser] = []
    var checker: Checker?
    private var zooms: [String: CGFloat] = [:]   // the zoom of each kind of window in this run
    /// One store for every window: the page's saved choices stay between starts. A --check run
    /// uses a store in memory and leaves nothing behind.
    private lazy var store: WKWebsiteDataStore = settings.check != nil && !settings.checkKeep ? .nonPersistent() : .default()

    override init() {
        let s = Settings.load()
        settings = s
        server = Server(s)
        updater = Updater(s, server)
        bundledBook = (Bundle.main.resourceURL ?? URL(fileURLWithPath: "/")).appendingPathComponent("book", isDirectory: true).standardizedFileURL
        super.init()
    }

    // MARK: start

    func applicationDidFinishLaunching(_ notification: Notification) {
        if let out = settings.check { checker = Checker(app: self, out: out) }
        NSApp.mainMenu = buildMenu()
        let main = addBrowser(kind: .terminal, configuration: makeConfiguration(), frameName: "ZEUSTerminalMain", near: nil)
        if checker == nil && !settings.hidden { NSApp.activate(ignoringOtherApps: true) }   // a test run stays in the background
        updater.changed = { [weak self] in self?.showUpdateButton() }
        main.showPage(Pages.starting(settings))
        updater.prepare(say: { [weak main] text in main?.say(text) }) { [weak self] problem in
            guard let self = self else { return }
            if let problem = problem {                                // no copy of ZEUS and no server: only possible before the first download
                main.showPage(Pages.failed(self.settings, reason: problem, tail: ""))
                self.checker?.start(main, serverUp: false)
                return
            }
            self.open(main)
        }
    }

    private func open(_ main: Browser) {
        bringUp(main) { [weak self] up in
            if self?.settings.hidden == false { self?.updater.startChecking() }
            if let checker = self?.checker { checker.start(main, serverUp: up) }
            if let file = self?.settings.snapshot { self?.savePicture(of: main, to: file, after: 6) }
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag { newWindow(nil) }
        return true
    }

    func applicationSupportsSecureRestorableState(_ app: NSApplication) -> Bool { true }

    /// --snapshot FILE: what the page shows, drawn by the web view itself, with its address and title beside it.
    func savePicture(of browser: Browser, to file: String, after seconds: Double) {
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds) {
            browser.web.takeSnapshot(with: nil) { image, _ in
                if let tiff = image?.tiffRepresentation, let bitmap = NSBitmapImageRep(data: tiff),
                   let png = bitmap.representation(using: .png, properties: [:]) {
                    FileManager.default.createFile(atPath: file, contents: png)
                }
                let note = "\(browser.web.url?.absoluteString ?? "")\n\(browser.window.title)\nwindow on screen: \(browser.window.isVisible)\n"
                FileManager.default.createFile(atPath: file + ".txt", contents: Data(note.utf8))
                NSApp.terminate(nil)                                  // the server keeps running, as after Quit
            }
        }
    }

    // MARK: windows

    func makeConfiguration() -> WKWebViewConfiguration {
        let c = WKWebViewConfiguration()
        c.websiteDataStore = store
        c.preferences.javaScriptCanOpenWindowsAutomatically = true
        c.preferences.isElementFullscreenEnabled = true
        if c.preferences.responds(to: NSSelectorFromString("_setDeveloperExtrasEnabled:")) {
            c.preferences.setValue(true, forKey: "developerExtrasEnabled")   // right click → Inspect Element
        }
        c.applicationNameForUserAgent = "ZEUSTerminalApp/1.0"
        if checker != nil {                                           // --check: collect script errors
            let source = """
                window.addEventListener('error', function (e) {
                  window.webkit.messageHandlers.zeus.postMessage(location.pathname + ': ' + e.message + ' (' + (e.filename || '').split('/').pop() + ':' + e.lineno + ')');
                });
                window.addEventListener('unhandledrejection', function (e) {
                  window.webkit.messageHandlers.zeus.postMessage(location.pathname + ': unhandled rejection: ' + (e.reason && (e.reason.message || e.reason)));
                });
                """
            c.userContentController.addUserScript(WKUserScript(source: source, injectionTime: .atDocumentStart, forMainFrameOnly: false))
            c.userContentController.add(self, name: "zeus")
        }
        return c
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        if let checker = checker { checker.pageErrors.append("[\(checker.step)] \(message.body)") }
    }

    @discardableResult
    func addBrowser(kind: Browser.Kind, configuration: WKWebViewConfiguration, frameName: String?, near: NSWindow?) -> Browser {
        let name = frameName.flatMap { n in browsers.contains { $0.window.frameAutosaveName == n } ? nil : n }
        let browser = Browser(app: self, kind: kind, configuration: configuration, frameName: name,
                              near: near ?? (name == nil ? browsers.last?.window : nil))
        browsers.append(browser)
        browser.window.makeKeyAndOrderFront(nil)
        return browser
    }

    func closed(_ browser: Browser) {
        DispatchQueue.main.async { self.browsers.removeAll { $0 === browser } }
    }

    var keyBrowser: Browser? {
        browsers.first { $0.window.isKeyWindow } ?? browsers.first { $0.window.isMainWindow } ?? browsers.last
    }

    // MARK: the server

    /// Show the terminal in a window: at once when the server answers, after starting it when not.
    func bringUp(_ browser: Browser, then target: URL? = nil, done: ((Bool) -> Void)? = nil) {
        browser.showPage(Pages.starting(settings))
        server.startAndWait { [weak self, weak browser] problem in
            guard let self = self, let browser = browser else { return }
            if let problem = problem {
                browser.showPage(Pages.failed(self.settings, reason: problem, tail: self.server.logTail()))
            } else {
                browser.load(target ?? self.settings.base)
            }
            done?(problem == nil)
        }
    }

    /// Stop the server, start it again, and put every terminal window back on its page.
    func restart(_ done: @escaping (String?) -> Void) {
        let terminals = browsers.filter { $0.kind == .terminal }
        let pages = terminals.map { b -> URL? in (b.web.url.map { self.isServer($0) } ?? false) ? b.web.url : nil }
        terminals.forEach { $0.showPage(Pages.starting(settings)) }
        server.stop { problem in
            if let problem = problem {
                for (browser, page) in zip(terminals, pages) { browser.load(page ?? self.settings.base) }
                self.tell(problem)
                done(problem)
                return
            }
            self.server.startAndWait { problem in
                for (browser, page) in zip(terminals, pages) {
                    if let problem = problem {
                        browser.showPage(Pages.failed(self.settings, reason: problem, tail: self.server.logTail()))
                    } else {
                        browser.load(page ?? self.settings.base)
                    }
                }
                done(problem)
            }
        }
    }

    @objc func restartServer(_ sender: Any?) {
        guard ask(L("Restart the ZEUS server on port \(settings.port)?", "重启 \(settings.port) 端口上的 ZEUS 服务？"),
                  L("Jobs that are running in the server stop. The pages come back when it answers again.",
                    "服务里正在跑的任务会停。服务恢复后页面会自己回来。"),
                  L("Restart", "重启")) else { return }
        restart { _ in }
    }

    @objc func quitAndStopServer(_ sender: Any?) {
        guard ask(L("Quit and stop the ZEUS server on port \(settings.port)?", "退出并停止 \(settings.port) 端口上的 ZEUS 服务？"),
                  L("The jobs that run after the close will not run until the server is started again.",
                    "服务停掉后，收盘后的定时任务不会再跑，直到下次启动。"),
                  L("Quit and Stop", "退出并停止")) else { return }
        server.stop { problem in
            if let problem = problem { self.tell(problem); return }
            NSApp.terminate(nil)
        }
    }

    @objc func showLog(_ sender: Any?) {
        let url = URL(fileURLWithPath: settings.logPath)
        if FileManager.default.fileExists(atPath: url.path) {
            NSWorkspace.shared.activateFileViewerSelecting([url])
        } else {
            tell(L("There is no log yet at \(settings.logPath). It is written when this app starts the server.",
                   "\(settings.logPath) 还不存在。由这个应用启动服务时才会写它。"))
        }
    }

    /// The buttons on the app's own pages: zeusapp://retry, zeusapp://log
    func command(_ name: String, from browser: Browser) {
        switch name {
        case "retry":
            guard updater.enabled && !updater.hasCopy else { bringUp(browser); return }
            browser.showPage(Pages.starting(settings))
            updater.prepare(say: { [weak browser] text in browser?.say(text) }) { [weak self, weak browser] problem in
                guard let self = self, let browser = browser else { return }
                if let problem = problem { browser.showPage(Pages.failed(self.settings, reason: problem, tail: "")) } else { self.open(browser) }
            }
        case "log": showLog(nil)
        default: break
        }
    }

    // MARK: which address is what

    func isServer(_ url: URL) -> Bool {
        guard let scheme = url.scheme?.lowercased(), scheme == "http" || scheme == "https" else { return false }
        return AppDelegate.isLoopback(url.host) && (url.port ?? (scheme == "https" ? 443 : 80)) == settings.port
    }

    static func isLoopback(_ host: String?) -> Bool {
        ["127.0.0.1", "localhost", "::1", "[::1]"].contains((host ?? "").lowercased())
    }

    func isBookSite(_ url: URL) -> Bool {
        guard let site = URL(string: settings.bookSite), let host = url.host, host.lowercased() == site.host?.lowercased() else { return false }
        let prefix = site.path.hasSuffix("/") ? site.path : site.path + "/"
        return (url.path + "/").hasPrefix(prefix)
    }

    /// The folder with the book's pages: the app's copy of the repository, which updates itself, or
    /// the pages that came with the app.
    var bookRoot: URL {
        let site = URL(fileURLWithPath: settings.dirPath + "/site", isDirectory: true).standardizedFileURL
        return updater.enabled && FileManager.default.fileExists(atPath: site.path + "/book/index.html") ? site : bundledBook
    }

    func isBookFile(_ url: URL) -> Bool {
        guard url.isFileURL else { return false }
        let path = url.standardizedFileURL.path
        return [bookRoot, bundledBook].contains { path == $0.path || path.hasPrefix($0.path + "/") }
    }

    func isBook(_ url: URL) -> Bool { isBookFile(url) || isBookSite(url) }

    /// Pages that stay in the app: this Mac, the book in the app and the book's web site.
    func isInApp(_ url: URL) -> Bool {
        switch (url.scheme ?? "").lowercased() {
        case "about", "blob", "data", "zeusapp", "": return true
        case "file": return isBookFile(url)
        case "http", "https": return AppDelegate.isLoopback(url.host) || isBookSite(url)
        default: return false
        }
    }

    func openExternal(_ url: URL) {
        if let checker = checker { checker.external.append(url.absoluteString); return }
        NSWorkspace.shared.open(url)
    }

    /// The book's pages link to folders ("./", "play/ch12/", "../zh/book/"). A file:// address of a
    /// folder shows nothing, so it becomes the index.html inside. A page that is not in the app,
    /// such as the web site's home page, becomes the same page on the web.
    func bookURL(for url: URL) -> URL {
        guard isBookFile(url) else { return url }
        let fm = FileManager.default
        let path = url.standardizedFileURL.path
        let root = [bookRoot, bundledBook].first { path == $0.path || path.hasPrefix($0.path + "/") } ?? bookRoot
        var rest = String(path.dropFirst(root.path.count))
        while rest.hasPrefix("/") { rest.removeFirst() }
        // the web site's other pages are in the repository's site folder too; they open on the web
        let inBook = ["book", "zh/book", "icons", "style.css"].contains { rest == $0 || rest.hasPrefix($0 + "/") }
        var isFolder: ObjCBool = false
        if inBook, fm.fileExists(atPath: path, isDirectory: &isFolder) {
            if !isFolder.boolValue { return url }
            let index = URL(fileURLWithPath: path, isDirectory: true).appendingPathComponent("index.html")
            if fm.fileExists(atPath: index.path) { return AppDelegate.with(fragment: url.fragment, index) }
        }
        if !rest.isEmpty && (isFolder.boolValue || url.hasDirectoryPath) && !rest.hasSuffix("/") { rest += "/" }
        let encoded = rest.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? rest
        let online = settings.bookSiteURL(encoded)
        return AppDelegate.with(fragment: url.fragment, online)
    }

    static func with(fragment: String?, _ url: URL) -> URL {
        guard let fragment = fragment, !fragment.isEmpty, var parts = URLComponents(url: url, resolvingAgainstBaseURL: true) else { return url }
        parts.fragment = fragment
        return parts.url ?? url
    }

    // MARK: the book

    func bookIndex(_ language: String) -> URL {
        bookRoot.appendingPathComponent(language == "zh" ? "zh/book/index.html" : "book/index.html")
    }

    func bookPDF(_ language: String) -> URL {
        bookRoot.appendingPathComponent(language == "zh" ? "zh/book/options-learn-only-three-things-zh.pdf"
                                                         : "book/options-learn-only-three-things.pdf")
    }

    func bookOnline(_ language: String) -> URL {
        settings.bookSiteURL(language == "zh" ? "zh/book/" : "book/")
    }

    func bookWindow() -> Browser {
        if let open = browsers.first(where: { $0.kind == .book }) {
            open.window.makeKeyAndOrderFront(nil)
            return open
        }
        return addBrowser(kind: .book, configuration: makeConfiguration(), frameName: "ZEUSBook", near: nil)
    }

    func showBook(_ file: URL, online language: String) {
        // a build made without the book (no network on the first build) falls back to the web
        bookWindow().load(FileManager.default.fileExists(atPath: file.path) ? file : bookOnline(language))
    }

    var systemLanguage: String { systemIsChinese ? "zh" : "en" }
    @objc func openBook(_ sender: Any?) { showBook(bookIndex(systemLanguage), online: systemLanguage) }
    @objc func openBookChinese(_ sender: Any?) { showBook(bookIndex("zh"), online: "zh") }
    @objc func openBookEnglish(_ sender: Any?) { showBook(bookIndex("en"), online: "en") }
    @objc func openPDFChinese(_ sender: Any?) { showBook(bookPDF("zh"), online: "zh") }
    @objc func openPDFEnglish(_ sender: Any?) { showBook(bookPDF("en"), online: "en") }
    @objc func openBookOnline(_ sender: Any?) { bookWindow().load(bookOnline(systemLanguage)) }

    // MARK: downloads

    func downloaded(_ file: URL, in browser: Browser) {
        checker?.saved.append(file.path)
        browser.note(L("Saved to ", "已保存到 ") + (file.path as NSString).abbreviatingWithTildeInPath)
        // makes the Downloads stack in the Dock bounce, as it does for Safari
        DistributedNotificationCenter.default().postNotificationName(NSNotification.Name("com.apple.DownloadFileFinished"),
                                                                     object: file.path, userInfo: nil, deliverImmediately: true)
    }

    func downloadFailed(_ file: URL?, _ error: Error, in browser: Browser) {
        checker?.saved.append("FAILED \(file?.path ?? "?"): \(error.localizedDescription)")
        if checker == nil {
            tell(L("The download was not saved", "下载没有保存成功") + ": " + error.localizedDescription)
        }
    }

    // MARK: small dialogs of the app itself

    func ask(_ question: String, _ detail: String, _ yes: String) -> Bool {
        if checker != nil { return true }
        let alert = NSAlert()
        alert.messageText = question
        alert.informativeText = detail
        alert.addButton(withTitle: yes)
        alert.addButton(withTitle: L("Cancel", "取消"))
        return alert.runModal() == .alertFirstButtonReturn
    }

    func tell(_ message: String) {
        if let checker = checker { checker.pageErrors.append("app: \(message)"); return }
        let alert = NSAlert()
        alert.messageText = "ZEUS Terminal"
        alert.informativeText = message
        alert.addButton(withTitle: L("OK", "好"))
        alert.runModal()
    }

    // MARK: menu actions

    @objc func newWindow(_ sender: Any?) {
        bringUp(addBrowser(kind: .terminal, configuration: makeConfiguration(), frameName: "ZEUSTerminalMain", near: nil))
    }

    @objc func reloadPage(_ sender: Any?) { keyBrowser?.reload() }
    @objc func goBack(_ sender: Any?) { keyBrowser?.web.goBack() }
    @objc func goForward(_ sender: Any?) { keyBrowser?.web.goForward() }

    @objc func goHome(_ sender: Any?) {
        guard let browser = keyBrowser else { newWindow(nil); return }
        if browser.kind == .book { openBook(nil) } else { bringUp(browser) }
    }

    func zoom(for kind: Browser.Kind) -> CGFloat {
        if let now = zooms[kind.rawValue] { return now }
        let saved = UserDefaults.standard.double(forKey: "zoom.\(kind.rawValue)")
        return saved >= 0.3 && saved <= 4 ? CGFloat(saved) : 1
    }

    private func setZoom(_ change: (CGFloat) -> CGFloat) {
        guard let kind = keyBrowser?.kind else { return }
        let value = min(3, max(0.5, (change(zoom(for: kind)) * 100).rounded() / 100))
        zooms[kind.rawValue] = value
        if !settings.hidden { UserDefaults.standard.set(Double(value), forKey: "zoom.\(kind.rawValue)") }   // a test run leaves the saved zoom alone
        browsers.filter { $0.kind == kind }.forEach { $0.web.pageZoom = value }
    }

    @objc func zoomIn(_ sender: Any?) { setZoom { $0 * 1.1 } }
    @objc func zoomOut(_ sender: Any?) { setZoom { $0 / 1.1 } }
    @objc func zoomReset(_ sender: Any?) { setZoom { _ in 1 } }

    func validateMenuItem(_ item: NSMenuItem) -> Bool {
        switch item.action {
        case #selector(goBack(_:)): return keyBrowser?.web.canGoBack ?? false
        case #selector(goForward(_:)): return keyBrowser?.web.canGoForward ?? false
        case #selector(reloadPage(_:)), #selector(zoomIn(_:)), #selector(zoomOut(_:)), #selector(zoomReset(_:)): return keyBrowser != nil
        case #selector(checkForUpdates(_:)): return updater.enabled && !updater.busy
        case #selector(toggleAutomatic(_:)):
            item.state = updater.enabled && updater.automatic ? .on : .off
            return updater.enabled
        default: return true
        }
    }

    // MARK: updates

    @objc func about(_ sender: Any?) {
        NSApp.orderFrontStandardAboutPanel(options: updater.enabled ? [.applicationVersion: "ZEUS \(updater.version())"] : [:])
    }

    @objc func toggleAutomatic(_ sender: Any?) { updater.automatic.toggle() }

    @objc func checkForUpdates(_ sender: Any?) {
        keyBrowser?.note(L("Looking for a newer version", "正在检查新版本"))
        updater.check { problem in
            if let problem = problem { self.tell(L("Could not look for updates: ", "没能检查更新：") + problem); return }
            if self.updater.attention { self.offerUpdate(nil) } else { self.tell(L("ZEUS is the same as on GitHub: ", "已经和 GitHub 上一样：") + self.updater.version()) }
        }
    }

    /// The button at the right end of the title bar, only while there is something to update.
    private func showUpdateButton() {
        browsers.filter { $0.kind == .terminal }.forEach { $0.updateButton(updater.attention && !updater.busy) }
    }

    @objc func offerUpdate(_ sender: Any?) {
        guard let window = (browsers.first { $0.kind == .terminal && $0.window.isKeyWindow } ?? browsers.first { $0.kind == .terminal })?.window else { return }
        updateAlert().beginSheetModal(for: window) { if $0 == .alertFirstButtonReturn { self.update { _ in } } }
    }

    func updateAlert() -> NSAlert {
        let alert = NSAlert()
        alert.messageText = L("Update ZEUS?", "更新 ZEUS？")
        var lines: [String] = []
        if let folder = updater.otherFolder {
            lines.append(L("The server on port \(settings.port) was started from \(folder), which the app does not update. Update stops it and starts the version from GitHub.",
                           "\(settings.port) 端口上的服务是从 \(folder) 起的，app 不会更新那个文件夹。点「更新」会停掉它，改用 GitHub 上的版本。"))
        }
        if let notes = updater.available?.notes, !notes.isEmpty {
            lines.append((notes.prefix(8).map { "•  " + $0 } + (notes.count > 8 ? [L("and \(notes.count - 8) more", "还有 \(notes.count - 8) 条")] : [])).joined(separator: "\n"))
        }
        lines.append(L("The server restarts, which takes about 20 seconds. Jobs running in it stop.", "服务会重启，大约 20 秒。服务里正在跑的任务会停。"))
        alert.informativeText = lines.joined(separator: "\n\n")
        alert.addButton(withTitle: L("Update", "更新"))
        alert.addButton(withTitle: L("Later", "以后"))
        return alert
    }

    func update(_ done: @escaping (String?) -> Void) {
        let terminals = browsers.filter { $0.kind == .terminal }
        let pages = terminals.map { b -> URL? in (b.web.url.map { self.isServer($0) } ?? false) ? b.web.url : nil }
        terminals.forEach { $0.showPage(Pages.starting(settings)) }
        updater.apply(say: { text in terminals.forEach { $0.say(text) } }) { problem in
            for (browser, page) in zip(terminals, pages) { self.bringUp(browser, then: page) }
            if let problem = problem { self.tell(problem) }
            done(problem)
        }
    }

    // MARK: the menu bar

    private func item(_ title: String, _ action: Selector?, _ key: String = "", _ modifiers: NSEvent.ModifierFlags = [.command],
                      mine: Bool = false) -> NSMenuItem {
        let item = NSMenuItem(title: title, action: action, keyEquivalent: key)
        item.keyEquivalentModifierMask = modifiers
        if mine { item.target = self }
        return item
    }

    private func menu(_ title: String, _ items: [NSMenuItem]) -> NSMenuItem {
        let menu = NSMenu(title: title)
        items.forEach { menu.addItem($0) }
        let holder = NSMenuItem(title: title, action: nil, keyEquivalent: "")
        holder.submenu = menu
        return holder
    }

    func buildMenu() -> NSMenu {
        let bar = NSMenu()
        let name = "ZEUS Terminal"
        let sep = { NSMenuItem.separator() }

        bar.addItem(menu(name, [
            item(L("About \(name)", "关于 \(name)"), #selector(about(_:)), mine: true),
            item(L("Check for Updates…", "检查更新…"), #selector(checkForUpdates(_:)), mine: true),
            item(L("Update Automatically", "自动更新"), #selector(toggleAutomatic(_:)), mine: true),
            sep(),
            item(L("Restart Server…", "重启服务…"), #selector(restartServer(_:)), mine: true),
            item(L("Show Server Log", "显示服务日志"), #selector(showLog(_:)), mine: true),
            sep(),
            item(L("Hide \(name)", "隐藏 \(name)"), #selector(NSApplication.hide(_:)), "h"),
            item(L("Hide Others", "隐藏其他"), #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]),
            item(L("Show All", "全部显示"), #selector(NSApplication.unhideAllApplications(_:))),
            sep(),
            item(L("Quit and Stop Server…", "退出并停止服务…"), #selector(quitAndStopServer(_:)), "q", [.command, .option], mine: true),
            item(L("Quit \(name)", "退出 \(name)"), #selector(NSApplication.terminate(_:)), "q"),
        ]))

        bar.addItem(menu(L("File", "文件"), [
            item(L("New Window", "新建窗口"), #selector(newWindow(_:)), "n", mine: true),
            item(L("Close Window", "关闭窗口"), #selector(NSWindow.performClose(_:)), "w"),
        ]))

        bar.addItem(menu(L("Edit", "编辑"), [
            item(L("Undo", "撤销"), Selector(("undo:")), "z"),
            item(L("Redo", "重做"), Selector(("redo:")), "z", [.command, .shift]),
            sep(),
            item(L("Cut", "剪切"), #selector(NSText.cut(_:)), "x"),
            item(L("Copy", "拷贝"), #selector(NSText.copy(_:)), "c"),
            item(L("Paste", "粘贴"), #selector(NSText.paste(_:)), "v"),
            item(L("Paste and Match Style", "粘贴并匹配样式"), #selector(NSTextView.pasteAsPlainText(_:)), "v", [.command, .option, .shift]),
            item(L("Delete", "删除"), #selector(NSText.delete(_:))),
            item(L("Select All", "全选"), #selector(NSText.selectAll(_:)), "a"),
        ]))

        let zoomInToo = item(L("Zoom In", "放大"), #selector(zoomIn(_:)), "=", mine: true)   // ⌘= without Shift
        zoomInToo.isHidden = true
        zoomInToo.allowsKeyEquivalentWhenHidden = true
        bar.addItem(menu(L("View", "显示"), [
            item(L("Reload Page", "重新载入页面"), #selector(reloadPage(_:)), "r", mine: true),
            sep(),
            item(L("Actual Size", "实际大小"), #selector(zoomReset(_:)), "0", mine: true),
            item(L("Zoom In", "放大"), #selector(zoomIn(_:)), "+", mine: true),
            zoomInToo,
            item(L("Zoom Out", "缩小"), #selector(zoomOut(_:)), "-", mine: true),
            sep(),
            item(L("Enter Full Screen", "进入全屏幕"), #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control]),
        ]))

        bar.addItem(menu(L("Go", "前往"), [
            item(L("Back", "后退"), #selector(goBack(_:)), "[", mine: true),
            item(L("Forward", "前进"), #selector(goForward(_:)), "]", mine: true),
            sep(),
            item(L("Home", "首页"), #selector(goHome(_:)), "h", [.command, .shift], mine: true),
        ]))

        bar.addItem(menu(L("Options Book", "期权书"), [
            item(L("Open the Book", "打开这本书"), #selector(openBook(_:)), "b", mine: true),
            sep(),
            item("中文版", #selector(openBookChinese(_:)), mine: true),
            item("English", #selector(openBookEnglish(_:)), mine: true),
            sep(),
            item("PDF（中文）", #selector(openPDFChinese(_:)), mine: true),
            item("PDF (English)", #selector(openPDFEnglish(_:)), mine: true),
            sep(),
            item(L("Latest Version on the Web", "网上最新版"), #selector(openBookOnline(_:)), mine: true),
        ]))

        let windowMenu = menu(L("Window", "窗口"), [
            item(L("Minimize", "最小化"), #selector(NSWindow.performMiniaturize(_:)), "m"),
            item(L("Zoom", "缩放"), #selector(NSWindow.performZoom(_:))),
            sep(),
            item(L("Bring All to Front", "前置全部窗口"), #selector(NSApplication.arrangeInFront(_:))),
        ])
        bar.addItem(windowMenu)
        NSApp.windowsMenu = windowMenu.submenu
        return bar
    }
}
