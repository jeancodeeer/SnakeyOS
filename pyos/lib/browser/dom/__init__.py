# The DOM page scripts see (document, window, events, fetch, timers...),
# written in Python on top of the JavaScript engine's objects (pyos/lib/js).
#
#   w = dom.Window(host, url)     the page's window: the global object gets the DOM
#   record = w.load(html_root)    the browser's tree becomes `document`
#   w.before(el) / w.after()      around each of the page's own scripts
#   w.ready()                     DOMContentLoaded, load
#   w.tick()                      due timers and animation frames
#   w.dirty                       the tree changed since the last dump
#   root, record = w.dump(html)   the tree back to the browser (html.Node)
#   w.event(el, "click")          the user did something; False if the page cancelled it
#
# host is the browser's side (browser/script.py): the network, cookies,
# storage, layout sizes, navigation.
from browser.dom import core, events, nodes, web, window  # noqa: F401  (the order the classes are made in)
from browser.dom.window import Window  # noqa: F401
