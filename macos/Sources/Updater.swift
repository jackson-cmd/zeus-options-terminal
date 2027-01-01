import Cocoa

/// Keeps ZEUS the same as on GitHub.
///
/// The app has its own copy of the repository's main branch (settings.dir, a shallow git clone in
/// ~/Library/Application Support/ZEUS Terminal) and starts the server from there. It asks GitHub for
/// new commits after every start and every six hours. Nothing about the user is sent.
///
/// The files of a running server are never changed under it: the page would be newer than the
/// program behind it. So an update means stop the server, move the copy forward, start it again.
/// With automatic updates on this happens at the next start of the app; before that, or with it
/// off, an Update button in the title bar does it. Commits that only bring price history, the book
/// or documents do not need a restart and go in at once.
///
/// If the new version does not answer, the copy goes back to the commit it had, and that
/// version is not tried again by itself.
final class Updater {
    struct Update { let commit: String; let notes: [String]; let needsRestart: Bool }

    let settings: Settings
    let server: Server
    private(set) var available: Update?              // on GitHub, not in the copy yet
    private(set) var otherFolder: String?            // the server on the port runs from this folder instead
    private(set) var busy = false
    private(set) var lastProblem: String?
    var changed: () -> Void = {}                     // the window's button and the menu follow this
    private let queue = DispatchQueue(label: "zeus.updater", qos: .userInitiated)
    private var timer: Timer?

    init(_ settings: Settings, _ server: Server) {
        self.settings = settings
        self.server = server
    }

    var enabled: Bool { !settings.repo.isEmpty }
    var code: String { settings.dirPath }
    var hasCopy: Bool { FileManager.default.fileExists(atPath: code + "/.git") }
    var attention: Bool { enabled && (available != nil || otherFolder != nil) }

    // MARK: what is remembered between starts

