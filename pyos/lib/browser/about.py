# about:navegador - how the browser works, made here (no HTML files on disk).

PIECES = (
    ("/lib/kernel/net.py", "Ethernet, IP, TCP, DNS: la red"),
    ("/lib/ssl.py", "TLS 1.3 para HTTPS (X25519, ChaCha20-Poly1305, certificados)"),
    ("/lib/http/client.py", "HTTP/1.1, gzip, redirecciones"),
    ("/lib/browser/html.py", "Convierte el HTML en un arbol"),
    ("/lib/browser/css.py", "Hojas de estilo, selectores, cascada"),
    ("/lib/browser/layout.py", "Coloca cada cosa: lineas, listas, tablas, flex"),
    ("/lib/js/", "El motor de JavaScript, escrito en Python: compila cada funcion a Python la primera vez que corre"),
    ("/lib/browser/dom/", "El DOM que ven los scripts (document, eventos, fetch, temporizadores, localStorage...), "
                          "en Python"),
    ("/lib/browser/script.py", "Ejecuta los scripts de la pagina y devuelve sus cambios al navegador"),
    ("/lib/imaging/", "JPEG, GIF y WebP (PNG y BMP en pygame)"),
    ("/lib/desktop/apps/browser.py", "La ventana: pestanas, barra, marcadores"),
)

LIMITS = (
    "JavaScript: ES2023 casi completo (clases, async/await, generadores, expresiones regulares, Proxy). "
    "Es lento comparado con un navegador comun: las paginas muy pesadas tardan o se detienen "
    "(cada script tiene un limite de tiempo). Se puede desactivar en Configuracion.",
    "Sin canvas, WebGL, WebSocket, Web Workers ni modulos con import.",
    "Una sola fuente (la de la tarjeta de video, 8x16), ampliada para los titulos grandes.",
    "CSS parcial: sin floats reales ni grid; flex aproximado.",
    "JPEG progresivo y SVG no se muestran.",
)


def page():
    rows = "".join("<tr><td><code>%s</code></td><td>%s</td></tr>" % p for p in PIECES)
    limits = "".join("<li>%s</li>" % t for t in LIMITS)
    return """<html><head><title>Como funciona el navegador</title>
<style>body{margin:24px;max-width:760px} code{background:#eef} h2{color:#234}</style></head>
<body>
<h1>El navegador de SnakeyOS</h1>
<p>Todo esta escrito en Python y corre dentro de PyKernel, sin otro sistema operativo debajo.
Ejecuta el JavaScript de las paginas con un motor propio, tambien en Python.</p>
<h2>Las piezas</h2>
<table border="1"><tr><th>Archivo</th><th>Que hace</th></tr>%s</table>
<h2>Limites</h2>
<ul>%s</ul>
<p><a href="about:home">Volver al inicio</a></p>
</body></html>""" % (rows, limits)
