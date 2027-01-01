import Foundation

/// The ZEUS server process: is it up, start it, stop it.
///
/// The server is the same command a terminal would run, started detached, so it keeps running
/// after this app quits (it has jobs that run after the close). The app only stops it when
/// asked to from the menu.
final class Server {
    let settings: Settings
    private(set) var startedPid: Int32 = 0          // the process this app started, 0 if none

    private let session: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.timeoutIntervalForRequest = 1.5
        c.timeoutIntervalForResource = 2.5
        c.connectionProxyDictionary = [:]           // 127.0.0.1 never goes through a proxy
        c.requestCachePolicy = .reloadIgnoringLocalCacheData
        return URLSession(configuration: c)
    }()

    init(_ settings: Settings) { self.settings = settings }

    /// true when GET /api/version answers 200 with {"v": …}. Calls back on the main queue.
    func probe(_ done: @escaping (Bool) -> Void) {
        let url = settings.base.appendingPathComponent("api/version")
        session.dataTask(with: url) { data, response, _ in
            var up = false
            if let http = response as? HTTPURLResponse, http.statusCode == 200, let data = data,
               let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any], json["v"] != nil {
                up = true
            }
            DispatchQueue.main.async { done(up) }
        }.resume()
    }

    /// Process ids that listen on the port.
    func listeners() -> [Int32] {
        Server.run("/usr/sbin/lsof", ["-nP", "-iTCP:\(settings.port)", "-sTCP:LISTEN", "-t"])
            .split(whereSeparator: { $0.isNewline })
            .compactMap { Int32($0.trimmingCharacters(in: .whitespaces)) }
    }

    func isZeus(_ pid: Int32) -> Bool {
        let command = Server.run("/bin/ps", ["-o", "command=", "-p", "\(pid)"])
        return command.contains((settings.script as NSString).lastPathComponent)
    }

    func isAlive(_ pid: Int32) -> Bool { pid > 0 && (kill(pid, 0) == 0 || errno == EPERM) }

    /// Start the server detached and return at once. Output is appended to the log.
    func start() throws {
        let fm = FileManager.default
        let log = settings.logPath
        try fm.createDirectory(atPath: (log as NSString).deletingLastPathComponent, withIntermediateDirectories: true)
        if !fm.fileExists(atPath: log) { fm.createFile(atPath: log, contents: nil) }
        if let handle = FileHandle(forWritingAtPath: log) {
            let stamp = ISO8601DateFormatter().string(from: Date())
            _ = try? handle.seekToEnd()                       // the throwing calls: a full disk must not end the app
            try? handle.write(contentsOf: Data("\n=== \(stamp) ZEUS Terminal.app starts the server on port \(settings.port) ===\n".utf8))
            try? handle.close()
        }
        guard fm.isExecutableFile(atPath: settings.pythonPath) else {
            throw Failure(L("Python is not at \(settings.pythonPath)", "找不到 Python：\(settings.pythonPath)"))
        }

        var env = ProcessInfo.processInfo.environment
        env["ZEUS_HOME"] = settings.homePath
        env["ZEUS_PORT"] = String(settings.port)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["ZEUS_PYTHON"] = settings.pythonPath
        env.removeValue(forKey: "PORT")             // PORT would win over ZEUS_PORT
        env.removeValue(forKey: "HOST")
        if env["LC_ALL"] == nil && env["LC_CTYPE"] == nil && env["LANG"] == nil {
            env["LC_CTYPE"] = "en_US.UTF-8"         // an app started from Finder has no locale; the log has 中文
        }
        // An app started from Finder gets /usr/bin:/bin:/usr/sbin:/sbin. Add what a terminal has,
        // so the server finds the tools it calls (node, the AI command-line agents).
        let home = NSHomeDirectory()
        var path = (env["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin").split(separator: ":").map(String.init)
        let extra = [(settings.pythonPath as NSString).deletingLastPathComponent, home + "/.local/bin",
                     home + "/miniconda3/bin", home + "/miniconda3/condabin", "/opt/homebrew/bin", "/usr/local/bin"]
        for dir in extra.reversed() where !path.contains(dir) && fm.fileExists(atPath: dir) { path.insert(dir, at: 0) }
        env["PATH"] = path.joined(separator: ":")
        env["ZD_DIR"] = settings.dirPath
        env["ZD_PY"] = settings.pythonPath
        env["ZD_SCRIPT"] = settings.script
        env["ZD_LOG"] = log

        let shell = Process()
        shell.executableURL = URL(fileURLWithPath: "/bin/sh")
        shell.arguments = ["-c", """
            cd "$ZD_DIR" 2>>"$ZD_LOG" || { echo "cannot open the folder $ZD_DIR" >>"$ZD_LOG"; exit 3; }
            [ -f "$ZD_SCRIPT" ] || { echo "no $ZD_SCRIPT in $ZD_DIR" >>"$ZD_LOG"; exit 4; }
            py="$ZD_PY"; script="$ZD_SCRIPT"; log="$ZD_LOG"
            unset ZD_DIR ZD_PY ZD_SCRIPT ZD_LOG
            nohup "$py" "$script" >>"$log" 2>&1 </dev/null &
            echo $!
            """]
        shell.environment = env
        let out = Pipe()
        shell.standardOutput = out
        shell.standardError = FileHandle.nullDevice
        shell.standardInput = FileHandle.nullDevice
        try shell.run()
        let data = (try? out.fileHandleForReading.readToEnd()) ?? Data()
        shell.waitUntilExit()
        switch shell.terminationStatus {
        case 0: break
        case 3: throw Failure(L("The folder \(settings.dirPath) cannot be opened. If it is on the Desktop, allow ZEUS Terminal there: System Settings → Privacy & Security → Files and Folders. Then try again.",
                                "打不开文件夹 \(settings.dirPath)。它在桌面上的话，到「系统设置 → 隐私与安全性 → 文件和文件夹」里允许 ZEUS Terminal 访问桌面，再重试。"))
        case 4: throw Failure(L("\(settings.script) is not in \(settings.dirPath)", "\(settings.dirPath) 里没有 \(settings.script)"))
        default: throw Failure(L("The server could not be started (sh ended with \(shell.terminationStatus)).", "服务没能启动（sh 的退出码是 \(shell.terminationStatus)）。"))
        }
        startedPid = Int32(String(data: data, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? "") ?? 0
    }

    private var waiting: [(String?) -> Void] = []

    /// Calls back with nil once the server answers. Starts it when nothing listens on the port.
    func startAndWait(_ done: @escaping (String?) -> Void) {
        waiting.append(done)
        guard waiting.count == 1 else { return }
        probe { up in
            if up { self.settled(nil); return }
            if self.listeners().isEmpty {
                do { try self.start() } catch { self.settled(error.localizedDescription); return }
            }                                                         // else: something is starting there already; wait for it
            self.poll(since: Date())
        }
    }

    private func poll(since started: Date) {
        probe { up in
            if up { self.settled(nil); return }
            let waited = Date().timeIntervalSince(started)
            let pid = self.startedPid
            if pid > 0 && waited > 1.5 && !self.isAlive(pid) && self.listeners().isEmpty {
                self.settled(L("The server process ended right after it started.", "服务进程刚启动就退出了。"))
                return
            }
            if waited > self.settings.startTimeout {
                self.settled(L("The server did not answer within \(Int(self.settings.startTimeout)) seconds.",
                               "等了 \(Int(self.settings.startTimeout)) 秒，服务还没有应答。"))
                return
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { self.poll(since: started) }
        }
    }

    private func settled(_ problem: String?) {
        let callbacks = waiting
        waiting = []
        callbacks.forEach { $0(problem) }
    }

    /// Ask the server on the port to end (SIGTERM, which ZEUS handles like Ctrl+C) and wait
    /// until nothing listens there. Only a process that runs the ZEUS script is signalled.
    /// Calls back on the main queue with nil, or with what went wrong.
    func stop(_ done: @escaping (String?) -> Void) {
        DispatchQueue.global(qos: .userInitiated).async {
            var problem: String?
            let pids = self.listeners()
            let foreign = pids.filter { !self.isZeus($0) }
            if !foreign.isEmpty {
                let who = foreign.map(String.init).joined(separator: ", ")
                problem = L("Port \(self.settings.port) belongs to another program (process \(who)). It was left alone.",
                            "\(self.settings.port) 端口上是别的程序（进程 \(who)），没有动它。")
            } else {
                for pid in pids { kill(pid, SIGTERM) }
                let deadline = Date().addingTimeInterval(25)
                while Date() < deadline && !self.listeners().isEmpty { Thread.sleep(forTimeInterval: 0.3) }
                if !self.listeners().isEmpty {
                    problem = L("The server on port \(self.settings.port) did not stop within 25 seconds.", "\(self.settings.port) 端口上的服务 25 秒内没有停下来。")
                }
            }
            DispatchQueue.main.async { done(problem) }
        }
    }

    /// The last lines of the log, for the page that says the server did not start.
    func logTail(_ lines: Int = 25) -> String {
        guard let handle = FileHandle(forReadingAtPath: settings.logPath) else { return "" }
        defer { try? handle.close() }
        guard let size = try? handle.seekToEnd(), (try? handle.seek(toOffset: size > 16_384 ? size - 16_384 : 0)) != nil else { return "" }
        let text = String(decoding: (try? handle.readToEnd()) ?? Data(), as: UTF8.self)
        return text.split(separator: "\n", omittingEmptySubsequences: false).suffix(lines).joined(separator: "\n")
    }

    static func run(_ tool: String, _ arguments: [String]) -> String {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: tool)
        p.arguments = arguments
        let out = Pipe()
        p.standardOutput = out
        p.standardError = FileHandle.nullDevice
        do { try p.run() } catch { return "" }
        let data = (try? out.fileHandleForReading.readToEnd()) ?? Data()
        p.waitUntilExit()
        return String(decoding: data, as: UTF8.self)
    }
}

struct Failure: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}
