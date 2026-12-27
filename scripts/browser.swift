import AppKit
import WebKit

final class Browser: NSObject, WKNavigationDelegate {
    private let start: URL
    private var playFirst: Bool
    private var selection: UUID?
    private var web: WKWebView!

    init(start: URL, playFirst: Bool) {
        self.start = start
        self.playFirst = playFirst
    }

    func mount(in host: NSView) {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.mediaTypesRequiringUserActionForPlayback = []
        if playFirst {
            let compactPlayer = """
                if (location.hostname === 'www.youtube.com' && location.pathname === '/watch') {
                    const style = document.createElement('style');
                    style.textContent = `
                        #masthead-container, #secondary, #below, #chat-container { display: none !important; }
                        ytd-watch-flexy, #columns, #primary, #primary-inner, #player, #player-container-outer {
                            width: 100% !important; max-width: none !important; min-width: 0 !important;
                            margin: 0 !important; padding: 0 !important;
                        }
                        html, body { background: #000 !important; }
                    `;
                    document.documentElement.append(style);
                }
                """
            config.userContentController.addUserScript(WKUserScript(
                source: compactPlayer, injectionTime: .atDocumentEnd, forMainFrameOnly: true
            ))
        }

        let frame = NSRect(x: host.bounds.midX - 110, y: host.bounds.midY - 70,
                           width: 220, height: 144)
        web = WKWebView(frame: frame, configuration: config)
        web.navigationDelegate = self
        web.allowsBackForwardNavigationGestures = true
        web.wantsLayer = true
        web.layer?.cornerRadius = 14
        web.layer?.masksToBounds = true
        host.addSubview(web, positioned: .above, relativeTo: nil)
        web.load(URLRequest(url: start))
    }

    func control(_ action: Int32) {
        switch action {
        case 0:
            selection = nil
            web.stopLoading()
            web.removeFromSuperview()
        case 1: web.isHidden = true
        case 2: web.isHidden = false
        case 3:
            if web.canGoBack { web.goBack() }
        case 4: web.reload()
        default: break
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let scheme = action.request.url?.scheme
        guard scheme == "https" || (action.targetFrame?.isMainFrame == false && scheme == "about") else {
            decisionHandler(.cancel)
            return
        }
        if action.targetFrame == nil {
            decisionHandler(.cancel)
            webView.load(action.request)
        } else {
            decisionHandler(.allow)
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard playFirst, let url = webView.url, url.host == "www.youtube.com", url.path == "/results"
        else { return }
        playFirst = false
        let attempt = UUID()
        selection = attempt
        findVideo(attempt, remaining: 12)
    }

    private func findVideo(_ attempt: UUID, remaining: Int) {
        guard remaining > 0, selection == attempt, web.url == start else { return }
        web.evaluateJavaScript("""
            document.querySelector('ytd-video-renderer a#video-title[href^="/watch?v="]')
                ?.getAttribute('href') ?? null
            """) { [weak self] value, _ in
            guard let self, self.selection == attempt, self.web.url == self.start else { return }
            if let path = value as? String,
               let result = URLComponents(string: path),
               result.host == nil, result.path == "/watch",
               let id = result.queryItems?.first(where: { $0.name == "v" })?.value,
               id.range(of: #"^[A-Za-z0-9_-]{11}$"#, options: .regularExpression) != nil,
               let watch = URL(string: "https://www.youtube.com/watch?v=\(id)&autoplay=1") {
                self.selection = nil
                self.web.load(URLRequest(url: watch))
            } else {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) {
                    self.findVideo(attempt, remaining: remaining - 1)
                }
            }
        }
    }
}

private var mountedBrowser: Browser?

@_cdecl("myme_browser_open")
func openBrowser(_ host: UnsafeMutableRawPointer, _ rawURL: UnsafePointer<CChar>, _ play: Bool) -> Bool {
    guard let url = URL(string: String(cString: rawURL)),
          url.scheme == "https", url.user == nil, url.password == nil,
          play ? (url.host == "www.youtube.com" && url.path == "/results")
               : (url.host == "duckduckgo.com" && url.path == "/")
    else { return false }
    mountedBrowser?.control(0)
    let browser = Browser(start: url, playFirst: play)
    mountedBrowser = browser
    browser.mount(in: Unmanaged<NSView>.fromOpaque(host).takeUnretainedValue())
    return true
}

@_cdecl("myme_browser_control")
func controlBrowser(_ action: Int32) {
    mountedBrowser?.control(action)
    if action == 0 { mountedBrowser = nil }
}
