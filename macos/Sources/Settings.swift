import Foundation

/// Where the ZEUS server lives on this Mac.
///
/// The defaults come from config.json inside the app (build.sh copies it there). A command-line
/// flag overrides one of them, which is how the "start the server myself" path is tried on a
/// spare port without touching the real server:
///
///     open -n "ZEUS Terminal.app" --args --port 18950 --home /tmp/zeus-home --dir /tmp/zeus-worktree
struct Settings {
    var port = 8765
    var home = "~/.zeus-terminal"
    var repo = ""                       // where updates come from; empty: no updates, run what is in dir
    var branch = "main"
    var support = "~/Library/Application Support/ZEUS Terminal"   // the app's copy of ZEUS and its packages
    var dir = ""                        // empty: <support>/zeus, the copy that follows the repo
    var python = ""                     // Python 3.10 or newer, the base of the app's own environment; build.sh writes it
    var script = "zeus/options_analyzer/optionstrat_server.py"
    var log = ""                        // empty: <home>/zeus-<port>.log
    var downloads = "~/Downloads"
    var startTimeout = 120.0            // seconds to wait for a server this app started
    var bookSite = Settings.defaultBookSite
    static let defaultBookSite = "https://jackson-cmd.github.io/zeus-options-terminal/"
    var check: String?                  // --check FILE: try the pages, write what happened, quit
    var snapshot: String?               // --snapshot FILE: save a picture of the first page 6 s after it loads
    var checkServer = false             // --check-server: also restart and stop the server
    var checkKeep = false               // --check-keep: a --check run uses the app's real page storage
    var checkUpdate = false             // --check-update: instead of the pages, look for an update and put it in
    var checkNative = false             // --check-native: show the real dialogs and press their buttons

    var homePath: String { Settings.expand(home) }
    var supportPath: String { Settings.expand(support) }
    var dirPath: String { dir.isEmpty ? supportPath + "/zeus" : Settings.expand(dir) }
    var venvPath: String { supportPath + "/venv" }
    var basePythonPath: String { Settings.expand(python) }
    /// The app's own environment once it is made; before that, and without updates, the Python in config.json.
    var pythonPath: String {
        let own = venvPath + "/bin/python"
        return !repo.isEmpty && FileManager.default.isExecutableFile(atPath: own) ? own : basePythonPath
    }
    var downloadsPath: String { Settings.expand(downloads) }
    var logPath: String { log.isEmpty ? homePath + "/zeus-\(port).log" : Settings.expand(log) }
    var base: URL { URL(string: "http://127.0.0.1:\(port)/") ?? URL(fileURLWithPath: "/") }

    /// An address on the book's web site. A bookSite that is not an address falls back to the built-in one.
    func bookSiteURL(_ rest: String = "") -> URL {
        URL(string: bookSite + rest) ?? URL(string: bookSite) ?? URL(string: Settings.defaultBookSite) ?? URL(fileURLWithPath: "/")
    }

    /// A --check or --snapshot run: its windows are not shown and cannot be clicked, and the app
    /// has no Dock icon, so nobody mistakes a test run for the app. (--check-native shows real dialogs.)
    var hidden: Bool { (check != nil && !checkNative) || snapshot != nil }

    static func expand(_ path: String) -> String { (path as NSString).expandingTildeInPath }

    static func load() -> Settings {
        var s = Settings()
        if let url = Bundle.main.url(forResource: "config", withExtension: "json"),
           let data = try? Data(contentsOf: url),
           let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
            s.apply(json)
        }
        var flags: [String: Any] = [:]
        var args = Array(CommandLine.arguments.dropFirst())
        while !args.isEmpty {
            let arg = args.removeFirst()
            guard arg.hasPrefix("--") else { continue }
            let key = String(arg.dropFirst(2))
            if key == "check-server" { s.checkServer = true; continue }
            if key == "check-keep" { s.checkKeep = true; continue }
            if key == "check-update" { s.checkUpdate = true; continue }
            if key == "check-native" { s.checkNative = true; continue }
            guard !args.isEmpty else { break }
            flags[key] = args.removeFirst()
        }
        if flags["dir"] != nil && flags["repo"] == nil { s.repo = "" }   // a folder given by hand is run as it is
        s.apply(flags)
        return s
    }

    mutating func apply(_ values: [String: Any]) {
        func text(_ key: String) -> String? {
            guard let v = values[key] else { return nil }
            let s = "\(v)".trimmingCharacters(in: .whitespaces)
            return s.isEmpty ? nil : s
        }
        if let v = text("port"), let n = Int(v), n > 0, n < 65536 { port = n }
        if let v = text("home") { home = v }
        if let v = text("dir") { dir = v }
        if let v = text("repo") { repo = v }
        if let v = text("branch") { branch = v }
        if let v = text("support") { support = v }
        if let v = text("python") { python = v }
        if let v = text("script") { script = v }
        if let v = text("log") { log = v }
        if let v = text("downloads") { downloads = v }
        if let v = text("startTimeout"), let n = Double(v), n >= 5, n <= 3600 { startTimeout = n }
        if let v = text("bookSite"), let u = URL(string: v), u.host != nil, u.scheme == "https" || u.scheme == "http" {
            bookSite = v.hasSuffix("/") ? v : v + "/"
        }
        if let v = text("check") { check = Settings.expand(v) }
        if let v = text("snapshot") { snapshot = Settings.expand(v) }
    }
}

/// English or Chinese, after the first language in System Settings.
let systemIsChinese = (Locale.preferredLanguages.first ?? "en").lowercased().hasPrefix("zh")
func L(_ english: String, _ chinese: String) -> String { systemIsChinese ? chinese : english }
