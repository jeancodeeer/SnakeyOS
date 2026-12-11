# The page side of an Electron window: what a preload script and the page
# get in their realm. require('electron') there gives ipcRenderer,
# contextBridge, webFrame...; with nodeIntegration the page itself gets
# require, process and Buffer.
#
# Messages to the main process go through the runtime's inbox (sent as JSON,
# the way Electron clones them); its answers come back through
# WebContents.queue and deliver() here, in this page's realm.
import js
from js import rt
from js.rt import UNDEF, JSObject, JSArray, JSFunction, R
from js.interp import native_fn
from electron import jsobj as J, asar, node as N
from electron.jsobj import s, func, hidden
from electron.builtins import new_emitter, ee_emit


def _args_json(args):
    return J.json_text(JSArray([None if a is UNDEF else a for a in args])) or "[]"


class Renderer:
    def __init__(self, wc, scripts):
        self.wc = wc
        self.runtime = wc.runtime
        self.scripts = scripts              # browser/script.py's Scripts: its ctx is this page's realm
        self.env = None
        self.ipc = None                     # ipcRenderer
        self.calls = {}                     # invoke() id -> its promise
        self.next_call = 1
        p = wc.prefs
        self.preload = p.get("preload")
        self.node_integration = bool(p.get("nodeIntegration"))
        self.context_isolation = p.get("contextIsolation", True) is not False
        sandbox = p.get("sandbox")
        self.sandbox = (sandbox is not False) and not self.node_integration

    def start(self):
        """In the page's realm, before its scripts: the electron module, then the preload script."""
        try:
            self.scripts.ctx.call(self._start, 30000)
        except js.Error as e:
            self._preload_error(str(e))

    def _start(self):
        info = self.runtime.info()
        info["node_integration"] = self.node_integration
        info["context_isolation"] = self.context_isolation
        self.env = N.NodeEnv(self.scripts.ctx, self.runtime.app_path, "renderer", info, self.sandbox)
        self.env.on_console = lambda level, text: self.scripts.log_line(level, text)
        self.env.on_fatal = lambda text: self.scripts.error(text)
        self.env.electron = self._electron()
        g = R.glob
        if self.node_integration:
            page_path = N.host_path(self.wc.url) if self.wc.url.startswith("file:") else self.runtime.app_path + \
                "/index.html"
            m = self.env.new_module(page_path, None)
            for name, v in (("require", m.get("require")), ("module", m), ("exports", m.get("exports")),
                            ("__filename", page_path), ("__dirname", N.dirname(page_path)),
                            ("process", self.env.process), ("global", g),
                            ("Buffer", self.env.builtin("buffer").get("Buffer")),
                            ("setImmediate", func(lambda f=UNDEF, *a: rt.callm(g, "setTimeout", f, 0, *a),
                                                  "setImmediate"))):
                hidden(g, name, v)
        if self.preload:
            path = N.host_path(self.preload)
            try:
                text = asar.read(path).decode("utf-8")
            except OSError as e:
                self._preload_error("no se pudo leer el preload %s: %s" % (path, e))
                return
            try:
                self.env.run_script_as_module(text, path)
            except rt.JSThrow as e:
                self._preload_error(J.error_text(e.value))

    def _preload_error(self, text):
        self.scripts.error("preload: " + text)
        api = self.runtime.api
        wc = self.wc
        self.runtime.post(lambda: api.preload_error(wc, self.preload or "", text))

    # ---- require('electron') in the renderer ----
    def _electron(self):
        env = self.env
        ipc = new_emitter(env)
        self.ipc = ipc
        wc = self.wc
        rtm = self.runtime

        def send(this, channel=UNDEF, *args):
            ch, data = s(channel), _args_json(args)
            rtm.post(lambda: rtm.api.ipc_message(wc, ch, data))
            return UNDEF

        def send_sync(this, channel=UNDEF, *args):
            ch, data = s(channel), _args_json(args)
            out = self.call_main(lambda: rtm.api.ipc_sync(wc, ch, data))
            return J.json_value(out) if out is not None else UNDEF

        def invoke(this, channel=UNDEF, *args):
            ch, data = s(channel), _args_json(args)
            cid = self.next_call
            self.next_call += 1
            p = J.pending()
            self.calls[cid] = p
            rtm.post(lambda: rtm.api.ipc_invoke(wc, ch, data, cid))
            return p

        def post_message(this, channel=UNDEF, msg=UNDEF, *a):
            return send(this, channel, msg)
        J.methods(ipc, {"send": send, "sendSync": send_sync, "invoke": invoke, "postMessage": post_message,
                        "sendToHost": send})

        def expose(key=UNDEF, api=UNDEF, *a):
            if not self.context_isolation and not self.wc.prefs.get("contextIsolation") is None:
                pass
            k = s(key)
            if R.glob.get(k) is not UNDEF and k in R.glob.p:
                J.throw("Error", "Cannot bind an API on top of an existing property on the window object")
            # Electron hands the page a frozen copy; functions keep working (here: the same realm)
            v = self._copy(api)
            R.glob.p[k] = rt.Slot(v, e=True, w=False, c=False)
            if k not in R.glob.ks:
                R.glob.ks.append(k)
            return UNDEF
        bridge = J.module({"exposeInMainWorld": expose,
                           "exposeInIsolatedWorld": lambda wid=UNDEF, k=UNDEF, v=UNDEF, *a: expose(k, v),
                           "executeInMainWorld": lambda o=UNDEF, *a: J.call(o.get("func"), UNDEF, *(
                               o.get("args").a if isinstance(o.get("args"), JSArray) else []))})
        zoom = [1.0]
        web_frame = J.module({
            "setZoomFactor": lambda f=UNDEF, *a: zoom.__setitem__(0, rt.to_num(f)),
            "getZoomFactor": lambda *a: zoom[0], "setZoomLevel": lambda *a: UNDEF, "getZoomLevel": lambda *a: 0,
            "setVisualZoomLevelLimits": lambda *a: J.resolved(), "setSpellCheckProvider": lambda *a: UNDEF,
            "insertCSS": lambda css=UNDEF, *a: (self.insert_css(s(css)), "css")[1],
            "removeInsertedCSS": lambda *a: UNDEF,
            "executeJavaScript": lambda code=UNDEF, *a: J.resolved(js.run_script(s(code), "webFrame", True)),
            "getResourceUsage": lambda *a: J.obj(), "clearCache": lambda *a: UNDEF,
            "routingId": 1, "frameToken": "main"})
        clip = self.runtime.api.make_clipboard()
        shell = J.module({"openExternal": lambda url=UNDEF, *a: (rtm.ui and rtm.ui.open_external(s(url)),
                                                                 J.resolved())[1]})
        web_utils = J.module({"getPathForFile": lambda f=UNDEF, *a: s(J.call(R.glob.get("String"), UNDEF, (
            f.get("path") if isinstance(f, JSObject) else "")))})
        crash = J.module({"addExtraParameter": lambda *a: UNDEF, "removeExtraParameter": lambda *a: UNDEF,
                          "getParameters": lambda *a: J.obj()})
        return J.module({"ipcRenderer": ipc, "contextBridge": bridge, "webFrame": web_frame, "clipboard": clip,
                         "shell": shell, "webUtils": web_utils, "crashReporter": crash,
                         "nativeImage": self.runtime.api.make_native_image()})

    def _copy(self, v, depth=0):
        if depth > 20 or not isinstance(v, JSObject) or isinstance(v, JSFunction) or \
                J.bytes_of(v) is not None or v.cls in ("Date", "RegExp", "Promise"):
            return v
        if isinstance(v, JSArray):
            return JSArray([self._copy(x, depth + 1) for x in v.a])
        o = J.new()
        for k in rt.own_enum_keys(v):
            o.define(k, self._copy(v.get(k), depth + 1))
        o.ext = False                       # frozen, as contextBridge's copies are
        for k in o.ks:
            sl = o.p.get(k)
            if type(sl) is rt.Slot:
                sl.w = False
                sl.c = False
            else:
                o.p[k] = rt.Slot(sl, e=True, w=False, c=False)
        return o

    def call_main(self, f):
        """Run f in the main realm now (ipcRenderer.sendSync), then come back to this page's realm."""
        out = [None]
        self.runtime.main_call(lambda: out.__setitem__(0, f()))
        self.scripts.ctx.enter()
        return out[0]

    def insert_css(self, text):
        doc = R.glob.get("document")
        if not isinstance(doc, JSObject):
            return
        st = rt.callm(doc, "createElement", "style")
        st.put("textContent", text)
        head = doc.get("head")
        parent = head if isinstance(head, JSObject) else doc.get("documentElement")
        if isinstance(parent, JSObject):
            rt.callm(parent, "appendChild", st)

    # ---- what the main process sends (in this page's realm) ----
    def deliver(self, item):
        kind = item[0]
        try:
            self.scripts.ctx.call(lambda: self._deliver(item), 5000)
        except js.Error as e:
            self.scripts.error("%s: %s" % (kind, e))
            if kind == "exec":
                rid = item[2]
                api = self.runtime.api
                text = str(e)
                self.runtime.post(lambda: api.exec_done(rid, False, text))

    def _deliver(self, item):
        kind = item[0]
        if kind == "ipc":
            _, channel, data = item
            args = J.json_value(data)
            ev = J.obj(sender=self.ipc, senderId=0, ports=JSArray([]))
            if self.ipc is not None:
                ee_emit(self.ipc, channel, ev, *(args.a if isinstance(args, JSArray) else []))
        elif kind == "reply":
            _, cid, ok, data = item
            p = self.calls.pop(cid, None)
            if p is not None:
                if ok:
                    J.resolve(p, J.json_value(data) if data is not None else UNDEF)
                else:
                    J.reject(p, J.error("Error", "Error invoking remote method: %s" % data))
        elif kind == "exec":
            _, code, rid = item
            api = self.runtime.api
            rtm = self.runtime
            try:
                v = js.run_script(code, "executeJavaScript", True)
            except rt.JSThrow as e:
                text = J.error_text(e.value)
                rtm.post(lambda: api.exec_done(rid, False, text))
                return

            def ok(val):
                try:
                    text = J.json_text(val)
                except rt.JSThrow:
                    text = None
                rtm.post(lambda: api.exec_done(rid, True, text))

            def bad(err):
                text = J.error_text(err)
                rtm.post(lambda: api.exec_done(rid, False, text))
            J.when(v, ok, bad)
        elif kind == "css":
            self.insert_css(item[1])