    private var stateFile: URL { URL(fileURLWithPath: settings.supportPath).appendingPathComponent("updates.json") }
    private func state() -> [String: Any] {
        (try? Data(contentsOf: stateFile)).flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] } ?? [:]
    }
    private func remember(_ key: String, _ value: Any?) {
        var s = state()
        s[key] = value
        try? FileManager.default.createDirectory(atPath: settings.supportPath, withIntermediateDirectories: true)
        if let data = try? JSONSerialization.data(withJSONObject: s, options: [.prettyPrinted, .sortedKeys]) { try? data.write(to: stateFile, options: .atomic) }
    }
    var automatic: Bool {
        get { state()["automatic"] as? Bool ?? true }
        set { remember("automatic", newValue); changed() }
    }
    var lastCheck: Date? { (state()["lastCheck"] as? Double).map { Date(timeIntervalSince1970: $0) } }
    private var refused: String? { state()["refused"] as? String }      // a commit that did not start here

    // MARK: git

    /// git without hooks, stored passwords or questions: the repository is public.
    @discardableResult
    private func git(_ arguments: [String], in folder: String? = nil, timeout: Double = 60) throws -> String {
        var env = ProcessInfo.processInfo.environment
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GIT_ASKPASS"] = "/usr/bin/true"
        env["LC_ALL"] = "en_US.UTF-8"
        let fixed = ["-c", "credential.helper=", "-c", "core.hooksPath=/dev/null", "-c", "gc.auto=0"]
        let r = Tool.run("/usr/bin/git", fixed + (folder.map { ["-C", $0] } ?? []) + arguments, env: env, timeout: timeout)
        if r.timedOut { throw Failure(L("GitHub did not answer in time.", "GitHub 没有及时应答。")) }
        guard r.status == 0 else {
            let why = r.error.split(separator: "\n").last.map(String.init) ?? "git \(arguments.first ?? "") \(r.status)"
            throw Failure(why)
        }
        return r.output.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private var upstream: String { "origin/\(settings.branch)" }
    func commit() -> String? { hasCopy ? try? git(["rev-parse", "HEAD"], in: code) : nil }

    /// "0.11.0 (c0e641a, 2026-12-31)"
    func version() -> String {
        guard hasCopy, let line = try? git(["log", "-1", "--format=%h, %cs"], in: code) else { return "" }
        let config = (try? String(contentsOfFile: code + "/zeus/zeus_config.py", encoding: .utf8)) ?? ""
        let number = config.range(of: #"(?m)^APP_VERSION\s*=\s*"[^"]+""#, options: .regularExpression)
            .map { config[$0].split(separator: "\"").last.map(String.init) ?? "" } ?? ""
        return number.isEmpty ? line : "\(number) (\(line))"
    }

    private func download() throws {
        let fm = FileManager.default
        let part = code + ".part"
        try fm.createDirectory(atPath: (code as NSString).deletingLastPathComponent, withIntermediateDirectories: true)
        if fm.fileExists(atPath: part) { try fm.removeItem(atPath: part) }      // a download that was cut off
        if fm.fileExists(atPath: code) {
            throw Failure(L("\(code) exists but is not a copy of ZEUS. Move it away and try again.", "\(code) 已经存在，但不是 ZEUS 的副本。把它移走再试。"))
        }
        try git(["clone", "-q", "--depth", "1", "--single-branch", "--branch", settings.branch, settings.repo, part], timeout: 900)
        try fm.moveItem(atPath: part, toPath: code)
    }

    /// Compares the copy with what the last fetch brought.
    private func compare() throws -> Update? {
        let new = try git(["rev-parse", upstream], in: code)
        if try git(["rev-parse", "HEAD"], in: code) == new { return nil }
        let files = try git(["diff", "--name-only", "HEAD", new], in: code).split(separator: "\n")
        let notes = try git(["log", "--format=%s", "HEAD..\(new)", "--", ".", ":!data"], in: code).split(separator: "\n").map {
            $0.replacingOccurrences(of: #" \(#\d+\)$"#, with: "", options: .regularExpression)
        }
        return Update(commit: new, notes: notes, needsRestart: files.contains { $0.hasPrefix("zeus/") || $0.hasPrefix("requirements") })
    }

    private func moveForward() throws {
        do { try git(["merge", "-q", "--ff-only", upstream], in: code, timeout: 120) } catch {
            throw Failure(L("The app's copy of ZEUS could not be moved forward: ", "app 里的 ZEUS 副本没能更新：") + error.localizedDescription)
        }
    }

    // MARK: Python packages

    /// The server's packages: a virtual environment on top of the Python in config.json. What that
    /// Python has is used; only what requirements.txt asks for and it lacks is added here, so the
    /// shared environment itself is not changed. Installs again only when requirements.txt differs
    /// from the copy kept after the last good install.
    private func packages() -> String? {
        let fm = FileManager.default
        let want = code + "/requirements.txt", kept = settings.venvPath + "/zeus-requirements.txt"
        if fm.contentsEqual(atPath: want, andPath: kept) { return nil }
        let python = settings.venvPath + "/bin/python"
        if !fm.isExecutableFile(atPath: python) {
            let made = Tool.run(settings.basePythonPath, ["-m", "venv", "--system-site-packages", settings.venvPath], timeout: 120)
            guard made.status == 0 else { return made.error.split(separator: "\n").last.map(String.init) ?? "venv" }
        }
        let r = Tool.run(python, ["-m", "pip", "install", "-q", "--disable-pip-version-check", "--no-input", "-r", want], timeout: 900)
        guard r.status == 0 else { return r.error.split(separator: "\n").last { $0.contains("ERROR") }.map(String.init) ?? "pip \(r.status)" }
        try? fm.removeItem(atPath: kept)
        try? fm.copyItem(atPath: want, toPath: kept)
        return nil
    }

    // MARK: at the start of the app

    /// Runs before the first page is shown. Gets the copy on the first start, and puts in an update
    /// that is waiting. `say` shows what is going on; `done` gets a problem only when there is
    /// nothing to start the server from.
    func prepare(say: @escaping (String) -> Void, done: @escaping (String?) -> Void) {
        guard enabled else { done(nil); return }
        busy = true
        queue.async {
            let tell = { (text: String) in DispatchQueue.main.async { say(text) } }
            var problem: String?
            do {
                if !self.hasCopy {
                    tell(L("First start: downloading ZEUS from GitHub, about 150 MB", "第一次打开：正在从 GitHub 下载 ZEUS，大约 150 MB"))
                    try self.download()
                }
                let pids = self.server.listeners()
                self.noteFolder(pids)
                if pids.isEmpty && self.automatic {      // the server has to be started anyway: look for news first
                    tell(L("Looking for a newer version", "正在检查新版本"))
                    do { try self.fetch(timeout: 12) } catch { self.lastProblem = error.localizedDescription }
                }
                let found = try self.compare()
                let wanted = self.automatic && self.otherFolder == nil && found != nil && found?.commit != self.refused
                if wanted, found?.needsRestart == false {
                    try self.moveForward()
                } else if wanted, let found = found {
                    DispatchQueue.main.async { self.available = found; self.busy = false; self.apply(say: say) { _ in done(nil) } }
                    return
                } else {
                    DispatchQueue.main.async { self.available = found }
                }
                if pids.isEmpty { tell(L("Checking the Python packages", "正在检查 Python 组件")); self.lastProblem = self.packages() ?? self.lastProblem }
            } catch {
                self.lastProblem = error.localizedDescription
                if !self.hasCopy && self.server.listeners().isEmpty { problem = error.localizedDescription }
            }
            DispatchQueue.main.async { self.busy = false; self.changed(); done(problem) }
        }
    }

    /// A server on the port that runs from another folder was started by somebody else. It is shown, and left
    /// alone until the user presses Update.
    private func noteFolder(_ pids: [Int32]) {
        let here = URL(fileURLWithPath: code).resolvingSymlinksInPath().path
        let other = pids.filter { server.isZeus($0) }.compactMap(Tool.folder(of:)).first { $0 != here }
        DispatchQueue.main.async { self.otherFolder = other }
    }

    // MARK: looking for news while the app is open

    func startChecking() {
        guard enabled, timer == nil else { return }
        timer = Timer.scheduledTimer(withTimeInterval: 6 * 3600, repeats: true) { [weak self] _ in self?.check() }
        DispatchQueue.main.asyncAfter(deadline: .now() + 5) { [weak self] in self?.check() }
    }

    private func fetch(timeout: Double) throws {
        try git(["fetch", "-q", "--no-tags", "origin", settings.branch], in: code, timeout: timeout)
        remember("lastCheck", Date().timeIntervalSince1970)
    }

    func check(_ done: ((String?) -> Void)? = nil) {
        guard enabled, hasCopy, !busy else { done?(hasCopy ? nil : lastProblem); return }
        busy = true
        queue.async {
            var problem: String?
            do {
                try self.fetch(timeout: 120)
                self.noteFolder(self.server.listeners())
                var found = try self.compare()
                if let quiet = found, !quiet.needsRestart, self.automatic { try self.moveForward(); found = nil }
                DispatchQueue.main.async { self.available = found }
            } catch { problem = error.localizedDescription }
            DispatchQueue.main.async { self.lastProblem = problem; self.busy = false; self.changed(); done?(problem) }
        }
    }

    // MARK: putting an update in

    /// Stop the server, move the copy forward, start the server. Calls back with what went wrong, or nil.
    func apply(say: @escaping (String) -> Void, done: @escaping (String?) -> Void) {
        guard enabled, hasCopy, !busy else { done(lastProblem); return }
        busy = true
        let finish = { (problem: String?) in
            self.lastProblem = problem
            self.busy = false
            self.changed()
            done(problem)
        }
        say(L("Stopping the server", "正在停止服务"))
        server.stop { problem in
            if let problem = problem { finish(problem); return }
            self.queue.async {
                let old = self.commit()
                var trouble: String?
                do { try self.moveForward() } catch { trouble = error.localizedDescription }
                DispatchQueue.main.async { say(L("Installing the new version", "正在装新版本")) }
                let missing = self.packages()
                let new = self.commit()
                DispatchQueue.main.async {
                    self.otherFolder = nil
                    say(L("Starting the server", "正在启动服务"))
                    self.server.startAndWait { failed in
                        guard let failed = failed else {
                            self.available = trouble == nil ? nil : self.available
                            if trouble == nil { self.remember("refused", nil) }
                            finish(trouble ?? missing.map { L("ZEUS is updated, but a Python package could not be installed: ", "ZEUS 已更新，但有 Python 组件没装上：") + $0 })
                            return
                        }
                        guard let old = old, let new = new, old != new else { finish(failed); return }
                        self.goBack(to: old, from: new, because: failed, say: say, finish)
                    }
                }
            }
        }
    }

    private func goBack(to old: String, from new: String, because reason: String, say: @escaping (String) -> Void, _ finish: @escaping (String?) -> Void) {
        say(L("The new version did not start. Going back", "新版本没能启动，正在换回原来的版本"))
        remember("refused", new)
        server.stop { _ in
            self.queue.async {
                var trouble: String?
                do { try self.git(["reset", "-q", "--hard", old], in: self.code) } catch { trouble = error.localizedDescription }   // the app's own copy
                _ = self.packages()
                let again = try? self.compare()
                DispatchQueue.main.async {
                    self.available = again ?? nil
                    self.server.startAndWait { failed in
                        finish(trouble ?? failed ?? L("The new version did not start, so the one before it is back. ", "新版本没能启动，已经换回原来的版本。") + reason)
                    }
                }
            }
        }
    }
}

/// Small helpers around other programs.
enum Tool {
    struct Result { var status: Int32 = -1; var output = ""; var error = ""; var timedOut = false }

    static func run(_ tool: String, _ arguments: [String], env: [String: String]? = nil, timeout: Double = 60) -> Result {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: tool)
        p.arguments = arguments
        if let env = env { p.environment = env }
        let out = Pipe(), err = Pipe()
        p.standardOutput = out
        p.standardError = err
        p.standardInput = FileHandle.nullDevice
        var r = Result()
        do { try p.run() } catch { r.error = error.localizedDescription; return r }
        let late = DispatchWorkItem { p.terminate() }
        DispatchQueue.global().asyncAfter(deadline: .now() + timeout, execute: late)
        var errors = Data()
        let reading = DispatchGroup()
        DispatchQueue.global().async(group: reading) { errors = (try? err.fileHandleForReading.readToEnd()) ?? Data() }   // both pipes, or a full one blocks
        r.output = String(decoding: (try? out.fileHandleForReading.readToEnd()) ?? Data(), as: UTF8.self)
        reading.wait()
        p.waitUntilExit()
        late.cancel()
        r.error = String(decoding: errors, as: UTF8.self)
        r.status = p.terminationStatus
        r.timedOut = p.terminationReason == .uncaughtSignal && r.status == SIGTERM
        return r
    }

    /// The folder a process works in.
    static func folder(of pid: Int32) -> String? {
        var info = proc_vnodepathinfo()
        let size = Int32(MemoryLayout<proc_vnodepathinfo>.size)
        guard proc_pidinfo(pid, PROC_PIDVNODEPATHINFO, 0, &info, size) == size else { return nil }
        let path = withUnsafePointer(to: &info.pvi_cdir.vip_path) {
            $0.withMemoryRebound(to: CChar.self, capacity: Int(MAXPATHLEN)) { String(cString: $0) }
        }
        return path.isEmpty ? nil : URL(fileURLWithPath: path).resolvingSymlinksInPath().path
    }
}
