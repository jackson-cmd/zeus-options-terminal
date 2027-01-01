import Foundation

/// The two pages the app draws itself: "starting" and "did not start".
enum Pages {
    static func escape(_ text: String) -> String {
        text.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;").replacingOccurrences(of: "\"", with: "&quot;")
    }

    private static let style = """
        <meta charset="utf-8"><style>
        html,body{height:100%;margin:0;background:#0e0f11;color:#d3d6da;font:15px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}
        main{box-sizing:border-box;max-width:760px;margin:0 auto;padding:18vh 28px 40px}
        h1{font-size:22px;font-weight:600;margin:0 0 10px;color:#eceef0}
        p{margin:6px 0;color:#a0a5ad} code{font:13px ui-monospace,Menlo,monospace;color:#d3d6da}
        pre{font:12px/1.5 ui-monospace,Menlo,monospace;background:#16181b;border:1px solid #303439;border-radius:6px;padding:12px;overflow:auto;max-height:38vh;color:#d3d6da;white-space:pre-wrap}
        a.btn{display:inline-block;margin:14px 10px 0 0;padding:6px 14px;border:1px solid #303439;border-radius:6px;background:#232629;color:#d3d6da;text-decoration:none}
        a.btn:hover{background:#303439}
        </style>
        """

    static func starting(_ s: Settings) -> String {
        """
        <!doctype html><html><head>\(style)<title>ZEUS Terminal</title></head><body><main>
        <h1>\(L("Starting ZEUS", "正在启动 ZEUS"))<span id="dots"></span></h1>
        <p id="doing"></p>
        <p>\(L("Port", "端口")) \(s.port)　<span id="sec"></span></p>
        <p>\(L("Log", "日志")) <code>\(escape((s.logPath as NSString).abbreviatingWithTildeInPath))</code></p>
        </main><script>
        var t0 = Date.now();
        function zeusSay(text) { document.getElementById('doing').textContent = text; }
        setInterval(function () {
          var n = Math.floor((Date.now() - t0) / 1000);
          document.getElementById('sec').textContent = n >= 3 ? n + ' s' : '';
          document.getElementById('dots').textContent = '.'.repeat(1 + n % 3);
        }, 500);
        </script></body></html>
        """
    }

    static func failed(_ s: Settings, reason: String, tail: String) -> String {
        """
        <!doctype html><html><head>\(style)<title>ZEUS Terminal</title></head><body><main style="padding-top:9vh">
        <h1>\(L("ZEUS did not start", "ZEUS 没有启动成功"))</h1>
        <p>\(escape(reason))</p>
        <p>\(L("Log", "日志")) <code>\(escape((s.logPath as NSString).abbreviatingWithTildeInPath))</code></p>
        \(tail.isEmpty ? "" : "<pre>\(escape(tail))</pre>")
        <a class="btn" href="zeusapp://retry">\(L("Try again", "重试"))</a>
        <a class="btn" href="zeusapp://log">\(L("Show the log in Finder", "在访达里显示日志"))</a>
        </main></body></html>
        """
    }

    static func unreachable(_ url: String, reason: String) -> String {
        """
        <!doctype html><html><head>\(style)<title>ZEUS Terminal</title></head><body><main>
        <h1>\(L("This page did not open", "这个页面打不开"))</h1>
        <p><code>\(escape(url))</code></p>
        <p>\(escape(reason))</p>
        </main></body></html>
        """
    }
}
