import Cocoa

// ZEUS Terminal.app: the ZEUS page in a window of its own, for this Mac only.
// build.sh compiles these files with swiftc; there is no Xcode project.
// the View menu has its own Full Screen item; without this AppKit adds a second one
UserDefaults.standard.register(defaults: ["NSFullScreenMenuItemEverywhere": false])
let application = NSApplication.shared
let appDelegate = AppDelegate()
application.delegate = appDelegate
application.setActivationPolicy(appDelegate.settings.hidden ? .accessory : .regular)
application.run()
