import Cocoa
import WebKit

/// --check FILE: open the pages a person would, note what happened in a JSON file, and quit.
/// JavaScript dialogs are answered at once and other sites are noted instead of opened, so the
/// run needs nobody at the keyboard. build.sh does not use it; it is for trying a new build.
final class Checker {
    let app: AppDelegate
    let out: String
    var dialogs: [String] = []
    var external: [String] = []
    var saved: [String] = []
    var pageErrors: [String] = []
    var step = "start"                     // which part of the check is running, for the list of script errors
    private var report: [String: Any] = [:]
    private var upload: URL?                // set just before the check clicks its own file field

    // --check-native: the page opens the dialogs itself (a test page does), the app shows the real
    // sheets, and this notes what each one shows and presses one of its buttons.
    var native: Bool { app.settings.checkNative }
    private var sheets: [[String: Any]] = []

    private func picture(of window: NSWindow, _ name: String) {
        guard let view = window.contentView, let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return }
        view.cacheDisplay(in: view.bounds, to: bitmap)
        let folder = out + ".shots"
        try? FileManager.default.createDirectory(atPath: folder, withIntermediateDirectories: true)
        if let png = bitmap.representation(using: .png, properties: [:]) {
            FileManager.default.createFile(atPath: folder + "/" + name + ".png", contents: png)
        }
    }

    func answer(_ alert: NSAlert, on window: NSWindow) {
        guard native else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.9) {
            let cancel = alert.informativeText.contains("Press Cancel") && alert.buttons.count > 1
            var entry: [String: Any] = ["title": alert.messageText, "text": alert.informativeText, "buttons": alert.buttons.map { $0.title },
                                        "is the modal window": NSApp.modalWindow === alert.window,
                                        "on screen": alert.window.isVisible, "pressed": alert.buttons[cancel ? 1 : 0].title]
            if let field = alert.accessoryView as? NSTextField {
                entry["field showed"] = field.stringValue
                field.stringValue += " + typed"
            }
            self.picture(of: alert.window, "sheet-\(self.sheets.count + 1)")
            self.sheets.append(entry)
            alert.buttons[cancel ? 1 : 0].performClick(nil)
        }
    }

    func answer(_ panel: NSOpenPanel, on window: NSWindow) {
        guard native else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) {
            self.sheets.append(["file chooser": true, "is the modal window": NSApp.modalWindow === panel,
                                "on screen": panel.isVisible, "button": panel.prompt ?? "", "pressed": "Cancel"])
            panel.cancel(nil)
        }
    }

    func takeUpload() -> [URL]? {
        defer { upload = nil }
        return upload.map { [$0] }
    }

    init(app: AppDelegate, out: String) {
        self.app = app
        self.out = out
    }

    func start(_ main: Browser, serverUp: Bool) {
        report["serverUp"] = serverUp
        report["settings"] = ["port": app.settings.port, "home": app.settings.homePath, "dir": app.settings.dirPath,
                              "log": app.settings.logPath, "downloads": app.settings.downloadsPath]
        report["startedPid"] = Int(app.server.startedPid)
        report["inspect element"] = (main.web.configuration.preferences.value(forKey: "developerExtrasEnabled") as? Bool) ?? false
        report["shown to the user"] = ["windows hidden": app.settings.hidden, "dock icon": NSApp.activationPolicy() == .regular]
        report["windows at start"] = NSApp.windows.filter { $0.isVisible }.map { ["title": $0.title, "frame": NSStringFromRect($0.frame)] }
        report["menus"] = (NSApp.mainMenu?.items ?? []).map { m in [m.title: (m.submenu?.items ?? []).filter { !$0.isSeparatorItem && !$0.isHidden && !$0.isAlternate }.map { $0.title }] }
        guard serverUp else { finish(); return }
        if app.settings.checkUpdate { checkUpdate(main); return }
        if native {                                                   // the page drives; wait for it, then write down the sheets
            DispatchQueue.main.asyncAfter(deadline: .now() + 13) {   // a file field opens only on a click, or on a call from the app
                main.web.evaluateJavaScript("window.pickFile && window.pickFile()")
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 19) {
                self.report["sheets"] = self.sheets
                self.report["page title"] = main.window.title
                self.finish()
            }
            return
        }
        Task { @MainActor in await self.run(main) }
    }

    /// A picture of a window as it draws itself, title bar included, without showing it.
    private func drawn(_ window: NSWindow, _ name: String) {
        window.layoutIfNeeded()
        guard let frame = window.contentView?.superview, let bitmap = frame.bitmapImageRepForCachingDisplay(in: frame.bounds) else { return }
        frame.cacheDisplay(in: frame.bounds, to: bitmap)
        try? bitmap.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: out + "." + name + ".png"))
    }

    /// --check-update: what the app found at its start, then a check for updates, then the update itself.
    private func checkUpdate(_ main: Browser) {
        let u = app.updater
        let now = { () -> [String: Any] in
            ["commit": u.commit() ?? "", "version": u.version(), "available": u.available?.commit ?? "", "notes": u.available?.notes ?? [],
             "needs restart": u.available?.needsRestart ?? false, "other folder": u.otherFolder ?? "", "automatic": u.automatic,
             "button": main.window.titlebarAccessoryViewControllers.count, "problem": u.lastProblem ?? "",
             "listeners": self.app.server.listeners().map { Int($0) }, "page": self.short(main.web.url)]
        }
        report["python"] = app.settings.pythonPath
        report["book"] = [app.bookRoot.path, app.bookURL(for: app.bookRoot.appendingPathComponent("zh/book/", isDirectory: true)).path,
                          app.bookURL(for: app.bookRoot.appendingPathComponent("index.html")).absoluteString]
        report["1 at start"] = now()
        u.check { problem in
            self.report["2 after the check"] = now().merging(["check problem": problem ?? ""]) { $1 }
            self.drawn(main.window, "title-bar")
            guard u.attention else { self.finish(); return }
            self.drawn(self.app.updateAlert().window, "update-question")
            self.app.update { problem in
                DispatchQueue.main.asyncAfter(deadline: .now() + 2) {
                    self.report["3 after the update"] = now().merging(["update problem": problem ?? ""]) { $1 }
                    self.finish()
                }
            }
        }
    }

    private final class Once { var done = false }

    private func pause(_ seconds: Double) async {
        try? await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
    }

    /// Run `start` and wait until the window's load finishes, fails, or the time is up.
    @MainActor private func go(_ browser: Browser, timeout: Double = 25, _ start: () -> Void) async -> String {
        let once = Once()
        return await withCheckedContinuation { (c: CheckedContinuation<String, Never>) in
            browser.settled = { how in
                guard !once.done else { return }
                once.done = true
                browser.settled = nil
                c.resume(returning: how)
            }
            start()
            DispatchQueue.main.asyncAfter(deadline: .now() + timeout) {
                guard !once.done else { return }
                once.done = true
                browser.settled = nil
                c.resume(returning: "no answer in \(Int(timeout)) s")
            }
        }
    }

    /// Run a function body in the page; it returns a JSON string (it may await).
    @MainActor private func js(_ browser: Browser, _ body: String) async -> Any {
        let text: String = await withCheckedContinuation { (c: CheckedContinuation<String, Never>) in
            browser.web.callAsyncJavaScript(body, arguments: [:], in: nil, in: .page) { result in
                switch result {
                case .success(let value):
                    c.resume(returning: (value as? String) ?? "\"\(value)\"")
                case .failure(let error):
                    let detail = (error as NSError).userInfo["WKJavaScriptExceptionMessage"] ?? error.localizedDescription
                    c.resume(returning: "\"SCRIPT ERROR: \(detail)\"")
                }
            }
        }
        guard let data = text.data(using: .utf8),
              let value = try? JSONSerialization.jsonObject(with: data, options: [.fragmentsAllowed]) else { return text }
        return value
    }

    /// Save what the web view shows as <report>.shots/<name>.png (the page itself, not the screen).
    @MainActor private func shot(_ browser: Browser, _ name: String) async {
        let folder = out + ".shots"
        try? FileManager.default.createDirectory(atPath: folder, withIntermediateDirectories: true)
        let image: NSImage? = await withCheckedContinuation { c in
            browser.web.takeSnapshot(with: nil) { image, _ in c.resume(returning: image) }
        }
        guard let tiff = image?.tiffRepresentation, let bitmap = NSBitmapImageRep(data: tiff),
              let png = bitmap.representation(using: .png, properties: [:]) else { return }
        FileManager.default.createFile(atPath: folder + "/" + name + ".png", contents: png)
    }

    private func short(_ url: URL?) -> String {
        guard let url = url else { return "" }
        let text = url.absoluteString
        if let range = text.range(of: "/Contents/Resources/") { return "app:" + text[range.upperBound...] }
        return text
    }

    @MainActor private func run(_ main: Browser) async {
        let base = app.settings.base

        // 1. the main pages
        step = "pages"
        var pages: [Any] = []
        for path in ["", "ta/", "journal", "static/settings.html"] {
            let how = await go(main) { main.load(path.isEmpty ? base : base.appendingPathComponent(path)) }
            await pause(2.5)
            let page = await js(main, """
                return JSON.stringify({path: location.pathname, title: document.title, text: document.body ? document.body.innerText.length : 0,
                  serviceWorker: 'serviceWorker' in navigator, notification: 'Notification' in window, clipboard: !!navigator.clipboard,
                  secure: window.isSecureContext,
                  localStorage: (function () { try { localStorage.setItem('zd-check', '1'); localStorage.removeItem('zd-check'); return true; } catch (e) { return String(e); } })()});
                """)
            pages.append(["load": how, "page": page])
            await shot(main, "page-" + (path.isEmpty ? "home" : path.replacingOccurrences(of: "/", with: "_")))
        }
        report["pages"] = pages

        // 1b. notifications and the service worker: what the page gets when it asks; the file chooser
        report["notification"] = await js(main, """
            var out = {exists: 'Notification' in window};
            if (out.exists) {
              out.permission = Notification.permission;
              out.asked = await Promise.race([Notification.requestPermission().catch(function (e) { return 'threw: ' + e; }),
                new Promise(function (r) { setTimeout(function () { r('no answer in 3 s'); }, 3000); })]);
              try { new Notification('zeus check'); out.created = true; } catch (e) { out.created = String(e); }
            }
            return JSON.stringify(out);
            """)
        report["serviceWorker"] = await js(main, """
            if (!('serviceWorker' in navigator)) return JSON.stringify({exists: false});
            var regs = await Promise.race([navigator.serviceWorker.getRegistrations().catch(function (e) { return 'threw: ' + e; }),
              new Promise(function (r) { setTimeout(function () { r('no answer in 3 s'); }, 3000); })]);
            return JSON.stringify({exists: true, registrations: Array.isArray(regs) ? regs.map(function (r) { return r.scope; }) : regs,
              controlled: !!navigator.serviceWorker.controller});
            """)
        // a file field of the check's own (the page's own upload field is not touched): the chooser is asked,
        // and the file it hands over reaches the page
        let file = URL(fileURLWithPath: out + ".upload.csv")
        try? "date,symbol\n2026-01-02,XYZ\n".write(to: file, atomically: true, encoding: .utf8)
        upload = file
        report["upload"] = await js(main, """
            var f = document.createElement('input'); f.type = 'file'; f.accept = '.csv';
            var got = new Promise(function (r) { f.addEventListener('change', function () { r(f.files[0] || null); }); });
            f.click();
            var file = await Promise.race([got, new Promise(function (r) { setTimeout(function () { r('no file in 4 s'); }, 4000); })]);
            if (!file || typeof file === 'string') return JSON.stringify({file: file});
            return JSON.stringify({name: file.name, size: file.size, text: await file.text()});
            """)
        report["file chooser asked"] = dialogs.contains("file chooser")

        // 2. alert, confirm, prompt reach the app and their answers reach the page
        step = "dialogs"
        _ = await go(main) { main.load(base) }
        await pause(1.5)
        let answers = await js(main, """
            alert('zeus check: alert');
            var c = confirm('zeus check: confirm');
            var p = prompt('zeus check: prompt', 'typed');
            return JSON.stringify({confirm: c, prompt: p});
            """)
        report["dialogs"] = ["asked": dialogs, "answers": answers]

        // 3. new windows: this Mac's pages open in the app, other sites go to the browser
        step = "new windows"
        func extraWindows() -> [[String: String]] {
            app.browsers.filter { $0 !== main }.map { ["url": short($0.web.url), "title": $0.window.title, "kind": $0.kind.rawValue] }
        }
        let opened = await js(main, "var w = window.open('/journal', '_blank'); return JSON.stringify(!!w);")
        await pause(3)
        let afterOpen = extraWindows()
        _ = await js(main, """
            var a = document.createElement('a'); a.href = '/ta/'; a.target = '_blank'; a.textContent = 'x';
            document.body.appendChild(a); a.click(); a.remove(); return 'true';
            """)
        await pause(3)
        let afterBlank = extraWindows()
        app.browsers.filter { $0 !== main }.forEach { $0.window.close() }
        _ = await js(main, "window.open('https://example.com/zeus-check-window-open', '_blank'); return 'true';")
        await pause(1)
        _ = await js(main, """
            var a = document.createElement('a'); a.href = 'https://example.com/zeus-check-blank-link'; a.target = '_blank';
            document.body.appendChild(a); a.click(); a.remove(); return 'true';
            """)
        await pause(1)
        _ = await js(main, """
            var a = document.createElement('a'); a.href = 'https://example.com/zeus-check-plain-link';
            document.body.appendChild(a); a.click(); a.remove(); return 'true';
            """)
        await pause(1.5)
        report["windows"] = ["window.open returned a window": opened, "after window.open": afterOpen, "after target=_blank": afterBlank,
                             "sent to the browser": external, "main window still on": short(main.web.url),
                             "left open": extraWindows().count]

        // 4. downloads: <a download> with a blob, and a response that says "attachment"
        step = "downloads"
        _ = await js(main, """
            var a = document.createElement('a');
            a.href = URL.createObjectURL(new Blob(['a,b\\n1,2\\n'], {type: 'text/csv'}));
            a.download = 'zeus-check-blob.csv';
            document.body.appendChild(a); a.click(); a.remove(); return 'true';
            """)
        await pause(2)
        _ = await js(main, "location.href = '/api/trades/template.csv'; return 'true';")
        await pause(3)
        let folder = app.settings.downloadsPath
        let files = ((try? FileManager.default.contentsOfDirectory(atPath: folder)) ?? []).filter { $0.hasPrefix("zeus") }.sorted()
        report["downloads"] = ["reported": saved, "in the folder": files, "folder": folder, "main window still on": short(main.web.url)]

        // 4b. the backtest page: run the strategy it opens with, then export the trades
        step = "backtest"
        var backtest: [String: Any] = [:]
        backtest["load"] = await go(main) { main.load(base.appendingPathComponent("backtest")) }
        backtest["before"] = await js(main, """
            var t0 = Date.now(), g = function (id) { return document.getElementById(id); };
            while (Date.now() - t0 < 20000 && !(g('runBtn') && g('runBtn').textContent.trim() && g('ticker') && g('ticker').options.length)) {
              await new Promise(function (r) { setTimeout(r, 200); });
            }
            return JSON.stringify({path: location.pathname, title: document.title, data: g('dataLine') ? g('dataLine').textContent : null,
              preset: g('preset') && g('preset').selectedOptions[0] ? g('preset').selectedOptions[0].textContent : null,
              ticker: g('ticker') ? g('ticker').value : null, from: g('start') ? g('start').value : null, to: g('end') ? g('end').value : null,
              button: g('runBtn') ? g('runBtn').textContent : null});
            """)
        backtest["run"] = await js(main, """
            var t0 = Date.now(), g = function (id) { return document.getElementById(id); };
            if (!g('runBtn')) return JSON.stringify({error: 'no Run button on the page'});
            g('runBtn').click();
            var during = g('runBtn').textContent + (g('runBtn').disabled ? ' (disabled)' : '');
            while (Date.now() - t0 < 240000 && g('results').style.display === 'none' && !g('formErr').textContent.trim()) {
              await new Promise(function (r) { setTimeout(r, 250); });
            }
            await new Promise(function (r) { setTimeout(r, 600); });
            return JSON.stringify({resultsShown: g('results').style.display !== 'none', error: g('formErr').textContent.trim(),
              waited: Math.round((Date.now() - t0) / 100) / 10, buttonDuring: during,
              buttonAfter: g('runBtn').textContent + (g('runBtn').disabled ? ' (disabled)' : ''),
              stats: Array.from(document.querySelectorAll('#stats .stat')).map(function (s) { return s.querySelector('span').textContent + ': ' + s.querySelector('b').textContent; }),
              notes: g('notes').innerText, yearRows: Math.max(0, g('yearly').rows.length - 1), tradeRows: Math.max(0, g('trades').rows.length - 1),
              chartDrawn: !!document.querySelector('#chart path')});
            """)
        await shot(main, "backtest")
        let savedBefore = saved.count
        _ = await js(main, "var b = document.getElementById('csvBtn'); if (b) b.click(); return JSON.stringify(!!b);")
        for _ in 0..<40 where saved.count == savedBefore { await pause(0.25) }
        if saved.count > savedBefore, let path = saved.last {
            let text = (try? String(contentsOfFile: path, encoding: .utf8)) ?? ""
            let lines = text.split(separator: "\n")
            backtest["export"] = ["file": (path as NSString).lastPathComponent, "bytes": text.utf8.count, "lines": lines.count,
                                  "first line": String(lines.first ?? "")]
        } else {
            backtest["export"] = "nothing was saved"
        }
        backtest["window still open on"] = short(main.web.url)
        backtest["windows"] = app.browsers.count
        report["backtest"] = backtest

        // 5. the book inside the app, both languages
        step = "book"
        var books: [String: Any] = [:]
        let book = app.bookWindow()
        for language in ["zh", "en"] {
            var r: [String: Any] = [:]
            r["load"] = await go(book) { book.load(app.bookIndex(language)) }
            await pause(1)
            r["address"] = short(book.web.url)
            r["cover"] = await js(book, """
                var r = document.getElementById('resume');
                return JSON.stringify({lang: document.documentElement.lang, title: document.title,
                  chapters: document.querySelectorAll('article').length, quizzes: document.querySelectorAll('.quiz').length,
                  continueLink: r && !r.hidden ? r.textContent : null, styleSheets: document.styleSheets.length,
                  styled: getComputedStyle(document.querySelector('.paper') || document.body).maxWidth,
                  secure: window.isSecureContext, clipboard: !!navigator.clipboard});
                """)
            r["images"] = await js(book, """
                var srcs = Array.from(new Set(Array.from(document.images).map(function (i) { return i.getAttribute('src'); })));
                var ok = await Promise.all(srcs.map(function (s) {
                  return new Promise(function (done) {
                    var im = new Image();
                    im.onload = function () { done(im.naturalWidth > 0); };
                    im.onerror = function () { done(false); };
                    im.src = s;
                  });
                }));
                return JSON.stringify({named: srcs.length, loaded: ok.filter(Boolean).length, failed: srcs.filter(function (s, i) { return !ok[i]; })});
                """)
            var chapters: [Any] = []
            for id in ["ch1", "ch7", "ch12"] {
                _ = await js(book, "location.hash = '#\(id)'; return 'true';")
                await pause(0.8)
                chapters.append(await js(book, """
                    var art = document.querySelector('article.on');
                    var quiz = art ? art.querySelector('.quiz') : null, picked = 0;
                    if (quiz) {
                      Array.from(quiz.querySelectorAll('ol > li')).forEach(function (li) {
                        var b = li.querySelectorAll('.opts button')[+li.getAttribute('data-ok')];
                        if (b) { b.click(); picked++; }
                      });
                    }
                    var tally = quiz ? quiz.querySelector('.tally') : null;
                    var head = art ? art.querySelector('h1, h2') : null;
                    return JSON.stringify({shown: head ? head.textContent.trim().slice(0, 40) : null, title: document.title, questions: picked,
                      bodyFont: getComputedStyle(document.body).fontFamily.slice(0, 40), textLength: art ? art.innerText.length : 0,
                      markedRight: quiz ? quiz.querySelectorAll('.opts button.right').length : 0,
                      reasonsShown: quiz ? Array.from(quiz.querySelectorAll('.why')).filter(function (w) { return !w.hidden; }).length : 0,
                      tally: tally && !tally.hidden ? tally.textContent.trim().slice(0, 60) : null});
                    """))
            }
            r["chapters"] = chapters
            await shot(book, "book-\(language)-ch12")
            _ = await js(book, "location.hash = '#ch3'; return 'true';")
            await pause(1.2)
            await shot(book, "book-\(language)-ch3")

            // chapter 12's practice page: open it from the link, press one button, go back with its own link
            r["practice load"] = await go(book) { book.web.evaluateJavaScript("document.querySelector('a[href=\"play/ch12/\"]').click()") }
            await pause(1.5)
            r["practice"] = await js(book, """
                var app = document.getElementById('app');
                var before = app.innerText.slice(0, 70);
                var buttons = Array.from(app.querySelectorAll('button')).filter(function (b) { return !b.disabled; });
                var first = buttons.length ? buttons[0].textContent.trim() : null;
                if (buttons.length) buttons[0].click();
                await new Promise(function (r) { setTimeout(r, 600); });
                var more = Array.from(app.querySelectorAll('button')).filter(function (b) { return !b.disabled; });
                var names = more.map(function (b) { return b.textContent.trim(); });
                var textBefore = app.innerText;
                var trade = more.filter(function (b) { return /Buy at market|市价买入/.test(b.textContent); })[0];
                if (trade) trade.click();
                await new Promise(function (r) { setTimeout(r, 900); });
                var later = Array.from(app.querySelectorAll('button')).filter(function (b) { return !b.disabled; });
                return JSON.stringify({title: document.title, buttons: buttons.length, clicked: first, buttonsAfter: names.slice(0, 8),
                  traded: trade ? trade.textContent.trim() : null, textChanged: app.innerText !== textBefore,
                  buttonsAfterTrade: later.map(function (b) { return b.textContent.trim(); }).slice(0, 8)});
                """)
            await shot(book, "book-\(language)-practice")
            r["practice address"] = short(book.web.url)
            r["back load"] = await go(book) { book.web.evaluateJavaScript("document.querySelector('header.bar a').click()") }
            r["back address"] = short(book.web.url)

            // the link to the other language, and the brand link to the web site's home page
            r["other language load"] = await go(book) { book.web.evaluateJavaScript("document.querySelector('a.lang').click()") }
            r["other language address"] = short(book.web.url)
            _ = await go(book) { book.load(app.bookIndex(language)) }
            r["site home load"] = await go(book, timeout: 40) { book.web.evaluateJavaScript("document.querySelector('a.brand').click()") }
            r["site home address"] = short(book.web.url)

            // the PDF: from the book's own link, and from the menu
            _ = await go(book) { book.load(app.bookIndex(language)) }
            r["pdf link load"] = await go(book) { book.web.evaluateJavaScript("document.querySelector('a[href$=\".pdf\"]').click()") }
            await pause(1)
            r["pdf link address"] = short(book.web.url)
            r["pdf menu load"] = await go(book) { language == "zh" ? app.openPDFChinese(nil) : app.openPDFEnglish(nil) }
            await pause(2)
            await shot(book, "book-\(language)-pdf")
            r["pdf menu address"] = short(book.web.url)
            books[language] = r
        }
        books["online load"] = await go(book, timeout: 40) { app.openBookOnline(nil) }
        await pause(1)
        books["online address"] = short(book.web.url)
        books["online title"] = book.window.title
        await shot(book, "book-online")
        books["sent to the browser"] = external
        report["book"] = books
        book.window.close()

        // 5b. the menu commands, called the way the menu calls them
        step = "menu commands"
        await pause(0.5)                                            // the book window is gone from the list by now
        var commands: [String: Any] = [:]
        var keys: [String] = []
        for top in NSApp.mainMenu?.items ?? [] {
            for item in top.submenu?.items ?? [] where !item.keyEquivalent.isEmpty && !item.isAlternate {
                let m = item.keyEquivalentModifierMask
                let mods = (m.contains(.control) ? "⌃" : "") + (m.contains(.option) ? "⌥" : "") + (m.contains(.shift) ? "⇧" : "") + (m.contains(.command) ? "⌘" : "")
                keys.append("\(top.title) > \(item.title): \(mods)\(item.keyEquivalent)\(item.action == nil ? " (no action)" : "")")
            }
        }
        commands["keys"] = keys
        app.zoomIn(nil); app.zoomIn(nil)
        commands["zoom after two Zoom In"] = Double(main.web.pageZoom)
        app.zoomOut(nil)
        commands["zoom after Zoom Out"] = Double(main.web.pageZoom)
        app.zoomReset(nil)
        commands["zoom after Actual Size"] = Double(main.web.pageZoom)
        _ = await go(main) { main.load(base.appendingPathComponent("journal")) }
        commands["back possible"] = main.web.canGoBack
        commands["back"] = await go(main, timeout: 4) { app.goBack(nil) }   // a page kept in memory comes back without a "finished"
        commands["after back"] = short(main.web.url)
        commands["forward"] = await go(main, timeout: 4) { app.goForward(nil) }
        commands["after forward"] = short(main.web.url)
        commands["reload"] = await go(main) { app.reloadPage(nil) }
        commands["after reload"] = short(main.web.url)
        let count = app.browsers.count
        app.newWindow(nil)
        await pause(3)
        commands["windows after New Window"] = "\(count) -> \(app.browsers.count)"
        commands["new window shows"] = short(app.browsers.last?.web.url)
        app.browsers.filter { $0 !== main }.forEach { $0.window.close() }
        await pause(0.5)
        commands["home"] = await go(main) { app.goHome(nil) }
        await pause(1)
        commands["after home"] = short(main.web.url)
        report["commands"] = commands

        // 6. the server: restart it, then stop it (only with --check-server, on a test port)
        if app.settings.checkServer {
            step = "restart and stop"
            let before = app.server.listeners().map { Int($0) }
            let problem: String = await withCheckedContinuation { c in app.restart { c.resume(returning: $0 ?? "") } }
            await pause(3)
            report["restart"] = ["listeners before": before, "listeners after": app.server.listeners().map { Int($0) },
                                 "problem": problem, "main window on": short(main.web.url), "title": main.window.title]
            let stopProblem: String = await withCheckedContinuation { c in app.server.stop { c.resume(returning: $0 ?? "") } }
            report["stop"] = ["problem": stopProblem, "listeners after": app.server.listeners().map { Int($0) }]
        }
        finish()
    }

    private func finish() {
        report["scriptErrors"] = pageErrors
        let data = (try? JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys])) ?? Data("{}".utf8)
        FileManager.default.createFile(atPath: out, contents: data)
        NSApp.terminate(nil)
    }
}
