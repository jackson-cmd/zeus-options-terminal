# ZEUS Terminal 的 macOS 应用

[English → README.md](README.md)

一个很小的原生窗口，让 ZEUS 像普通 Mac 应用一样用。它从 GitHub 下载 ZEUS，替你启动，并自动更新。应用是一个带网页视图的 Swift 程序，页面和浏览器里的一样。

## 安装

需要 macOS 13.3 以上、Python 3.10 以上，以及 Xcode 命令行工具（`xcode-select --install`）。

```bash
git clone https://github.com/jackson-cmd/zeus-options-terminal.git
cd zeus-options-terminal
macos/build.sh --install
```

它会在你的 Mac 上编译，大约一分钟，然后装进 `/Applications`。没有现成的安装包，因为应用没有苹果开发者签名，macOS 会拦下未签名的下载。第一次打开还要安装 ZEUS 的 Python 组件，需要几分钟。

想换 Python，在 `macos/build.sh` 前面加 `ZEUS_PYTHON=/path/to/python3`；想换端口，加 `ZEUS_PORT=8790`。

## 更新

- 应用在打开时和之后每 6 小时问一次 GitHub 有没有新版本。
- 程序有变化时，标题栏会出现「更新」按钮。点它会重启 ZEUS，大约 20 秒。不点的话，下次打开应用时自动装上。
- 新版本起不来时，会换回原来的版本。
- 在「ZEUS Terminal」菜单里可以关掉自动更新。

应用窗口本身不会这样更新。要更新它，先 `git pull`，再编译一次。

## 使用须知

- 退出应用后 ZEUS 还在运行，提醒照常发。菜单里的「退出并停止服务…」会把它一起停掉。
- 端口上已经有 ZEUS 在跑时，应用直接显示它，不再另起一个。
- 交易和设置仍在 `~/.zeus-terminal`，和不用应用时是同一个文件夹。程序在 `~/Library/Application Support/ZEUS Terminal`，不要改里面的文件，改了会挡住更新。
- 外站链接在浏览器里打开，下载存到 `~/Downloads`。
- 免费的期权书也在里面，断网能看。
- 网页自己的通知和页内查找（⌘F）在应用里不能用。

要卸载，先用「退出并停止服务…」退出，再删掉 `/Applications/ZEUS Terminal.app` 和 `~/Library/Application Support/ZEUS Terminal`。

## 给开发者

`Sources/Settings.swift` 读取 `config.json` 和命令行参数。`--check result.json` 会自己把各个页面走一遍，写下结果后退出。请用空闲的端口和临时文件夹：

```bash
open -g -n --env ZEUS_AI_PROVIDER=off "macos/build/ZEUS Terminal.app" --args --port 18950 --home /tmp/zeus-home --dir /path/to/a/clone --check /tmp/check.json
```
