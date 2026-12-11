# require('electron') in the main process: app, BrowserWindow, webContents,
# ipcMain, protocol, session, dialog, shell, Menu, Tray, Notification,
# nativeTheme, screen, clipboard... as native objects of the main realm.
#
# What SnakeyOS has is used (windows, dialogs, toasts, the clipboard, the
# browser for shell.openExternal); what it does not have is a quiet stand-in
# that answers like Electron does when a feature is off (an empty tray, no
# global shortcuts, no auto-update), so that apps keep going.
import js
from js import rt, realm
from js.rt import UNDEF, JSObject, JSArray, JSFunction, R
from js.interp import native_fn
from electron import jsobj as J, node as N, asar
from electron.jsobj import s, hidden, method, func
from electron.builtins import new_emitter, ee_emit, ee_count, ee_init, opt
from electron.window import WindowHost, WebContents


def _event(extra=None):
    """An Electron event object: preventDefault() sets defaultPrevented."""
    ev = J.new()
    ev.define("defaultPrevented", False)
    method(ev, "preventDefault", lambda this, *a: this.put("defaultPrevented", True))
    if extra:
        for k in extra:
            ev.define(k, extra[k])
    return ev


def _prevented(ev):
    return rt.truthy(ev.get("defaultPrevented"))


class ElectronMain:
    def __init__(self, runtime):
        self.rt = runtime
        self.env = runtime.env
        self.handlers = {}              # ipcMain.handle: channel -> function
        self.execs = {}                 # executeJavaScript id -> promise
        self.next_exec = 1
        self.ready_promise = J.pending()
        self.app_menu = None
        self.env.builtin("events")
        self.EE, self.EE_PROTO = self.env.EE, self.env.EE_PROTO
        self.exports = self._build()

    # ---- the module ----
    def _build(self):
        self.app = self._make_app()
        self.ipcMain = self._make_ipc_main()
        self.BrowserWindow = self._make_browser_window()
        self.protocol = self._make_protocol()
        e = J.module({
            "app": self.app, "ipcMain": self.ipcMain, "BrowserWindow": self.BrowserWindow,
            "BaseWindow": self.BrowserWindow, "webContents": self._make_wc_module(),
            "protocol": self.protocol, "session": self._make_session_module(), "dialog": self._make_dialog(),
            "shell": self._make_shell(), "Menu": self._make_menu()[0], "MenuItem": self._make_menu()[1],
            "Tray": self._make_tray(), "Notification": self._make_notification(),
            "nativeTheme": self._make_theme(), "screen": self._make_screen(), "clipboard": self.make_clipboard(),
            "nativeImage": self.make_native_image(), "globalShortcut": self._make_shortcuts(),
            "powerMonitor": self._make_power_monitor(), "powerSaveBlocker": self._make_psb(),
            "systemPreferences": self._make_sysprefs(), "autoUpdater": self._make_updater(),
            "crashReporter": J.module({"start": lambda *a: UNDEF, "getLastCrashReport": lambda *a: None,
                                       "getUploadedReports": lambda *a: JSArray([]),
                                       "addExtraParameter": lambda *a: UNDEF, "removeExtraParameter": lambda *a: UNDEF,
                                       "getParameters": lambda *a: J.obj(), "getUploadToServer": lambda *a: False,
                                       "setUploadToServer": lambda *a: UNDEF}),
            "net": self._make_net(), "contentTracing": J.module({"startRecording": lambda *a: J.resolved(),
                                                                 "stopRecording": lambda *a: J.resolved(""),
                                                                 "getCategories": lambda *a: J.resolved(JSArray([]))}),
            "desktopCapturer": J.module({"getSources": lambda *a: J.resolved(JSArray([]))}),
            "safeStorage": J.module({"isEncryptionAvailable": lambda *a: False,
                                     "encryptString": lambda *a: J.throw("Error", "Encryption is not available."),
                                     "decryptString": lambda *a: J.throw("Error", "Decryption is not available."),
                                     "getSelectedStorageBackend": lambda *a: "basic_text",
                                     "setUsePlainTextEncryption": lambda *a: UNDEF}),
            "utilityProcess": J.module({"fork": lambda *a: J.throw(
                "Error", "utilityProcess no esta disponible en SnakeyOS: no se pueden lanzar otros procesos")}),
            "MessageChannelMain": self.env.builtin("worker_threads").get("MessageChannel"),
            "inAppPurchase": new_emitter(self.env), "pushNotifications": new_emitter(self.env),
            "TouchBar": J.klass("TouchBar", lambda this, *a: None)[0],
            "ShareMenu": J.klass("ShareMenu", lambda this, *a: None)[0],
        })
        bv = self._make_view_class("BrowserView")
        e.define("BrowserView", bv)
        e.define("WebContentsView", self._make_view_class("WebContentsView"))
        e.define("View", J.klass("View", lambda this, *a: None)[0])
        return e

    # ---- app ----
    def _make_app(self):
        rtm = self.rt
        app = new_emitter(self.env)
        names = [rtm.name]

        def get_path(name=UNDEF, *a):
            n = s(name)
            if n not in rtm.paths:
                J.throw("Error", "Failed to get '%s' path" % n)
            return rtm.paths[n]

        def set_path(name=UNDEF, p=UNDEF, *a):
            rtm.paths[s(name)] = N.host_path(p)

        def quit_(this, *a):
            self.quit_app()

        def exit_(this, code=UNDEF, *a):
            rtm.post(rtm.quit)
        J.methods(app, {
            "whenReady": lambda this, *a: self.ready_promise, "isReady": lambda this, *a: rtm.ready,
            "quit": quit_, "exit": exit_, "relaunch": lambda this, *a: rtm.env.log("warn", "app.relaunch: no se "
                                                                                   "puede reiniciar en SnakeyOS"),
            "focus": lambda this, *a: UNDEF, "hide": lambda this, *a: UNDEF, "show": lambda this, *a: UNDEF,
            "getAppPath": lambda this, *a: rtm.app_path,
            "getPath": lambda this, n=UNDEF, *a: get_path(n), "setPath": lambda this, n=UNDEF, p=UNDEF, *a:
            set_path(n, p),
            "getVersion": lambda this, *a: rtm.version, "getName": lambda this, *a: names[0],
            "setName": lambda this, n=UNDEF, *a: names.__setitem__(0, s(n)),
            "getLocale": lambda this, *a: "es-ES", "getSystemLocale": lambda this, *a: "es-ES",
            "getPreferredSystemLanguages": lambda this, *a: J.to_js(["es-ES"]),
            "getLocaleCountryCode": lambda this, *a: "ES",
            "addRecentDocument": lambda this, *a: UNDEF, "clearRecentDocuments": lambda this, *a: UNDEF,
            "setAsDefaultProtocolClient": lambda this, *a: False, "removeAsDefaultProtocolClient": lambda this, *a: False,
            "isDefaultProtocolClient": lambda this, *a: False, "getApplicationNameForProtocol": lambda this, *a: "",
            "setUserTasks": lambda this, *a: True, "setJumpList": lambda this, *a: "ok",
            "getJumpListSettings": lambda this, *a: J.obj(minItems=0, removedItems=JSArray([])),
            "requestSingleInstanceLock": lambda this, *a: True, "hasSingleInstanceLock": lambda this, *a: True,
            "releaseSingleInstanceLock": lambda this, *a: UNDEF, "setAppUserModelId": lambda this, *a: UNDEF,
            "setLoginItemSettings": lambda this, *a: UNDEF,
            "getLoginItemSettings": lambda this, *a: J.obj(openAtLogin=False, openAsHidden=False,
                                                          executableWillLaunchAtLogin=False),
            "enableSandbox": lambda this, *a: UNDEF, "disableHardwareAcceleration": lambda this, *a: UNDEF,
            "disableDomainBlockingFor3DAPIs": lambda this, *a: UNDEF,
            "isAccessibilitySupportEnabled": lambda this, *a: False,
            "setAccessibilitySupportEnabled": lambda this, *a: UNDEF,
            "getAppMetrics": lambda this, *a: JSArray([]), "getGPUFeatureStatus": lambda this, *a: J.obj(),
            "getGPUInfo": lambda this, *a: J.resolved(J.obj()), "setBadgeCount": lambda this, *a: False,
            "getBadgeCount": lambda this, *a: 0, "isInApplicationsFolder": lambda this, *a: True,
            "isUnityRunning": lambda this, *a: False, "showAboutPanel": lambda this, *a: UNDEF,
            "setAboutPanelOptions": lambda this, *a: UNDEF, "isEmojiPanelSupported": lambda this, *a: False,
            "showEmojiPanel": lambda this, *a: UNDEF,
            "getFileIcon": lambda this, *a: J.resolved(self._image(None)), "setActivationPolicy": lambda this, *a: UNDEF,
            "configureHostResolver": lambda this, *a: UNDEF, "setProxy": lambda this, *a: J.resolved(),
            "resolveProxy": lambda this, *a: J.resolved("DIRECT"), "isHidden": lambda this, *a: False,
            "setSecureKeyboardEntryEnabled": lambda this, *a: UNDEF, "setClientCertRequestPasswordHandler":
            lambda this, *a: UNDEF})
        J.getter(app, "name", lambda this: names[0], lambda this, v: names.__setitem__(0, s(v)))
        app.define("isPackaged", True)
        app.define("commandLine", J.module({"appendSwitch": lambda *a: UNDEF, "appendArgument": lambda *a: UNDEF,
                                            "hasSwitch": lambda *a: False, "getSwitchValue": lambda *a: "",
                                            "removeSwitch": lambda *a: UNDEF}))
        app.define("userAgentFallback", self.user_agent())
        app.define("runningUnderARM64Translation", False)
        J.getter(app, "applicationMenu", lambda this: self.app_menu, lambda this, v: setattr(self, "app_menu", v))
        app.define("accessibilitySupportEnabled", False)
        return app

    def user_agent(self):
        return "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) %s/%s " \
               "Chrome/%s Electron/%s Safari/537.36 SnakeyOS/1.0" % (self.rt.name.replace(" ", ""), self.rt.version,
                                                                     N.CHROME_VERSION, N.ELECTRON_VERSION)

    def become_ready(self):
        """After the main script: 'will-finish-launching', 'ready', whenReady()."""
        self.rt.ready = True
        ee_emit(self.app, "will-finish-launching")
        J.resolve(self.ready_promise, UNDEF)
        ee_emit(self.app, "ready", _event(), J.obj())

    def quit_app(self):
        ev = _event()
        ee_emit(self.app, "before-quit", ev)
        if _prevented(ev):
            return
        for w in list(self.rt.windows.values()):
            if w.js is not None:
                cev = _event()
                ee_emit(w.js, "close", cev)
                if _prevented(cev):
                    return
        ev = _event()
        ee_emit(self.app, "will-quit", ev)
        if _prevented(ev):
            return
        ee_emit(self.app, "quit", _event(), 0)
        self.rt.post(self.rt.quit)

    # ---- ipcMain ----
    def _make_ipc_main(self):
        ipc = new_emitter(self.env)
        self._add_handle_methods(ipc, self.handlers)
        return ipc

    def _add_handle_methods(self, obj, table):
        def handle(this, ch=UNDEF, f=UNDEF, *a):
            if s(ch) in table:
                J.throw("Error", "Attempted to register a second handler for '%s'" % s(ch))
            table[s(ch)] = (f, False)

        def handle_once(this, ch=UNDEF, f=UNDEF, *a):
            table[s(ch)] = (f, True)
        J.methods(obj, {"handle": handle, "handleOnce": handle_once,
                        "removeHandler": lambda this, ch=UNDEF, *a: table.pop(s(ch), None) and UNDEF})

    def _ipc_event(self, wc):
        page_url = wc.url
        frame = J.obj(url=page_url, routingId=1, processId=1, frameTreeNodeId=1, name="", origin=_origin(page_url))
        method(frame, "send", lambda this, ch=UNDEF, *a: wc.send(("ipc", s(ch), _args(a))))
        ev = _event({"sender": wc.js, "frameId": 1, "processId": 1, "senderFrame": frame, "returnValue": UNDEF,
                     "ports": JSArray([])})
        method(ev, "reply", lambda this, ch=UNDEF, *a: wc.send(("ipc", s(ch), _args(a))))
        return ev

    def ipc_message(self, wc, channel, data):
        args = _arr(J.json_value(data))
        ev = self._ipc_event(wc)
        if wc.js is not None:
            ipc = wc.js.get("ipc")
            if isinstance(ipc, JSObject):
                ee_emit(ipc, channel, ev, *args)
            ee_emit(wc.js, "ipc-message", ev, channel, *args)
        ee_emit(self.ipcMain, channel, ev, *args)

    def ipc_sync(self, wc, channel, data):
        args = _arr(J.json_value(data))
        ev = self._ipc_event(wc)
        if wc.js is not None:
            ipc = wc.js.get("ipc")
            if isinstance(ipc, JSObject):
                ee_emit(ipc, channel, ev, *args)
            ee_emit(wc.js, "ipc-message-sync", ev, channel, *args)
        ee_emit(self.ipcMain, channel, ev, *args)
        try:
            return J.json_text(ev.get("returnValue"))
        except rt.JSThrow:
            return None

    def ipc_invoke(self, wc, channel, data, cid):
        args = _arr(J.json_value(data))
        ev = self._ipc_event(wc)
        table = getattr(wc, "handlers", None) or {}
        h = table.get(channel) or self.handlers.get(channel)
        if h is None:
            wc.send(("reply", cid, False, "'%s': Error: No handler registered for '%s'" % (channel, channel)))
            return
        f, once = h
        if once:
            (table if channel in table else self.handlers).pop(channel, None)

        def ok(v):
            try:
                wc.send(("reply", cid, True, J.json_text(v)))
            except rt.JSThrow as e:
                wc.send(("reply", cid, False, "'%s': %s" % (channel, J.error_text(e.value))))

        def bad(e):
            wc.send(("reply", cid, False, "'%s': %s" % (channel, J.error_text(e).split("\n")[0])))
        try:
            r = J.call(f, UNDEF, ev, *args)
        except rt.JSThrow as e:
            bad(e.value)
            return
        J.when(r, ok, bad)

    def exec_done(self, rid, ok, text):
        p = self.execs.pop(rid, None)
        if p is None:
            return
        if ok:
            J.resolve(p, J.json_value(text) if text is not None else UNDEF)
        else:
            J.reject(p, J.error("Error", text or "Script failed to execute"))

    def preload_error(self, wc, path, text):
        if wc.js is not None:
            ee_emit(wc.js, "preload-error", _event(), path, J.error("Error", text))
        self.env.log("error", "preload %s: %s" % (path, text))

    # ---- webContents ----
    def _wc_proto(self):
        p = getattr(self, "wc_proto_", None)
        if p is not None:
            return p
        p = JSObject(self.EE_PROTO)
        rtm = self.rt

        def wc(this):
            w = this.x
            if not isinstance(w, WebContents):
                J.throw("TypeError", "Illegal invocation")
            return w

        def send(this, ch=UNDEF, *args):
            w = wc(this)
            if w.destroyed:
                J.throw("Error", "Object has been destroyed")
            w.send(("ipc", s(ch), _args(args)))

        def execute(this, code=UNDEF, *a):
            w = wc(this)
            pr = J.pending()
            rid = self.next_exec
            self.next_exec += 1
            self.execs[rid] = pr
            w.send(("exec", s(code), rid))
            return pr

        def insert_css(this, css=UNDEF, *a):
            w = wc(this)
            w.css.append(s(css))
            w.send(("css", s(css)))
            return J.resolved("css-%d" % len(w.css))

        def set_open_handler(this, f=UNDEF, *a):
            wc(this).open_handler = f
        zoom = {}
        J.methods(p, {
            "send": send, "loadURL": lambda this, u=UNDEF, *a: self.load(wc(this), s(u)),
            "loadFile": lambda this, f=UNDEF, o=UNDEF, *a: self.load(wc(this), self.file_url(f, o)),
            "executeJavaScript": execute, "executeJavaScriptInIsolatedWorld": lambda this, w=UNDEF, scripts=UNDEF,
            *a: execute(this, "\n".join(s(x.get("code")) for x in scripts.a) if isinstance(scripts, JSArray) else ""),
            "getURL": lambda this, *a: wc(this).url, "getTitle": lambda this, *a: wc(this).title or wc(this).url,
            "isLoading": lambda this, *a: wc(this).loading, "isLoadingMainFrame": lambda this, *a: wc(this).loading,
            "isWaitingForResponse": lambda this, *a: False,
            "isDestroyed": lambda this, *a: wc(this).destroyed, "isCrashed": lambda this, *a: False,
            "openDevTools": lambda this, *a: UNDEF, "closeDevTools": lambda this, *a: UNDEF,
            "isDevToolsOpened": lambda this, *a: False, "toggleDevTools": lambda this, *a: UNDEF,
            "isDevToolsFocused": lambda this, *a: False, "inspectElement": lambda this, *a: UNDEF,
            "setWindowOpenHandler": set_open_handler,
            "reload": lambda this, *a: wc(this).url and self.load(wc(this), wc(this).url, False) and UNDEF,
            "reloadIgnoringCache": lambda this, *a: wc(this).url and self.load(wc(this), wc(this).url, False) and UNDEF,
            "stop": lambda this, *a: UNDEF,
            "canGoBack": lambda this, *a: len(wc(this).history) > 1, "canGoForward": lambda this, *a: False,
            "goBack": lambda this, *a: self._back(wc(this)), "goForward": lambda this, *a: UNDEF,
            "insertCSS": insert_css, "removeInsertedCSS": lambda this, *a: J.resolved(),
            "setZoomFactor": lambda this, f=UNDEF, *a: zoom.__setitem__(id(this), rt.to_num(f)),
            "getZoomFactor": lambda this, *a: zoom.get(id(this), 1.0),
            "setZoomLevel": lambda this, *a: UNDEF, "getZoomLevel": lambda this, *a: 0,
            "setVisualZoomLevelLimits": lambda this, *a: J.resolved(),
            "getUserAgent": lambda this, *a: self.user_agent(), "setUserAgent": lambda this, *a: UNDEF,
            "focus": lambda this, *a: UNDEF, "isFocused": lambda this, *a: True,
            "print": lambda this, *a: UNDEF,
            "printToPDF": lambda this, *a: J.rejected(J.error("Error", "printToPDF no esta disponible en SnakeyOS")),
            "capturePage": lambda this, *a: J.resolved(self._image(None)),
            "setAudioMuted": lambda this, *a: UNDEF, "isAudioMuted": lambda this, *a: False,
            "isCurrentlyAudible": lambda this, *a: False,
            "postMessage": lambda this, ch=UNDEF, msg=UNDEF, *a: send(this, ch, msg),
            "getOSProcessId": lambda this, *a: 4322, "getProcessId": lambda this, *a: 2,
            "setBackgroundThrottling": lambda this, *a: UNDEF, "getBackgroundThrottling": lambda this, *a: True,
            "setIgnoreMenuShortcuts": lambda this, *a: UNDEF, "invalidate": lambda this, *a: UNDEF,
            "sendInputEvent": lambda this, *a: UNDEF, "startDrag": lambda this, *a: UNDEF,
            "setFrameRate": lambda this, *a: UNDEF, "getFrameRate": lambda this, *a: 60,
            "isOffscreen": lambda this, *a: False, "getType": lambda this, *a: "window",
            "copy": lambda this, *a: UNDEF, "paste": lambda this, *a: UNDEF, "cut": lambda this, *a: UNDEF,
            "selectAll": lambda this, *a: UNDEF, "undo": lambda this, *a: UNDEF, "redo": lambda this, *a: UNDEF,
            "replaceMisspelling": lambda this, *a: UNDEF, "findInPage": lambda this, *a: 1,
            "stopFindInPage": lambda this, *a: UNDEF, "getPrintersAsync": lambda this, *a: J.resolved(JSArray([])),
            "setDevToolsWebContents": lambda this, *a: UNDEF, "forcefullyCrashRenderer": lambda this, *a: UNDEF,
            "close": lambda this, *a: self._close_contents(wc(this)), "destroy": lambda this, *a:
            self._close_contents(wc(this)),
        })
        J.getter(p, "id", lambda this: wc(this).id)
        J.getter(p, "session", lambda this: self.default_session)
        J.getter(p, "hostWebContents", lambda this: None)
        J.getter(p, "devToolsWebContents", lambda this: None)
        J.getter(p, "mainFrame", lambda this: self._ipc_event(wc(this)).get("senderFrame"))
        J.getter(p, "navigationHistory", lambda this: J.module({
            "canGoBack": lambda *a: len(wc(this).history) > 1, "canGoForward": lambda *a: False,
            "goBack": lambda *a: self._back(wc(this)), "goForward": lambda *a: UNDEF,
            "getActiveIndex": lambda *a: len(wc(this).history) - 1, "length": lambda *a: len(wc(this).history),
            "clear": lambda *a: UNDEF}))
        J.getter(p, "debugger", lambda this: self._debugger())
        J.getter(p, "audioMuted", lambda this: False, lambda this, v: None)
        J.getter(p, "zoomFactor", lambda this: zoom.get(id(this), 1.0),
                 lambda this, v: zoom.__setitem__(id(this), rt.to_num(v)))
        J.getter(p, "userAgent", lambda this: self.user_agent(), lambda this, v: None)
        J.getter(p, "backgroundThrottling", lambda this: True, lambda this, v: None)
        self.wc_proto_ = p
        return p

    def _debugger(self):
        d = new_emitter(self.env)
        J.methods(d, {"attach": lambda this, *a: UNDEF, "detach": lambda this, *a: UNDEF,
                      "isAttached": lambda this, *a: False,
                      "sendCommand": lambda this, *a: J.rejected(J.error("Error", "debugger no disponible"))})
        return d

    def make_contents_obj(self, wc):
        o = JSObject(self._wc_proto())
        ee_init(o)
        o.x = wc
        wc.js = o
        wc.handlers = {}
        wc.open_handler = None
        ipc = new_emitter(self.env)
        self._add_handle_methods(ipc, wc.handlers)
        o.define("ipc", ipc)
        return o

    def _close_contents(self, wc):
        wc.close()
        if wc.js is not None:
            ee_emit(wc.js, "destroyed")

    def _back(self, wc):
        if len(wc.history) > 1:
            wc.history.pop()
            self.load(wc, wc.history.pop())

    def file_url(self, f, o=UNDEF):
        from electron.more import pct
        path = N.resolve(self.rt.app_path, N.host_path(f))
        url = "file://" + pct(path)
        q = opt(o, "query", None)
        if isinstance(q, JSObject):
            url += "?" + "&".join("%s=%s" % (pct(s(k)), pct(s(q.get(k)))) for k in rt.own_enum_keys(q))
        elif type(opt(o, "search", None)) is str:
            url += "?" + s(opt(o, "search")).lstrip("?")
        h = opt(o, "hash", None)
        if type(h) is str and h:
            url += "#" + h.lstrip("#")
        return url

    def load(self, wc, url, record=True):
        """webContents.loadURL: a promise that settles when the page has loaded (or failed)."""
        p = J.pending()
        if not hasattr(wc, "waiters"):
            wc.waiters = []
        wc.waiters.append(p)
        if wc.js is not None:
            ee_emit(wc.js, "did-start-loading")
            ee_emit(wc.js, "did-start-navigation", _event(), url, False, True)
        wc.load(url.split("#")[0] if not url.startswith("about:") else url, record)
        return p

    def page_loaded(self, wc, ok, err):
        """In the main realm, after a page loaded: Electron's loading events, in Electron's order."""
        waiters = getattr(wc, "waiters", [])
        wc.waiters = []
        o = wc.js
        if o is not None:
            if ok:
                ee_emit(o, "did-navigate", _event(), wc.url, 200, "OK")
                ee_emit(o, "dom-ready", _event())
                if wc.title:
                    ee_emit(o, "page-title-updated", _event(), wc.title, True)
                    h = wc.host
                    if h is not None and h.js is not None:
                        ev = _event()
                        ee_emit(h.js, "page-title-updated", ev, wc.title, True)
                        if not _prevented(ev):          # <title> wins over the window option, as in Electron
                            h.set_title(wc.title)
                ee_emit(o, "did-finish-load", _event())
            else:
                ee_emit(o, "did-fail-load", _event(), -2, err or "ERR_FAILED", wc.url, True, 1, 1)
            ee_emit(o, "did-stop-loading", _event())
            for level, text in wc.page_log():
                if level == "error":
                    ee_emit(o, "console-message", _event(), 3, text, 0, wc.url)
        h = wc.host
        if h is not None and h.js is not None and not h.ready_shown and h.wc is wc:
            h.ready_shown = True
            ee_emit(h.js, "ready-to-show", _event())
        for p in waiters:
            if ok:
                J.resolve(p, UNDEF)
            else:
                J.reject(p, J.error("Error", "ERR_FAILED (-2) loading '%s': %s" % (wc.url, err or ""), code="ERR_FAILED",
                                    errno=-2, url=wc.url))

    def navigate_request(self, wc, url):
        o = wc.js
        if o is not None:
            ev = _event({"url": url, "isMainFrame": True})
            ee_emit(o, "will-navigate", ev, url)
            if _prevented(ev):
                return
            ee_emit(o, "will-frame-navigate", _event({"url": url}))
        self.load(wc, url)

    def open_window_request(self, wc, url):
        """A link to a new window (window.open, target=_blank): setWindowOpenHandler decides."""
        h = getattr(wc, "open_handler", None)
        action, overrides = "allow", None
        if isinstance(h, JSFunction):
            r = J.call(h, UNDEF, J.obj(url=url, frameName="", features="", disposition="new-window",
                                       referrer=J.obj(url=wc.url, policy="strict-origin-when-cross-origin"),
                                       postBody=UNDEF))
            if isinstance(r, JSObject):
                action = s(r.get("action")) if r.get("action") is not UNDEF else "deny"
                overrides = r.get("overrideBrowserWindowOptions")
        if action != "allow":
            return
        opts = J.to_py(overrides) if isinstance(overrides, JSObject) else {}
        win = rt.construct(self.BrowserWindow, [J.to_js(opts)])
        if wc.js is not None:
            ee_emit(wc.js, "did-create-window", win, J.obj(url=url, frameName="", options=J.to_js(opts)))
        self.load(win.x.wc, url)

    # ---- BrowserWindow ----
    def _make_browser_window(self):
        rtm = self.rt

        def init(this, o=UNDEF, *a):
            ee_init(this)
            opts = J.to_py(o) if isinstance(o, JSObject) else {}
            host = WindowHost(rtm, opts)
            this.x = host
            host.js = this
            this.define("id", host.id)
            this.define("webContents", self.make_contents_obj(host.wc))
        C, p = J.klass("BrowserWindow", init, self.EE_PROTO, self.EE)

        def host(this):
            h = this.x
            if not isinstance(h, WindowHost):
                J.throw("TypeError", "Illegal invocation")
            return h

        def close(this, *a):
            h = host(this)
            if h.destroyed:
                return
            ev = _event()
            ee_emit(this, "close", ev)
            if _prevented(ev):
                return
            h.close()
            rtm.post(lambda: self.window_closed(h))

        def destroy(this, *a):
            h = host(this)
            if h.destroyed:
                return
            h.close()
            rtm.post(lambda: self.window_closed(h))

        def show(this, *a):
            h = host(this)
            was = h.visible and h.view is not None
            h.show()
            if rtm.ui is not None and h.desktop_win is not None:
                rtm.ui.focus(h)
            if not was:
                ee_emit(this, "show")

        def bounds(this):
            h = host(this)
            win = h.desktop_win
            x = win.x if win is not None else (h.x or 0)
            y = win.y if win is not None else (h.y or 0)
            w = win.w if win is not None else h.w
            hh = win.h if win is not None else h.h
            return J.obj(x=x, y=y, width=w, height=hh)

        def set_bounds(this, b=UNDEF, *a):
            h = host(this)
            for k, attr in (("x", "x"), ("y", "y"), ("width", "w"), ("height", "h")):
                v = opt(b, k, None)
                if v not in (None, UNDEF):
                    setattr(h, attr, int(rt.to_num(v)))
            win = h.desktop_win
            if win is not None:
                win.x, win.y = int(h.x or win.x), int(h.y or win.y)
                win.resize(h.w, h.h)

        def set_size(this, w=UNDEF, hh=UNDEF, *a):
            set_bounds(this, J.obj(width=w, height=hh))

        def center(this, *a):
            h = host(this)
            win = h.desktop_win
            if win is not None and rtm.ui is not None:
                sw, sh = rtm.ui.screen()
                win.x, win.y = max(0, (sw - win.w) // 2), max(30, (sh - win.h) // 2)

        def focused(this):
            h = host(this)
            win = h.desktop_win
            try:
                from desktop import wm
                return win is not None and wm.wm.top() is win
            except Exception:
                return h.visible
        noop = lambda this, *a: UNDEF                  # noqa: E731
        J.methods(p, {
            "loadURL": lambda this, u=UNDEF, *a: self.load(host(this).wc, s(u)),
            "loadFile": lambda this, f=UNDEF, o=UNDEF, *a: self.load(host(this).wc, self.file_url(f, o)),
            "reload": lambda this, *a: host(this).wc.url and self.load(host(this).wc, host(this).wc.url, False) and UNDEF,
            "show": show, "showInactive": show, "hide": lambda this, *a: (host(this).hide(), ee_emit(this, "hide"),
                                                                           UNDEF)[2],
            "close": close, "destroy": destroy,
            "focus": lambda this, *a: rtm.ui is not None and rtm.ui.focus(host(this)) and UNDEF,
            "blur": noop, "isFocused": lambda this, *a: focused(this),
            "isDestroyed": lambda this, *a: host(this).destroyed, "isVisible": lambda this, *a: host(this).visible,
            "isMinimized": lambda this, *a: bool(host(this).desktop_win and host(this).desktop_win.minimized),
            "isMaximized": lambda this, *a: bool(host(this).desktop_win and host(this).desktop_win.maximized),
            "isNormal": lambda this, *a: True,
            "maximize": lambda this, *a: rtm.ui is not None and rtm.ui.maximize(host(this)) and UNDEF,
            "unmaximize": noop, "minimize": lambda this, *a: rtm.ui is not None and rtm.ui.minimize(host(this))
            and UNDEF,
            "restore": lambda this, *a: rtm.ui is not None and rtm.ui.focus(host(this)) and UNDEF,
            "isFullScreen": lambda this, *a: False, "setFullScreen": noop, "isSimpleFullScreen": lambda this, *a: False,
            "setSimpleFullScreen": noop, "isFullScreenable": lambda this, *a: False, "setFullScreenable": noop,
            "setTitle": lambda this, t=UNDEF, *a: host(this).set_title(s(t)),
            "getTitle": lambda this, *a: host(this).title,
            "getBounds": lambda this, *a: bounds(this), "getContentBounds": lambda this, *a: bounds(this),
            "getNormalBounds": lambda this, *a: bounds(this), "setBounds": set_bounds, "setContentBounds": set_bounds,
            "getSize": lambda this, *a: JSArray([bounds(this).get("width"), bounds(this).get("height")]),
            "getContentSize": lambda this, *a: JSArray([bounds(this).get("width"), bounds(this).get("height")]),
            "setSize": set_size, "setContentSize": set_size,
            "getPosition": lambda this, *a: JSArray([bounds(this).get("x"), bounds(this).get("y")]),
            "setPosition": lambda this, x=UNDEF, y=UNDEF, *a: set_bounds(this, J.obj(x=x, y=y)),
            "center": center, "setMinimumSize": noop, "setMaximumSize": noop,
            "getMinimumSize": lambda this, *a: JSArray([0, 0]), "getMaximumSize": lambda this, *a: JSArray([0, 0]),
            "setResizable": noop, "isResizable": lambda this, *a: True, "setMovable": noop,
            "isMovable": lambda this, *a: True, "setMinimizable": noop, "isMinimizable": lambda this, *a: True,
            "setMaximizable": noop, "isMaximizable": lambda this, *a: True, "setClosable": noop,
            "isClosable": lambda this, *a: True, "setAlwaysOnTop": noop, "isAlwaysOnTop": lambda this, *a: False,
            "moveTop": noop, "moveAbove": noop,
            "setMenu": noop, "removeMenu": noop, "setMenuBarVisibility": noop, "setAutoHideMenuBar": noop,
            "isMenuBarAutoHide": lambda this, *a: True, "isMenuBarVisible": lambda this, *a: False,
            "setIcon": noop, "setSkipTaskbar": noop, "setProgressBar": noop, "setOverlayIcon": noop,
            "flashFrame": noop, "setBackgroundColor": noop, "getBackgroundColor": lambda this, *a: "#FFFFFF",
            "setOpacity": noop, "getOpacity": lambda this, *a: 1, "setHasShadow": noop,
            "hasShadow": lambda this, *a: True, "setVibrancy": noop, "setBackgroundMaterial": noop,
            "setThumbarButtons": lambda this, *a: True, "setThumbnailClip": lambda this, *a: True,
            "setThumbnailToolTip": lambda this, *a: True, "setAppDetails": noop,
            "setTitleBarOverlay": noop, "setFocusable": noop, "isFocusable": lambda this, *a: True,
            "setKiosk": noop, "isKiosk": lambda this, *a: False, "setVisibleOnAllWorkspaces": noop,
            "isVisibleOnAllWorkspaces": lambda this, *a: False, "setContentProtection": noop,
            "setIgnoreMouseEvents": noop, "setShape": noop, "setAspectRatio": noop, "previewFile": noop,
            "closeFilePreview": noop, "setDocumentEdited": noop, "isDocumentEdited": lambda this, *a: False,
            "setRepresentedFilename": noop, "getRepresentedFilename": lambda this, *a: "",
            "setEnabled": noop, "isEnabled": lambda this, *a: True, "setWindowButtonVisibility": noop,
            "getNativeWindowHandle": lambda this, *a: self._buffer(b"\0" * 8),
            "getMediaSourceId": lambda this, *a: "window:%d:0" % host(this).id,
            "getParentWindow": lambda this, *a: None, "getChildWindows": lambda this, *a: JSArray([]),
            "setParentWindow": noop, "isModal": lambda this, *a: False, "isTabletMode": lambda this, *a: False,
            "capturePage": lambda this, *a: J.resolved(self._image(None)),
            "addBrowserView": lambda this, v=UNDEF, *a: self._attach(this, v),
            "setBrowserView": lambda this, v=UNDEF, *a: self._attach(this, v),
            "setTopBrowserView": lambda this, v=UNDEF, *a: self._attach(this, v),
            "removeBrowserView": lambda this, v=UNDEF, *a: self._detach(this, v),
            "getBrowserView": lambda this, *a: getattr(host(this), "view_js", None),
            "getBrowserViews": lambda this, *a: JSArray([x for x in [getattr(host(this), "view_js", None)] if x]),
            "hookWindowMessage": noop, "isWindowMessageHooked": lambda this, *a: False,
            "unhookWindowMessage": noop, "unhookAllWindowMessages": noop,
            "invalidateShadow": noop, "setAccentColor": noop, "getAccentColor": lambda this, *a: "#0078D4",
        })

        def content_view(this):
            cv = J.new()
            J.methods(cv, {"addChildView": lambda t, v=UNDEF, *a: self._attach(this, v),
                           "removeChildView": lambda t, v=UNDEF, *a: self._detach(this, v),
                           "setBounds": noop, "getBounds": lambda t, *a: bounds(this),
                           "setBackgroundColor": noop, "setVisible": noop})
            cv.define("children", JSArray([x for x in [getattr(host(this), "view_js", None)] if x]))
            return cv
        J.getter(p, "contentView", content_view, lambda this, v: None)
        J.getter(p, "title", lambda this: host(this).title, lambda this, v: host(this).set_title(s(v)))
        for name in ("autoHideMenuBar", "simpleFullScreen", "fullScreen", "focusable", "visibleOnAllWorkspaces",
                     "shadow", "menuBarVisible", "kiosk", "documentEdited", "excludedFromShownWindowsMenu"):
            J.getter(p, name, lambda this: False, lambda this, v: None)
        for name in ("resizable", "movable", "minimizable", "maximizable", "closable", "fullScreenable"):
            J.getter(p, name, lambda this: True, lambda this, v: None)
        all_windows = lambda *a: JSArray([w.js for w in rtm.windows.values() if w.js is not None and  # noqa: E731
                                          not w.destroyed])

        def focused_window(*a):
            for w in rtm.windows.values():
                if w.js is not None and not w.destroyed and w.visible:
                    try:
                        from desktop import wm
                        if wm.wm.top() is w.desktop_win:
                            return w.js
                    except Exception:
                        return w.js
            return None

        def from_wc(c=UNDEF, *a):
            for w in rtm.windows.values():
                if w.wc.js is c or getattr(w, "shown", None) is not None and w.shown.js is c:
                    return w.js
            return None
        for name, f in (("getAllWindows", all_windows), ("getFocusedWindow", focused_window),
                        ("fromWebContents", from_wc), ("fromBrowserView", lambda v=UNDEF, *a: None),
                        ("fromId", lambda i=UNDEF, *a: getattr(rtm.windows.get(int(rt.to_num(i))), "js", None))):
            hidden(C, name, func(f, name))
        return C

    def _make_view_class(self, name):
        """BrowserView / WebContentsView: a page that covers its window once attached."""
        rtm = self.rt

        def init(this, o=UNDEF, *a):
            ee_init(this)
            prefs = J.to_py(opt(o, "webPreferences", None)) or {}
            wc = WebContents(rtm, prefs if isinstance(prefs, dict) else {}, None)
            this.x = wc
            this.define("webContents", self.make_contents_obj(wc))
        C, p = J.klass(name, init, self.EE_PROTO, self.EE)
        noop = lambda this, *a: UNDEF                  # noqa: E731
        J.methods(p, {"setBounds": noop, "getBounds": lambda this, *a: J.obj(x=0, y=0, width=800, height=600),
                      "setAutoResize": noop, "setBackgroundColor": noop, "setVisible": noop,
                      "setBorderRadius": noop})
        return C

    def _attach(self, win, view):
        h = win.x
        if not isinstance(view, JSObject) or not isinstance(view.x, WebContents):
            return UNDEF
        wc = view.x
        wc.host = h
        wc.width = h.wc.width
        h.view_js = view
        h.wc_main = getattr(h, "wc_main", h.wc)
        h.wc = wc                       # what the window shows now
        v = h.view
        if v is not None:
            v.tab.wc = wc
            v.page_switched()
        return UNDEF

    def _detach(self, win, view):
        h = win.x
        main = getattr(h, "wc_main", None)
        if main is not None:
            h.wc = main
            h.view_js = None
            if h.view is not None:
                h.view.tab.wc = main
                h.view.page_switched()
        return UNDEF

    def window_close_event(self, host):
        """The user clicks the close button: 'close' may be prevented. True to close."""
        if host.js is None:
            return True
        ev = _event()
        ee_emit(host.js, "close", ev)
        return not _prevented(ev)

    def window_closed(self, host):
        if host.js is not None:
            ee_emit(host.js, "closed")
        wc = host.wc
        host.destroy()
        if wc.js is not None:
            ee_emit(wc.js, "destroyed")
        if not any(not w.destroyed for w in self.rt.windows.values()):
            if ee_count(self.app, "window-all-closed"):
                ee_emit(self.app, "window-all-closed")
            else:
                self.quit_app()

    def window_event(self, host, name):
        if host.js is not None:
            ee_emit(host.js, name)

    def _make_wc_module(self):
        rtm = self.rt
        return J.module({"getAllWebContents": lambda *a: JSArray([w.js for w in rtm.contents.values() if w.js]),
                         "getFocusedWebContents": lambda *a: next((w.js for w in rtm.contents.values() if w.js), None),
                         "fromId": lambda i=UNDEF, *a: getattr(rtm.contents.get(int(rt.to_num(i))), "js", None),
                         "fromFrame": lambda *a: None, "fromDevToolsTargetId": lambda *a: None})

    # ---- protocol and session ----
    def _make_protocol(self):
        rtm = self.rt

        def register(kind):
            def f(scheme=UNDEF, handler=UNDEF, *a):
                rtm.protocols[s(scheme).lower()] = (kind, handler)
                return True
            return f

        def unregister(scheme=UNDEF, *a):
            rtm.protocols.pop(s(scheme).lower(), None)
            return True
        t = {"registerSchemesAsPrivileged": lambda *a: UNDEF, "handle": register("handle"),
             "unhandle": unregister, "isProtocolHandled": lambda sc=UNDEF, *a: s(sc).lower() in rtm.protocols,
             "unregisterProtocol": unregister, "uninterceptProtocol": unregister,
             "isProtocolRegistered": lambda sc=UNDEF, *a: s(sc).lower() in rtm.protocols,
             "isProtocolIntercepted": lambda sc=UNDEF, *a: s(sc).lower() in rtm.protocols}
        for kind in ("File", "String", "Buffer", "Http", "Stream"):
            t["register%sProtocol" % kind] = register(kind.lower())
            t["intercept%sProtocol" % kind] = register(kind.lower())
        return J.module(t)

    def serve_protocol(self, h, url, method_, headers, body):
        """One of the app's protocol handlers answers a request (from a page loading: LOCK is held)."""
        kind, handler = h
        out = [None]

        def go():
            req = J.obj(url=url, method=method_, referrer="", headers=self._headers(headers),
                        uploadData=JSArray([]))
            done = [False, UNDEF]

            def cb(F, this, v=UNDEF, *a):
                done[0], done[1] = True, v
                return UNDEF
            if kind == "handle":
                result = J.call(handler, UNDEF, req)
                def fin(v):
                    done[0], done[1] = True, v
                J.when(result, fin, fin)
            else:
                J.call(handler, UNDEF, req, native_fn(cb, "callback", 1))
            for _ in range(400):                       # its promises and our fetch()'s timers
                if done[0]:
                    break
                self.rt.ctx.run_jobs(500)
                self.env.run_timers()
            if not done[0]:
                out[0] = (504, url, {"content-type": "text/plain"}, b"protocol handler did not answer")
                return
            out[0] = self._protocol_result(kind, done[1], url)
        prev = realm.current()
        on_err = R.on_error
        self.rt.main_call(go, 30000)
        if prev is not None and prev is not self.rt.ctx.realm and not prev.dead:
            if realm.enter(prev):
                js._NS["LEX"] = R.lex
            R.on_error = on_err
        return out[0]

    def _protocol_result(self, kind, v, url):
        if kind == "handle":
            if isinstance(v, JSObject) and isinstance(v.x, list) and len(v.x) == 2 and isinstance(v.x[0], bytes):
                hd = v.get("headers")
                return (int(rt.to_num(v.get("status"))), url, dict(hd.x) if isinstance(hd, JSObject) and
                        isinstance(hd.x, dict) else {}, v.x[0])
            return (500, url, {"content-type": "text/plain"}, ("bad protocol response: %s" % J.error_text(v)).encode())
        if type(v) in (int, float):
            return (404, url, {"content-type": "text/plain"}, b"error %d" % int(v))
        if kind == "file":
            path = s(v.get("path")) if isinstance(v, JSObject) else s(v)
            try:
                return (200, url, {"content-type": _ctype(path)}, asar.read(N.host_path(path)))
            except OSError:
                return (404, url, {"content-type": "text/plain"}, b"not found")
        if kind == "http":
            from electron.more import _do_fetch
            try:
                return _do_fetch(s(v.get("url")) if isinstance(v, JSObject) else s(v))
            except OSError as e:
                return (502, url, {"content-type": "text/plain"}, str(e).encode())
        data = v.get("data") if isinstance(v, JSObject) and J.bytes_of(v) is None else v
        mime = s(v.get("mimeType")) if isinstance(v, JSObject) and v.get("mimeType") is not UNDEF else "text/html"
        b = J.bytes_of(data)
        return (200, url, {"content-type": mime}, b if b is not None else s(data).encode("utf-8"))

    def _headers(self, d):
        f = self.env.builtin("_fetch").get("Headers")
        return J.call(f, UNDEF, J.to_js(d))

    def _make_session_module(self):
        def make_session(part="persist:default"):
            sess = new_emitter(self.env)
            wr = J.new()
            for n in ("onBeforeRequest", "onBeforeSendHeaders", "onSendHeaders", "onHeadersReceived",
                      "onResponseStarted", "onBeforeRedirect", "onCompleted", "onErrorOccurred"):
                wr.define(n, func(lambda *a: UNDEF, n))
            cookies = new_emitter(self.env)
            J.methods(cookies, {"get": lambda this, *a: J.resolved(JSArray([])), "set": lambda this, *a: J.resolved(),
                                "remove": lambda this, *a: J.resolved(), "flushStore": lambda this, *a: J.resolved()})
            noop = lambda this, *a: UNDEF          # noqa: E731
            J.methods(sess, {
                "setPermissionRequestHandler": noop, "setPermissionCheckHandler": noop,
                "setDevicePermissionHandler": noop, "setDisplayMediaRequestHandler": noop,
                "setCertificateVerifyProc": noop, "setBluetoothPairingHandler": noop,
                "clearCache": lambda this, *a: J.resolved(), "clearStorageData": lambda this, *a: J.resolved(),
                "clearHostResolverCache": lambda this, *a: J.resolved(), "clearAuthCache": lambda this, *a: J.resolved(),
                "clearData": lambda this, *a: J.resolved(), "flushStorageData": noop,
                "setUserAgent": noop, "getUserAgent": lambda this, *a: self.user_agent(),
                "setProxy": lambda this, *a: J.resolved(), "resolveProxy": lambda this, *a: J.resolved("DIRECT"),
                "forceReloadProxyConfig": lambda this, *a: J.resolved(), "closeAllConnections": lambda this, *a:
                J.resolved(), "setSpellCheckerLanguages": noop,
                "getSpellCheckerLanguages": lambda this, *a: JSArray([]), "setSpellCheckerEnabled": noop,
                "isSpellCheckerEnabled": lambda this, *a: False, "setSpellCheckerDictionaryDownloadURL": noop,
                "addWordToSpellCheckerDictionary": lambda this, *a: False,
                "getCacheSize": lambda this, *a: J.resolved(0), "downloadURL": noop, "preconnect": noop,
                "loadExtension": lambda this, *a: J.rejected(J.error("Error", "extensiones no disponibles")),
                "removeExtension": noop, "getAllExtensions": lambda this, *a: JSArray([]),
                "getExtension": lambda this, *a: None, "setPreloads": noop, "getPreloads": lambda this, *a: JSArray([]),
                "registerPreloadScript": lambda this, *a: "preload", "unregisterPreloadScript": noop,
                "getPreloadScripts": lambda this, *a: JSArray([]), "setCodeCachePath": noop,
                "setSSLConfig": noop, "allowNTLMCredentialsForDomains": noop,
                "fetch": lambda this, *a: J.call(self.env.builtin("_fetch").get("fetch"), UNDEF, *a),
                "isPersistent": lambda this, *a: True, "getStoragePath": lambda this, *a: self.rt.paths["userData"],
                "setDownloadPath": noop, "enableNetworkEmulation": noop, "disableNetworkEmulation": noop})
            for k, v in (("webRequest", wr), ("cookies", cookies), ("protocol", self.protocol),
                         ("storagePath", self.rt.paths["userData"]), ("availableSpellCheckerLanguages", JSArray([])),
                         ("serviceWorkers", new_emitter(self.env)), ("netLog", J.module({
                             "startLogging": lambda *a: J.resolved(), "stopLogging": lambda *a: J.resolved(),
                             "currentlyLogging": False})),
                         ("spellCheckerEnabled", False), ("partition", part)):
                sess.define(k, v)
            return sess
        self.default_session = make_session()
        parts = {}

        def from_partition(p=UNDEF, *a):
            k = s(p)
            if k not in parts:
                parts[k] = make_session(k)
            return parts[k]
        return J.module({"defaultSession": self.default_session, "fromPartition": from_partition,
                         "fromPath": lambda p=UNDEF, *a: from_partition(p)})

    # ---- dialogs, shell, notifications ----
    def _make_dialog(self):
        rtm = self.rt

        def opts_of(a, b):
            return b if isinstance(a, JSObject) and isinstance(a.x, WindowHost) else a

        def message_box(a=UNDEF, b=UNDEF, *x):
            o = opts_of(a, b)
            p = J.pending()
            buttons = [s(v) for v in o.get("buttons").a] if isinstance(o, JSObject) and \
                isinstance(o.get("buttons"), JSArray) else []
            title = s(opt(o, "title", rtm.name))
            msg = s(opt(o, "message", ""))
            detail = opt(o, "detail", None)
            if type(detail) is str and detail:
                msg += " " + detail
            if rtm.ui is None:
                J.resolve(p, J.obj(response=int(rt.to_num(opt(o, "defaultId", 0))), checkboxChecked=False))
                return p

            def done(i):
                rtm.post(lambda: J.resolve(p, J.obj(response=i, checkboxChecked=False)))
            rtm.ui.message_box(title, msg, buttons or ["Aceptar"], done)
            return p

        def message_box_sync(a=UNDEF, b=UNDEF, *x):
            o = opts_of(a, b)
            if rtm.ui is not None:                           # it cannot wait here: show it, answer the default
                message_box(a, b)
            return int(rt.to_num(opt(o, "defaultId", 0)))

        def error_box(title=UNDEF, content=UNDEF, *x):
            if rtm.ui is not None:
                rtm.ui.error(s(title), s(content))
            rtm.env.log("error", "%s: %s" % (s(title), s(content)))

        def open_dialog(a=UNDEF, b=UNDEF, *x, save=False):
            o = opts_of(a, b)
            p = J.pending()
            default = s(opt(o, "defaultPath", rtm.paths["documents"] + "/"))
            if rtm.ui is None:
                J.resolve(p, J.obj(canceled=True, filePaths=JSArray([]), filePath=""))
                return p

            def done(v):
                ok = type(v) is str and v.strip() != ""
                path = v.strip() if ok else ""
                if save:
                    res = lambda: J.resolve(p, J.obj(canceled=not ok, filePath=path))     # noqa: E731
                else:
                    res = lambda: J.resolve(p, J.obj(canceled=not ok,                     # noqa: E731
                                                     filePaths=JSArray([path] if ok else [])))
                rtm.post(res)
            rtm.ui.ask_path(s(opt(o, "title", "Guardar" if save else "Abrir")), N.host_path(default), done)
            return p
        return J.module({"showMessageBox": message_box, "showMessageBoxSync": message_box_sync,
                         "showErrorBox": error_box, "showOpenDialog": open_dialog,
                         "showOpenDialogSync": lambda *a: UNDEF,
                         "showSaveDialog": lambda a=UNDEF, b=UNDEF, *x: open_dialog(a, b, save=True),
                         "showSaveDialogSync": lambda *a: UNDEF,
                         "showCertificateTrustDialog": lambda *a: J.resolved()})

    def _make_shell(self):
        rtm = self.rt

        def open_external(url=UNDEF, *a):
            u = s(url)
            if rtm.ui is not None and u.startswith(("http:", "https:", "file:")):
                rtm.ui.open_external(u)
            else:
                rtm.env.log("info", "shell.openExternal: " + u)
            return J.resolved()

        def open_path(p=UNDEF, *a):
            if rtm.ui is not None:
                rtm.ui.open_path(N.host_path(p))
            return J.resolved("")
        return J.module({"openExternal": open_external, "openPath": open_path,
                         "showItemInFolder": lambda p=UNDEF, *a: open_path(N.dirname(N.host_path(p))) and UNDEF,
                         "beep": lambda *a: UNDEF, "trashItem": lambda *a: J.rejected(J.error(
                             "Error", "la papelera no esta disponible")),
                         "moveItemToTrash": lambda *a: False, "writeShortcutLink": lambda *a: False,
                         "readShortcutLink": lambda *a: J.throw("Error", "no se puede leer el acceso directo")})

    def _make_notification(self):
        rtm = self.rt

        def init(this, o=UNDEF, *a):
            ee_init(this)
            for k in ("title", "body", "subtitle", "silent", "icon"):
                this.define(k, opt(o, k, ""))

        def show(this, *a):
            text = s(this.get("title"))
            body = s(this.get("body"))
            if body:
                text += ": " + body
            if rtm.ui is not None:
                rtm.ui.toast(text)
            rtm.env.log("info", "Notificacion: " + text)
            rtm.post(lambda: ee_emit(this, "show", _event()))
        C, p = J.klass("Notification", init, self.EE_PROTO, self.EE)
        J.methods(p, {"show": show, "close": lambda this, *a: ee_emit(this, "close", _event()) and UNDEF})
        hidden(C, "isSupported", func(lambda *a: True, "isSupported"))
        return C

    def _make_menu(self):
        if getattr(self, "menu_classes", None):
            return self.menu_classes

        def item_init(this, o=UNDEF, *a):
            ee_init(this)
            if isinstance(o, JSObject):
                for k in rt.own_enum_keys(o):
                    v = o.get(k)
                    if k == "submenu" and isinstance(v, JSArray):
                        v = build(v)
                    this.define(k, v)
            for k, d in (("enabled", True), ("visible", True), ("checked", False), ("type", "normal")):
                if this.get(k) is UNDEF:
                    this.define(k, d)
            method(this, "click", lambda t, *x: J.call(t.get("click"), t, t) if isinstance(
                o.get("click") if isinstance(o, JSObject) else None, JSFunction) else UNDEF)
        MI, mip = J.klass("MenuItem", item_init, self.EE_PROTO, self.EE)

        def menu_init(this, *a):
            ee_init(this)
            this.define("items", JSArray([]))

        def build(tpl=UNDEF, *a):
            m = rt.construct(M, [])
            for it in (tpl.a if isinstance(tpl, JSArray) else []):
                m.get("items").a.append(it if isinstance(it, JSObject) and it.proto is mip else
                                        rt.construct(MI, [it]))
            return m

        def by_id(this, i=UNDEF, *a):
            for it in this.get("items").a:
                if it.get("id") == i:
                    return it
                sub = it.get("submenu")
                if isinstance(sub, JSObject) and isinstance(sub.get("items"), JSArray):
                    r = by_id(sub, i)
                    if r is not None:
                        return r
            return None
        M, mp = J.klass("Menu", menu_init, self.EE_PROTO, self.EE)
        J.methods(mp, {"append": lambda this, it=UNDEF, *a: this.get("items").a.append(it),
                       "insert": lambda this, i=UNDEF, it=UNDEF, *a: this.get("items").a.insert(int(rt.to_num(i)), it),
                       "popup": lambda this, *a: UNDEF, "closePopup": lambda this, *a: UNDEF,
                       "getMenuItemById": by_id})
        for name, f in (("buildFromTemplate", build),
                        ("setApplicationMenu", lambda m=UNDEF, *a: setattr(self, "app_menu", m)),
                        ("getApplicationMenu", lambda *a: self.app_menu),
                        ("sendActionToFirstResponder", lambda *a: UNDEF)):
            hidden(M, name, func(f, name))
        self.menu_classes = (M, MI)
        return self.menu_classes

    def _make_tray(self):
        def init(this, *a):
            ee_init(this)
            this.x = [False]
            self.rt.env.log("info", "Tray: SnakeyOS no tiene bandeja del sistema; el icono no se muestra")
        C, p = J.klass("Tray", init, self.EE_PROTO, self.EE)
        noop = lambda this, *a: UNDEF                  # noqa: E731
        J.methods(p, {"setToolTip": noop, "setContextMenu": noop, "setImage": noop, "setPressedImage": noop,
                      "setTitle": noop, "getTitle": lambda this, *a: "", "displayBalloon": noop,
                      "removeBalloon": noop, "focus": noop, "popUpContextMenu": noop, "closeContextMenu": noop,
                      "setIgnoreDoubleClickEvents": noop, "getIgnoreDoubleClickEvents": lambda this, *a: False,
                      "getBounds": lambda this, *a: J.obj(x=0, y=0, width=0, height=0),
                      "destroy": lambda this, *a: this.x.__setitem__(0, True),
                      "isDestroyed": lambda this, *a: bool(this.x and this.x[0])})
        return C

    def _make_theme(self):
        rtm = self.rt
        t = new_emitter(self.env)
        src = ["system"]

        def dark(this):
            if src[0] == "dark":
                return True
            if src[0] == "light":
                return False
            return bool(rtm.ui is not None and rtm.ui.dark())
        J.getter(t, "shouldUseDarkColors", dark)
        J.getter(t, "themeSource", lambda this: src[0], lambda this, v: src.__setitem__(0, s(v)))
        for k in ("shouldUseHighContrastColors", "shouldUseInvertedColorScheme", "inForcedColorsMode",
                  "prefersReducedTransparency", "shouldUseDarkColorsForSystemIntegratedUI"):
            t.define(k, False)
        return t

    def _make_screen(self):
        rtm = self.rt
        sc = new_emitter(self.env)

        def display(*a):
            w, h = rtm.ui.screen() if rtm.ui is not None else (1024, 768)
            b = J.obj(x=0, y=0, width=w, height=h)
            return J.obj(id=1, label="SnakeyOS", bounds=b, workArea=J.obj(x=0, y=30, width=w, height=h - 90),
                         size=J.obj(width=w, height=h), workAreaSize=J.obj(width=w, height=h - 90),
                         scaleFactor=1, rotation=0, internal=True, touchSupport="unknown", monochrome=False,
                         colorDepth=24, colorSpace="srgb", depthPerComponent=8, displayFrequency=60,
                         accelerometerSupport="unknown", detected=True)
        J.methods(sc, {"getPrimaryDisplay": lambda this, *a: display(),
                       "getAllDisplays": lambda this, *a: JSArray([display()]),
                       "getDisplayNearestPoint": lambda this, *a: display(),
                       "getDisplayMatching": lambda this, *a: display(),
                       "getCursorScreenPoint": lambda this, *a: J.obj(x=0, y=0),
                       "dipToScreenPoint": lambda this, p=UNDEF, *a: p, "screenToDipPoint": lambda this, p=UNDEF, *a: p,
                       "dipToScreenRect": lambda this, w=UNDEF, r=UNDEF, *a: r,
                       "screenToDipRect": lambda this, w=UNDEF, r=UNDEF, *a: r})
        return sc

    def make_clipboard(self):
        def get():
            try:
                from desktop import clipboard
                return clipboard.get()
            except ImportError:
                return getattr(self, "_clip", "")

        def put(t):
            try:
                from desktop import clipboard
                clipboard.set(t)
            except ImportError:
                self._clip = t
        return J.module({"readText": lambda *a: get(), "writeText": lambda t=UNDEF, *a: put(s(t)),
                         "readHTML": lambda *a: get(), "writeHTML": lambda t=UNDEF, *a: put(s(t)),
                         "readRTF": lambda *a: "", "writeRTF": lambda *a: UNDEF,
                         "readBookmark": lambda *a: J.obj(title="", url=""), "writeBookmark": lambda *a: UNDEF,
                         "readFindText": lambda *a: "", "writeFindText": lambda *a: UNDEF,
                         "clear": lambda *a: put(""), "availableFormats": lambda *a: J.to_js(["text/plain"]),
                         "has": lambda f=UNDEF, *a: s(f) == "text/plain" and bool(get()),
                         "read": lambda *a: get(), "readBuffer": lambda *a: self._buffer(get().encode()),
                         "writeBuffer": lambda *a: UNDEF,
                         "write": lambda d=UNDEF, *a: put(s(opt(d, "text", ""))) if opt(d, "text", None) else UNDEF,
                         "readImage": lambda *a: self._image(None), "writeImage": lambda *a: UNDEF})

    def _buffer(self, data):
        from electron.builtins import to_buffer
        return to_buffer(self.env, data)

    def _image(self, data, path=""):
        """A nativeImage: the bytes of a picture file (SnakeyOS does not draw them here)."""
        im = J.new()
        im.x = data or b""
        J.methods(im, {"isEmpty": lambda this, *a: not this.x, "toPNG": lambda this, *a: self._buffer(this.x),
                       "toJPEG": lambda this, *a: self._buffer(this.x), "toBitmap": lambda this, *a: self._buffer(b""),
                       "getBitmap": lambda this, *a: self._buffer(b""),
                       "toDataURL": lambda this, *a: "data:image/png;base64," + _b64(this.x),
                       "getSize": lambda this, *a: J.obj(width=16 if this.x else 0, height=16 if this.x else 0),
                       "resize": lambda this, *a: this, "crop": lambda this, *a: this,
                       "setTemplateImage": lambda this, *a: UNDEF, "isTemplateImage": lambda this, *a: False,
                       "getAspectRatio": lambda this, *a: 1, "addRepresentation": lambda this, *a: UNDEF,
                       "getScaleFactors": lambda this, *a: JSArray([1]),
                       "getNativeHandle": lambda this, *a: self._buffer(b"")})
        return im

    def make_native_image(self):
        def from_path(p=UNDEF, *a):
            try:
                return self._image(asar.read(N.host_path(p)))
            except OSError:
                return self._image(None)

        def from_data_url(u=UNDEF, *a):
            import binascii
            t = s(u)
            try:
                return self._image(binascii.a2b_base64(t.split(",", 1)[1]))
            except Exception:
                return self._image(None)
        NI = J.klass("NativeImage", lambda this, *a: None)[0]
        return J.module({"createEmpty": lambda *a: self._image(None), "createFromPath": from_path,
                         "createFromDataURL": from_data_url,
                         "createFromBuffer": lambda b=UNDEF, *a: self._image(J.bytes_of(b)),
                         "createFromBitmap": lambda b=UNDEF, *a: self._image(J.bytes_of(b)),
                         "createFromNamedImage": lambda *a: self._image(None),
                         "createThumbnailFromPath": lambda p=UNDEF, *a: J.resolved(from_path(p)),
                         "NativeImage": NI})

    def _make_shortcuts(self):
        rtm = self.rt

        def register(acc=UNDEF, *a):
            rtm.env.log("info", "globalShortcut %s: SnakeyOS no tiene atajos globales" % s(acc))
            return False
        return J.module({"register": register, "registerAll": lambda *a: UNDEF, "isRegistered": lambda *a: False,
                         "unregister": lambda *a: UNDEF, "unregisterAll": lambda *a: UNDEF})

    def _make_power_monitor(self):
        pm = new_emitter(self.env)
        J.methods(pm, {"getSystemIdleState": lambda this, *a: "active", "getSystemIdleTime": lambda this, *a: 0,
                       "isOnBatteryPower": lambda this, *a: False, "getCurrentThermalState": lambda this, *a: "nominal"})
        pm.define("onBatteryPower", False)
        return pm

    def _make_psb(self):
        ids = []
        return J.module({"start": lambda *a: (ids.append(len(ids) + 1), ids[-1])[1],
                         "stop": lambda i=UNDEF, *a: UNDEF, "isStarted": lambda i=UNDEF, *a: False})

    def _make_sysprefs(self):
        sp = new_emitter(self.env)
        J.methods(sp, {"getAccentColor": lambda this, *a: "0078d4ff", "getColor": lambda this, *a: "#0078d4",
                       "isAeroGlassEnabled": lambda this, *a: True, "getMediaAccessStatus": lambda this, *a: "granted",
                       "askForMediaAccess": lambda this, *a: J.resolved(True),
                       "isHighContrastColorScheme": lambda this, *a: False,
                       "getAnimationSettings": lambda this, *a: J.obj(shouldRenderRichAnimation=False,
                                                                      scrollAnimationsEnabledBySystem=False,
                                                                      prefersReducedMotion=True),
                       "getUserDefault": lambda this, *a: UNDEF, "isDarkMode": lambda this, *a: False})
        return sp

    def _make_updater(self):
        rtm = self.rt
        up = new_emitter(self.env)
        url = [""]

        def check(this, *a):
            rtm.post(lambda: ee_emit(this, "update-not-available"))
        J.methods(up, {"setFeedURL": lambda this, o=UNDEF, *a: url.__setitem__(0, s(opt(o, "url", o))),
                       "getFeedURL": lambda this, *a: url[0], "checkForUpdates": check,
                       "quitAndInstall": lambda this, *a: UNDEF})
        return up

    def _make_net(self):
        f = self.env.builtin("_fetch").get("fetch")
        http = self.env.builtin("https")
        return J.module({"fetch": f, "request": http.get("request"), "isOnline": lambda *a: True, "online": True,
                         "resolveHost": lambda *a: J.rejected(J.error("Error", "net.resolveHost no disponible"))})


# ---- helpers ----

def _args(args):
    return J.json_text(JSArray([None if a is UNDEF else a for a in args])) or "[]"


def _arr(v):
    return list(v.a) if isinstance(v, JSArray) else []


def _origin(url):
    if url.startswith(("http:", "https:")):
        parts = url.split("/")
        return parts[0] + "//" + parts[2]
    return "file://"


def _b64(data):
    import binascii
    return binascii.b2a_base64(bytes(data)).decode().replace("\n", "")


TYPES = {".html": "text/html", ".htm": "text/html", ".js": "text/javascript", ".mjs": "text/javascript",
         ".cjs": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml",
         ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
         ".webp": "image/webp", ".ico": "image/x-icon", ".bmp": "image/bmp", ".woff": "font/woff",
         ".woff2": "font/woff2", ".ttf": "font/ttf", ".txt": "text/plain", ".wasm": "application/wasm",
         ".mp3": "audio/mpeg", ".mp4": "video/mp4", ".map": "application/json"}


def _ctype(path):
    p = path.lower()
    for ext in TYPES:
        if p.endswith(ext):
            return TYPES[ext]
    return "application/octet-stream"
