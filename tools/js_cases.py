"""JavaScript test cases, kept as Python strings (SnakeyOS has no code files in other languages):

ENGINE     scripts for the engine alone (pyos/lib/js), with the output print() must give
DOM_PAGE   a page whose script checks the browser's DOM (pyos/lib/browser/dom) and logs "ok ..." or "FAIL ..."

Run on the host's Python (fast, no QEMU):

    python3 tools/js_cases.py            all of them
    python3 tools/js_cases.py -v         also every DOM check that passed

tools/test_js.py runs the same cases inside SnakeyOS.
"""
import os
import sys
import time

ENGINE = [
    ("basics", r'''print(1 + 2, "a" + 1, 7 / 2, 2 ** 10, -7 % 3, 0.1 + 0.2, 1e21, 1 / 3, [1, 2, 3].map(x => x * 2).join());
let o = { a: 1, b: [1, 2, { c: 3 }], get d() { return this.a + 1; } };
print(JSON.stringify(o), o.d, Object.keys(o));
class A { constructor(x) { this.x = x; } get dbl() { return this.x * 2; } static make() { return new this(5); } toString() { return "A" + this.x; } }
class B extends A { constructor() { super(10); this.y = 1; } get dbl() { return super.dbl + 1; } }
print(new B().dbl, A.make().dbl, String(new A(3)), new B() instanceof A);
function* gen() { let i = 0; while (i < 3) yield i++; return 9; }
print([...gen()], Array.from(gen(), x => x * 10));
const fs = []; for (let i = 0; i < 3; i++) fs.push(() => i); print(fs.map(f => f()));
let { a, b: [, second, { c }], ...rest } = o; print(a, second, c, JSON.stringify(rest));
print("x-y-z".split("-"), "Hello World".replace(/o/g, "0"), /(\d+)-(\d+)/.exec("tel 12-34")[2], "abc".padStart(5, "*"));
print([3, 1, 2].sort(), [10, 9, 1].sort((a, b) => a - b), typeof null, typeof undefined, typeof (() => 1));
label: for (let i = 0; i < 3; i++) { for (let j = 0; j < 3; j++) { if (j == 1) continue label; if (i == 2) break label; print("ij", i, j); } }
switch (3) { case 1: print("one"); case 3: print("three"); case 4: print("four"); break; default: print("d"); }
try { null.x; } catch (e) { print(e instanceof TypeError, e.message); }
(async () => { const v = await new Promise(r => r(5)); print("async", v); })().catch(e => print("err", e.message));
Promise.resolve(1).then(v => print("then", v));
print(new Map([[1, "a"], ["1", "b"]]).size, [...new Set([1, 1, 2, NaN, NaN])].length);
print(parseInt("0x1f"), parseFloat("3.5e2px"), (255).toString(16), (3.14159).toFixed(2), Number("12px"));
print(`t ${1 + 1} x`, String.raw`a\nb`, [1, [2, [3]]].flat(Infinity).length);
var x = 10; { let x = 20; print(x); } print(x);
print(new Date(0).toISOString(), Math.max(1, 5, 3), Math.round(2.5), Math.round(-2.5));
print(Object.entries({x: 1, y: 2}).map(([k, v]) => k + v).join(), "abc".at(-1), [1,2,3].includes(2));
const sym = Symbol("s"); const so = {[sym]: 1, n: 2}; print(so[sym], Object.keys(so).length, sym.toString());
print([..."héllo"].length, "ABC".toLowerCase(), "a,b,,c".split(","), encodeURIComponent("a b&c"));
let n = 0; do { n++; if (n == 2) continue; } while (n < 5); print(n);
print(((a, b = 2, ...r) => a + b + r.length)(1, undefined, 3, 4));
print(Array.isArray([]), [1,2,3].indexOf(2), [1,2,3].reduce((a, b) => a + b), "x".repeat(3));
print(0 || "d", null ?? "n", 1 && 2, undefined?.x, ({a:{b:1}}).a?.b);
''', r'''3 a1 3.5 1024 -1 0.30000000000000004 1e+21 0.3333333333333333 2,4,6
{"a":1,"b":[1,2,{"c":3}],"d":2} 2 ["a","b","d"]
21 10 A3 true
[0,1,2] [0,10,20]
[0,1,2]
1 2 3 {"d":2}
["x","y","z"] Hell0 W0rld 34 **abc
[1,2,3] [1,9,10] object undefined function
ij 0 0
ij 1 0
three
four
true Cannot read properties of null (reading 'x')
2 3
31 350 ff 3.14 NaN
t 2 x a\nb 3
20
10
1970-01-01T00:00:00.000Z 5 3 -2
x1,y2 c true
1 1 Symbol(s)
5 abc ["a","b","","c"] a%20b%26c
5
5
true 1 6 xxx
d n 2 undefined 1
async 5
then 1
'''),
    ("more", r'''var later = [];
// regular expressions
print("2024-01-15".match(/(\d{4})-(\d{2})-(\d{2})/).slice(1).join("|"));
print("a1b22c333".replace(/\d+/g, m => "<" + m.length + ">"), "aaa".replace(/a/y, "b"));
print(/^[\w.+-]+@[\w-]+\.[a-z]{2,}$/i.test("Foo.Bar@Example.COM"), /colou?r/.test("color"));
const re = /(?<y>\d{4})\/(?<m>\d\d)/; const mm = "on 2023/07".match(re); print(mm.groups.y, mm.groups.m, mm.index);
print("x  y\tz".split(/\s+/), "a,b;c".split(/[,;]/), "abc".split(""), "a1b2".split(/(\d)/));
print([..."a1b2c3".matchAll(/[a-z](\d)/g)].map(m => m[1]).join(), "aBc".replace(/b/i, "$&$&"));
print(/(a+)+b/.test("aaaaaaaaaaaaaaaaab"), /^(?!foo).*$/.test("bar"), /(?<=\$)\d+/.exec("cost $42")[0]);
print("The Quick fox".replace(/(\w+) (\w+)/, "$2 $1"), /\bfox\b/.test("a fox!"), "tést".match(/\w+/)[0]);
print(/(\w)\1/.test("hello"), "x".padEnd(3, "ab"), /[^\]]+/.exec("ab]c")[0], /a{2,3}/.exec("caaaab")[0]);
// JSON
const j = JSON.parse('{"b":2,"a":[1,{"c":null}],"s":"\\u00e9\\n","n":-1.5e3}');
print(JSON.stringify(j), JSON.stringify(j, null, 2).split("\n").length, JSON.stringify({d: new Date(0), u: undefined, f() {}}));
print(JSON.stringify(" <"), JSON.stringify([undefined, NaN]), JSON.parse("[1,2]", (k, v) => typeof v === "number" ? v * 10 : v));
try { JSON.parse("{bad}"); } catch (e) { print(e.name); }
// classes: private, static, accessors, inheritance from builtins
class Counter { #n = 0; static instances = 0; constructor() { Counter.instances++; } inc() { return ++this.#n; } get value() { return this.#n; } static create() { return new Counter(); } }
const cc = Counter.create(); cc.inc(); cc.inc(); print(cc.value, Counter.instances, Object.keys(cc).length);
class MyErr extends Error { constructor(m) { super(m); this.name = "MyErr"; } }
try { throw new MyErr("boom"); } catch (e) { print(e instanceof MyErr, e instanceof Error, e.message, String(e)); }
class List extends Array { sum() { return this.reduce((a, b) => a + b, 0); } }
const L = new List(); L.push(1, 2, 3); print(L.sum(), L.length, Array.isArray(L));
class P { static #secret = 7; static reveal() { return P.#secret; } } print(P.reveal());
// iterators and generators
const it = { from: 1, to: 4, [Symbol.iterator]() { let c = this.from, t = this.to; return { next: () => c <= t ? { value: c++, done: false } : { value: undefined, done: true } }; } };
print([...it], Math.max(...it));
function* g2() { try { const x = yield 1; print("got", x); yield x * 2; } finally { print("cleanup"); } }
const gi = g2(); print(gi.next().value, gi.next(21).value, JSON.stringify(gi.return(5)));
function* inner() { yield 'a'; yield 'b'; return 'r'; } function* outer() { const r = yield* inner(); yield r; }
print([...outer()].join());
for (const [k, v] of new Map([["x", 1], ["y", 2]])) print(k, v);
// closures, this, call/apply/bind
function mk() { let n = 0; return { add: d => (n += d), get: () => n }; } const m1 = mk(); m1.add(5); m1.add(2); print(m1.get());
const obj = { name: "o", hi(greet) { return greet + " " + this.name; } };
print(obj.hi.call({ name: "c" }, "hey"), obj.hi.apply({ name: "a" }, ["yo"]), obj.hi.bind({ name: "b" })("hi"));
function Old(x) { this.x = x; } Old.prototype.get = function () { return this.x; }; print(new Old(3).get(), typeof Old.prototype);
// getters/setters, defineProperty, freeze
const acc = { _v: 1, get v() { return this._v; }, set v(x) { this._v = x * 2; } }; acc.v = 5; print(acc.v);
const dp = {}; Object.defineProperty(dp, "k", { value: 1, enumerable: false }); dp.k = 2; print(dp.k, Object.keys(dp).length, JSON.stringify(Object.getOwnPropertyDescriptor(dp, "k")));
const fr = Object.freeze({ a: 1 }); fr.a = 2; print(fr.a, Object.isFrozen(fr));
// Proxy and Reflect
const px = new Proxy({}, { get: (t, k) => k === "magic" ? 42 : Reflect.get(t, k), has: () => true });
print(px.magic, px.other, "anything" in px, Reflect.ownKeys({ a: 1, [Symbol.iterator]: 0 }).length);
// async ordering
const order = [];
setTimeoutLike(() => order.push("t"));
Promise.resolve().then(() => order.push("p1")).then(() => order.push("p2"));
(async () => { order.push("a1"); await null; order.push("a2"); })();
order.push("sync");
function setTimeoutLike(f) { later.push(f); }
Promise.all([1, Promise.resolve(2), new Promise(r => r(3))]).then(v => print("all", v.join()));
Promise.allSettled([Promise.reject(new Error("x")), 1]).then(r => print(r.map(x => x.status).join()));
Promise.race([new Promise(() => {}), Promise.resolve("fast")]).then(v => print("race", v));
(async function () { try { await Promise.reject(new TypeError("no")); } catch (e) { print("caught", e.message); } })();
Promise.resolve().then(() => print("order", order.join()));
// misc
print(typeof Symbol(), [1, 2, 3].at(-1), Object.fromEntries([["a", 1]]).a, structuredCloneLike({ a: [1] }));
function structuredCloneLike(v) { return JSON.parse(JSON.stringify(v)).a.length; }
print([0, -0, NaN].map(x => Object.is(x, -0)), 1 / -0, (-0).toString(), [1, 10, 2].sort().join());
print(new Date(Date.UTC(2020, 1, 29, 12)).toISOString(), new Date("2021-03-04T05:06:07Z").getTime());
print(new Uint8Array([1, 2, 300]).join(), new Int16Array(new Uint8Array([255, 255]).buffer)[0], new Float32Array([0.5])[0]);
const tag = (s, ...v) => s.raw.join("|") + v.join(","); print(tag`a${1}b${2}c`);
print(String(null), String([1, [2, 3]]), String({}), `${[]}`, [] + {}, 1 + "2" - 1, "3" * "4", true + 1);
print(0.1 * 3, 1e-7, (25).toString(36), Number.MAX_SAFE_INTEGER + 2, 2 ** 53 + 1);
print([1, 2, 3, 4].findLast(x => x % 2), Object.groupBy([1, 2, 3], x => x % 2 ? "odd" : "even").odd.join());
var hoisted = typeof laterFn; function laterFn() {} print(hoisted, typeof notDefinedAnywhere);
let s2 = 0; for (const k in { a: 1, b: 2, c: 3 }) s2 += k.length; print(s2);
outerLoop: while (true) { do { break outerLoop; } while (false); }
print("done");
''', r'''2024|01|15
a<1>b<2>c<3> baa
true true
2023 07 3
["x","y","z"] ["a","b","c"] ["a","b","c"] ["a","1","b","2",""]
1,2,3 aBBc
true true 42
Quick The fox true t
true xab ab aaa
{"b":2,"a":[1,{"c":null}],"s":"é\n","n":-1500} 11 {"d":"1970-01-01T00:00:00.000Z"}
" <" [null,null] [10,20]
SyntaxError
2 1 0
true true boom MyErr: boom
6 3 true
7
[1,2,3,4] 4
got 21
cleanup
1 42 {"value":5,"done":true}
a,b,r
x 1
y 2
7
hey c yo a hi b
3 object
10
1 0 {"value":1,"writable":false,"enumerable":false,"configurable":false}
1 true
42 undefined true 2
symbol 3 1 1
[false,true,false] -Infinity 0 1,10,2
2020-02-29T12:00:00.000Z 1614834367000
1,2,44 -1 0.5
a|b|c1,2
null 1,2,3 [object Object]  [object Object] 11 12 2
0.30000000000000004 1e-7 p 9007199254740992 9007199254740992
3 1,3
function undefined
3
done
caught no
order a1,sync,p1,a2
all 1,2,3
rejected,fulfilled
race fast
'''),
    ("numbers", r'''// numbers <-> text, exactly (MicroPython's own float() and formatting round wrongly)
let bad = 0;
for (let i = 0; i < 3000; i++) { const x = i / 3; const t = String(x); if (Number(t) !== x || parseFloat(t) !== x) bad++; }
const js = JSON.parse("[" + Array.from({ length: 300 }, (_, i) => String(i / 3)).join(",") + "]");
print("round trip", bad, js.filter((x, i) => x !== i / 3).length);
print(0.1 + 0.2, 5e-324, 1.7976931348623157e308, 1e21, 1e-7, 123e-20, -0, 1 / -0, Object.is(-0, Number("-0")));
print(String(-0), (-0).toFixed(1), JSON.stringify(-0), [-0] + "", Object.is(JSON.parse("-0.0"), -0));
print(Number.MAX_VALUE === 1.7976931348623157e308, Number.MIN_VALUE === 5e-324, 5e-324 / 2, 2.4703282292062328e-324);
print(2.3333333333333335 === 7 / 3, Number("2.3333333333333335") === 7 / 3, parseFloat("2.3333333333333335e0x") === 7 / 3, JSON.parse("[2.3333333333333335]")[0] === 7 / 3);
print(9007199254740993, 2 ** 53 + 2, 123456789012345680000, 1e21 + 1, 0.000001, 1e-7, 4.35, 1.5e300 * -1);
print((1.005).toFixed(2), (1.45).toFixed(1), (-1.5).toFixed(0), (0.5).toFixed(0), (2.5).toFixed(0), (1e21).toFixed(2), (-0.0000001).toFixed(2));
print((123.456).toPrecision(4), (0.000001234).toPrecision(2), (123456).toPrecision(2), (25).toExponential(0), (123.456).toExponential(), (0).toExponential(2));
print(Number("  .5e1 "), Number("5."), Number("1e"), Number("+-1"), Number("1_0"), Number("0x1F"), Number("-0x1"), Number("1e-400"), Number("-1e400"));
print(1 / Math.round(-0.4), 1 / Math.trunc(-0.5), 1 / Math.ceil(-0.5), 1 / Math.max(-0, 0), 1 / Math.min(0, -0), 1 / Math.atan2(-0, 1), Math.atan2(-0, -1), 1 / (0 / -5), 1 / (-4 % 2));
''', r'''round trip 0 0
0.30000000000000004 5e-324 1.7976931348623157e+308 1e+21 1e-7 1.23e-18 0 -Infinity true
0 0.0 0 0 true
true true 0 5e-324
true true true true
9007199254740992 9007199254740994 123456789012345680000 1e+21 0.000001 1e-7 4.35 -1.5e+300
1.00 1.4 -2 1 3 1e+21 -0.00
123.5 0.0000012 1.2e+5 3e+1 1.23456e+2 0.00e+0
5 5 NaN NaN NaN 31 NaN 0 -Infinity
-Infinity -Infinity -Infinity Infinity -Infinity -Infinity -3.141592653589793 -Infinity -Infinity
'''),
    ("deep", r'''// long and deeply nested code and data: long chains work, too much nesting is an error, never a crash
const terms = n => Array.from({ length: n }, (_, i) => String(i + 1));
print(eval(terms(3000).join("+")), eval("'a'" + "+'b'".repeat(2000)).length, eval(terms(2000).join("-")));
print(eval(terms(500).join("&&")), eval("0" + "||0".repeat(500) + "||7"), eval("null" + "??null".repeat(500) + "??8"));
print(eval("1" + "&&1".repeat(300) + "&&0&&x.y"), eval("[1].concat([2])" + ".concat([3])".repeat(400) + ".length"));
var o = { n: 0, f() { this.n++; return this; } };
print(eval("o" + ".f()".repeat(800) + ".n"), eval("(" + "[[".repeat(5) + "7" + "]]".repeat(5) + ")" + "[0]".repeat(10)));
var X, r; function pick(x) { X = x; return eval(Array.from({ length: 300 }, (_, i) => "if (X === " + i + ") r = " + (i * 2) + ";").join(" else ") + " else r = -1; r"); }
print(pick(0), pick(64), pick(65), pick(200), pick(299), pick(300));
let ifs = 0; for (const x of [1, 100, 250]) { if (x < 0) ifs = -1; else if (x < 50) ifs += 1; else if (x < 200) ifs += 10; else ifs += 100; } print(ifs);
for (const src of ["(".repeat(5000) + "1" + ")".repeat(5000), "[".repeat(5000) + "]".repeat(5000), "-".repeat(5000) + "1",
                   "{".repeat(5000) + "}".repeat(5000), "x = ".repeat(3000) + "1", "1" + "**1".repeat(3000), "f(".repeat(3000) + ")".repeat(3000),
                   "(function(){ return ".repeat(500) + "1" + "})()".repeat(500), "0?0:".repeat(3000) + "1"]) {
  try { eval(src); print("no error"); } catch (e) { print(e.name, /anidaci/.test(e.message)); }
}
const deep = JSON.parse("[".repeat(3000) + "]".repeat(3000));
let d = 0; for (let a = deep; a.length; a = a[0]) d++; print("JSON.parse", d);
try { JSON.stringify(deep); print("no error"); } catch (e) { print(e.name); }
const mid = JSON.parse("[".repeat(40) + "1" + "]".repeat(40)); print(JSON.stringify(mid).length, JSON.stringify(JSON.parse(JSON.stringify({ a: { b: { c: [1, { d: 2 }] } } }))));
function down(n) { return n ? down(n - 1) + 1 : 0; }
try { down(1e6); } catch (e) { print(e.name, e.message); } print(down(50));
''', r'''4501500 2001 -2000998
500 7 8
0 402
800 7
0 128 130 400 598 -1
111
SyntaxError true
SyntaxError true
SyntaxError true
SyntaxError true
SyntaxError true
SyntaxError true
SyntaxError true
SyntaxError true
SyntaxError true
JSON.parse 2999
RangeError
81 {"a":{"b":{"c":[1,{"d":2}]}}}
RangeError Maximum call stack size exceeded
50
'''),
    ("eval", r'''// eval: completion values, and direct eval sees (and changes) its caller's names
print(eval("1; try { 2 } catch (e) { 3 }"), eval("try { throw 1 } catch (e) { 4 }"), eval("try { 5 } finally { 6 }"));
print(eval("7; if (true) { 8 } else { 9 }"), eval("7; if (false) { 8 }"), eval("var i = 0; while (i < 3) { i++; }"));
print(eval("1; for (var j = 0; j < 2; j++) {}"), eval("{ 10; { 11 } }"), eval("switch (2) { case 1: 'a'; case 2: 'b'; case 3: 'c'; break; default: 'd' }"));
print(eval("12; var q = 1;"), eval("13; function ff() {}"), eval("do { 14; } while (false)"), eval("x: { 15; break x; }"));
print(eval("var k = 0; while (true) { k++; if (k > 2) break; }"), eval("while (true) { 16; break; }"), eval("for (var p in {a: 1}) p"));
function f(a) {
  var x = 1; let y = 2; const z = 3;
  eval("x = x + 10; y = y + 20; a = a + 100");
  var r = eval("x + y + z + a");
  eval("var w = 42");
  var g = function () { return w + x; };
  try { eval("z = 5"); } catch (e) { print(e.name); }
  return [x, y, z, a, r, w, g(), typeof w, eval("arguments.length"), eval("this === globalThis")];
}
print(f(5).join());
function s(a) { "use strict"; eval("var v = 1"); return typeof v + eval("var v2 = a; v2"); }
print(s(7));
function closure() { var n = 0; return function () { return eval("++n"); }; }
var c = closure(); c(); print(c());
function blk() { let r = []; for (let i = 0; i < 3; i++) { let k = i * 2; r.push(eval("k + i")); } return r; }
print(blk().join());
eval("var gv = 99"); print(typeof gv, gv);
{ let bl = 5; print(eval("bl * 2")); }
function fd() { eval("function inner() { return 'inner' + typeof inner; }"); return inner(); }
print(fd(), typeof inner);
function lt() { eval("let hidden = 1"); return typeof hidden; }
print(lt());
function del() { eval("var dv = 1"); var r1 = delete dv; return r1 + " " + typeof dv; }
print(del());
var obj = { m() { return eval("this === obj"); } }; print(obj.m());
function nested() { var a = 1; return eval("eval('a + 1')"); }
print(nested());
function nested2() { eval("eval('var deep = 3')"); return deep; }
print(nested2());
function withy() { var o = { wx: 1 }; with (o) { eval("wx = 2"); } return o.wx; }
print(withy());
function arr() { var t = 10; return (() => eval("t + 1"))(); }
print(arr());
function upd() { var u = 1; eval("u++; u += 5; u ||= 0"); return u; }
print(upd());
function shadow() { var x = 'outer'; { let x = 'inner'; return eval("x"); } }
print(shadow());
function evalvar() { eval("var ev = 1"); ev++; ev += 1; return [ev, typeof ev, (function () { return ev; })()]; }
print(evalvar().join());
print(typeof ev);
var wo = { wa: 1, wf() { return this === wo; } }; with (wo) { wa += 2; wa++; var wv = typeof wa; wa ||= 9; print(wa, wv, wf(), delete wa, typeof wa); }
function ws() { var o = { p: 1 }; with (o) { var p = 5; var [p2] = [6]; } return [o.p, p, p2]; }
print(ws().join());
''', r'''2 4 5
8 undefined 2
undefined 11 c
12 13 14 15
undefined 16 a
TypeError
11,22,3,105,141,42,53,number,1,true
undefined7
2
0,3,6
number 99
10
innerfunction undefined
undefined
true undefined
true
2
3
2
11
7
inner
3,number,3
undefined
4 number true true undefined
5,,6
'''),
]

# Realms: each js.Context has its own global object and built-ins. Python source (the guest runs it too):
# realm_checks() -> ([(name, ok, detail)], {"realm_ms": ..., "switch_ms": ...})
REALM = r'''
def realm_checks():
    import js, time
    from js import realm
    try:
        ms = time.ticks_ms
    except AttributeError:
        ms = lambda: int(time.time() * 1000)
    out = []

    def ck(name, got, want):
        out.append((name, got == want, "%r, want %r" % (got, want)))
    a = js.Context(None)
    b = js.Context(None)
    a.eval("var shared = 'A'; let lexA = 1; globalThis.fetch = function () { return 'mine' };"
           "Array.prototype.foo = function () { return 'A' }; Object.prototype.bar = 1;"
           "String.prototype.trim = function () { return 'hacked' }; Math.max = () => -1;"
           "JSON.stringify = () => 'x'; Array.prototype.map.tag = 7; Array.prototype.push(5);"
           "Object.setPrototypeOf(Math, null); Object.freeze(Number.prototype); var later = [];"
           "Promise.resolve().then(() => later.push('job'))")
    b.eval("var shared = 'B'")
    ck("realm: globals are the page's own", (a.eval("shared"), b.eval("shared")), ("A", "B"))
    ck("realm: let/const are the page's own", b.eval("typeof lexA"), "undefined")
    ck("realm: a replaced global stays in its page", (a.eval("typeof fetch"), b.eval("typeof fetch")),
       ("function", "undefined"))
    ck("realm: Array.prototype additions do not leak", b.eval("[].foo === undefined && !('foo' in Array.prototype)"), True)
    ck("realm: Object.prototype additions do not leak", b.eval("({}).bar"), None)
    ck("realm: replaced methods do not leak", b.eval("' x '.trim() + Math.max(1, 2) + JSON.stringify([1])"), "x2[1]")
    ck("realm: built-in functions' own properties", b.eval("Array.prototype.map.tag"), None)
    ck("realm: Array.prototype's elements", b.eval("Array.prototype.length"), 0)
    ck("realm: prototypes and frozen built-ins", b.eval("typeof Math.hasOwnProperty + Object.isFrozen(Number.prototype)"),
       "functionfalse")
    ck("realm: the other page keeps its changes", a.eval("[].foo() + ({}).bar + ' x '.trim() + Math.max(1, 2) + "
                                                        "Array.prototype.length + Object.isFrozen(Number.prototype)"),
       "A1hacked-11true")
    c = js.Context(None)
    ck("realm: a new page starts clean", c.eval("typeof shared + typeof [].foo + JSON.stringify({a: 1})"),
       'undefinedundefined{"a":1}')
    a.run_jobs()
    ck("realm: promise jobs survive another page's start", a.eval("later.join()"), "job")
    ck("realm: a closed page is gone", (c.close(), b.eval("shared"))[1], "B")
    a.close()
    b.close()
    n = 20
    t = ms()
    for _ in range(n):
        js.Context(None).close()
    made = (ms() - t) / n
    x = js.Context(None)
    y = js.Context(None)
    t = ms()
    for _ in range(n):
        x.eval("1")
        y.eval("1")
    switch = (ms() - t) / (2 * n)
    x.close()
    y.close()
    return out, {"realm_ms": made, "switch_ms": switch, "builtins": realm.count()}
'''

DOM_PAGE = r'''<!doctype html><html><head><title>DOM</title></head><body>
<div id="a" class="x y" data-foo-bar="1" style="color: red; margin-top: 4px"><p class="p1">uno</p><p class="p2">dos <b>tres</b></p><span>s</span></div>
<ul id="l"><li>1</li><li class="odd">2</li><li>3</li><li>4</li></ul>
<form id="f" action="/enviar"><input name="q" value="hola"><input type="checkbox" name="c" checked><input type="checkbox" name="d"><select name="s"><option value="1">uno</option><option value="2" selected>dos</option></select><textarea name="t">texto</textarea><button id="b">Ir</button></form>
<template id="tpl"><i>t</i></template>
<x-early n="1"></x-early>
<script>
const T = { n: 0, fail: 0 };
function check(name, got, want) {
  T.n++;
  const g = String(got), w = String(want);
  if (g === w) console.log("ok " + name);
  else { T.fail++; console.log("FAIL " + name + " | got: " + g + " | want: " + w); }
}
function attempt(name, f) { try { f(); } catch (e) { T.n++; T.fail++; console.log("FAIL " + name + " threw " + e + " " + (e && e.stack)); } }
const $ = s => document.querySelector(s);
check("readyState while loading", document.readyState, "loading");
check("currentScript", document.currentScript && document.currentScript.tagName, "SCRIPT");
attempt("selectors", () => {
  check("qs descendant", $("#a > p.p2 b").textContent, "tres");
  check("nth-child(odd)", document.querySelectorAll("li:nth-child(odd)").length, 2);
  check("last-child", document.querySelectorAll("#l li:last-child")[0].textContent, "4");
  check("matches attrs", a.matches("div.x.y[data-foo-bar='1']"), true);
  check("not()", document.querySelectorAll("li:not(.odd)").length, 3);
  check("sibling +", $(".p1 + p").className, "p2");
  check("sibling ~", $(".p1 ~ span").textContent, "s");
  check("attr ^= and comma", document.querySelectorAll("[class^=p], ul").length, 3);
  check("has()", document.querySelectorAll("div:has(b)").length, 1);
  check("closest", $("b").closest("div").id, "a");
  check("getElementsByClassName", document.getElementsByClassName("odd")[0].textContent, "2");
  check("getElementsByTagName", document.getElementsByTagName("LI").length, 4);
  check("body children", document.body.children[0].id, "a");
  let bad = "no"; try { document.querySelector("a[["); } catch (e) { bad = e.name; } check("bad selector", bad, "SyntaxError");
});
attempt("deep DOM", () => {
  // 3000 nested elements made by a script: no crash; text, HTML and queries still work
  const top = document.createElement("div"); let cur = top;
  for (let i = 0; i < 3000; i++) { const c = document.createElement("div"); cur.appendChild(c); cur = c; }
  cur.textContent = "fondo";
  check("deep: textContent", top.textContent, "fondo");
  check("deep: innerHTML", top.innerHTML.length, 3000 * 11 + 5);
  check("deep: querySelectorAll", top.querySelectorAll("div").length, 3000);
  let r = "ok"; try { top.cloneNode(true); } catch (e) { r = e.name; } check("deep: cloneNode copies or says RangeError", r === "ok" || r === "RangeError", true);
  document.body.appendChild(top); document.body.removeChild(top);
});
attempt("classList", () => {
  a.classList.add("z"); a.classList.remove("x"); a.classList.toggle("y");
  check("className", a.className, "z");
  check("contains", a.classList.contains("z") + "," + a.classList.length, "true,1");
  check("toggle force", a.classList.toggle("w", true) + " " + a.className, "true z w");
  check("iterate", [...a.classList].join("|"), "z|w");
  a.className = "x y";
});
attempt("style", () => {
  check("style read", a.style.color + " " + a.style.marginTop, "red 4px");
  a.style.backgroundColor = "blue"; a.style.color = "";
  check("cssText", a.style.cssText, "margin-top: 4px; background-color: blue");
  a.style.setProperty("--k", "1");
  check("custom prop", a.style.getPropertyValue("--k"), "1");
  check("in style", "transition" in a.style, true);
});
attempt("dataset", () => {
  check("dataset read", a.dataset.fooBar, "1");
  a.dataset.otherThing = "x";
  check("dataset write", a.getAttribute("data-other-thing"), "x");
  check("dataset keys", Object.keys(a.dataset).sort().join(), "fooBar,otherThing");
  delete a.dataset.otherThing;
  check("dataset delete", a.hasAttribute("data-other-thing"), false);
});
attempt("html", () => {
  check("innerHTML", $(".p2").innerHTML, "dos <b>tres</b>");
  const sp = $("#a span"); sp.innerHTML = "<em>e</em> &amp; f";
  check("set innerHTML", sp.firstChild.tagName + "|" + sp.textContent + "|" + sp.childNodes.length, "EM|e & f|2");
  check("outerHTML", $(".odd").outerHTML, '<li class="odd">2</li>');
  l.insertAdjacentHTML("beforeend", "<li>5</li>");
  check("insertAdjacentHTML", l.children.length + l.lastElementChild.textContent, "55");
  l.lastElementChild.remove();
  const d = document.createElement("div"); d.innerHTML = "<b>x</b>"; d.textContent = "y";
  check("textContent replaces", d.innerHTML, "y");
  d.innerHTML = "a<br>b"; check("void element", d.innerHTML, "a<br>b");
  check("escaping", (d.textContent = "<&>", d.innerHTML), "&lt;&amp;&gt;");
});
attempt("tree", () => {
  const u = document.createElement("ul");
  const li = t => { const x = document.createElement("li"); x.textContent = t; return x; };
  const two = li("2"); u.appendChild(li("1")); u.appendChild(two); u.insertBefore(li("1.5"), two);
  u.replaceChild(li("dos"), two); u.prepend("0"); u.append(li("3"), "fin");
  check("tree ops", u.textContent, "011.5dos3fin");
  check("removeChild", u.removeChild(u.firstChild).nodeType, 3);
  const f = document.createDocumentFragment(); f.append(li("x"), li("y")); u.appendChild(f);
  check("fragment moved", f.childNodes.length + "|" + u.children.length, "0|6");
  const m = u.children[1]; m.before("<"); m.after(">"); m.replaceWith(li("M"));
  check("before/after/replaceWith", u.textContent, "1<M>dos3finxy");
  check("contains", document.body.contains(a) + "," + a.contains(document.body), "true,false");
  check("compareDocumentPosition", a.compareDocumentPosition(l) & 4, 4);
  check("isConnected", a.isConnected + "," + u.isConnected, "true,false");
  check("parentElement", a.parentElement === document.body, true);
  check("siblings", a.nextElementSibling.id + "," + l.previousElementSibling.id, "l,a");
  const c = a.cloneNode(true);
  check("cloneNode", c.querySelectorAll("p").length + "," + a.cloneNode(false).childNodes.length, "2,0");
  const t = document.createTextNode("abcdef"); u.appendChild(t); const t2 = t.splitText(2);
  check("splitText", t.data + "|" + t2.data + "|" + (t.nextSibling === t2), "ab|cdef|true");
  check("instanceof", [a instanceof HTMLDivElement, a instanceof HTMLElement, a instanceof Node,
    document instanceof Document, new Text("x") instanceof CharacterData, l instanceof EventTarget].join(), "true,true,true,true,true,true");
  check("nodeName", [a.nodeName, t.nodeName, document.nodeName, f.nodeName].join(), "DIV,#text,#document,#document-fragment");
  check("attributes", a.attributes.length + "," + a.attributes.getNamedItem("id").value, "4,a");
  check("getAttributeNames", a.getAttributeNames().sort().join(), "class,data-foo-bar,id,style");
  check("childNodes live", (() => { const k = l.childNodes; const n = k.length; l.appendChild(li("9")); const r = k.length - n; l.lastChild.remove(); return r; })(), 1);
  let n = 0; for (const p of document.querySelectorAll("p")) n++; document.querySelectorAll("li").forEach(() => n++);
  check("NodeList iterate", n + "," + document.querySelectorAll("li").item(1).textContent, "6,2");
  check("id globals", l === document.getElementById("l") && typeof a, "object");
  const w = document.createTreeWalker(l, NodeFilter.SHOW_ELEMENT); let k = 0; while (w.nextNode()) k++;
  check("TreeWalker", k, 4);
});
attempt("events", () => {
  const order = [];
  const p = $(".p1");
  document.addEventListener("ev", () => order.push("doc-capture"), true);
  a.addEventListener("ev", e => order.push("a:" + e.eventPhase));
  p.addEventListener("ev", e => order.push("p:" + e.eventPhase + ":" + (e.target === p)));
  window.addEventListener("ev", () => order.push("window"));
  p.dispatchEvent(new Event("ev", { bubbles: true }));
  check("capture and bubbling", order.join(), "doc-capture,p:2:true,a:3,window");
  order.length = 0;
  const stop = e => { order.push("stop"); e.stopPropagation(); };
  p.addEventListener("ev", stop);
  p.dispatchEvent(new Event("ev", { bubbles: true }));
  check("stopPropagation", order.join(), "doc-capture,p:2:true,stop");
  p.removeEventListener("ev", stop);
  let once = 0; a.addEventListener("o", () => once++, { once: true });
  a.dispatchEvent(new Event("o")); a.dispatchEvent(new Event("o"));
  check("once", once, 1);
  let detail; a.addEventListener("c", e => { detail = e.detail.n; e.preventDefault(); });
  const r = a.dispatchEvent(new CustomEvent("c", { detail: { n: 5 }, cancelable: true }));
  check("CustomEvent detail, preventDefault", detail + "," + r, "5,false");
  b.onclick = () => false;
  check("onclick false cancels", b.dispatchEvent(new MouseEvent("click", { cancelable: true, bubbles: true })), false);
  let clicked = 0; b.onclick = null; b.addEventListener("click", () => clicked++); b.click();
  check("click()", clicked, 1);
  const hd = { handleEvent(e) { this.got = e.type; } }; a.addEventListener("h", hd); a.dispatchEvent(new Event("h"));
  check("handleEvent object", hd.got, "h");
  const ev = document.createEvent("Event"); ev.initEvent("old", true, true);
  let oldOk = false; document.addEventListener("old", () => oldOk = true); a.dispatchEvent(ev);
  check("createEvent/initEvent", oldOk, true);
  class MyEv extends Event { constructor() { super("mine"); this.extra = 1; } }
  let mine; a.addEventListener("mine", e => mine = "" + e.extra + (e instanceof MyEv)); a.dispatchEvent(new MyEv());
  check("Event subclass", mine, "1true");
  check("Event defaults", [new Event("x").bubbles, new Event("x").type, new KeyboardEvent("keydown", { key: "a" }).key].join(), "false,x,a");
  class Bus extends EventTarget {} const bus = new Bus(); let got; bus.addEventListener("m", e => got = e.type); bus.dispatchEvent(new Event("m"));
  check("EventTarget subclass", got, "m");
  const ctl = new AbortController(); let aborted = 0;
  ctl.signal.addEventListener("abort", () => aborted++); a.addEventListener("s", () => aborted += 10, { signal: ctl.signal });
  ctl.abort(); a.dispatchEvent(new Event("s"));
  check("AbortController", aborted + "," + ctl.signal.aborted + "," + ctl.signal.reason.name, "1,true,AbortError");
  const inp = f.querySelector("input"); inp.focus();
  check("focus", document.activeElement === inp, true);
});
attempt("forms", () => {
  const fd = new FormData(f);
  check("FormData", [...fd].map(([k, v]) => k + "=" + v).join("&"), "q=hola&c=on&s=2&t=texto");
  check("elements", f.elements.length, 6);
  const sel = f.querySelector("select");
  check("select", sel.value + "," + sel.selectedIndex + "," + sel.options.length, "2,1,2");
  sel.value = "1"; check("select set", sel.selectedIndex + "," + sel.options[0].selected, "0,true");
  const [, c1, c2] = f.querySelectorAll("input");
  check("checkbox", c1.checked + "," + c2.checked + "," + c1.value, "true,false,on");
  c2.checked = true; check("checkbox set", c2.checked, true);
  check("textarea", f.querySelector("textarea").value, "texto");
  const q = f.querySelector("input"); q.value = "nuevo";
  check("input value", q.value + "," + q.getAttribute("value") + "," + q.defaultValue, "nuevo,hola,hola");
  check("form action", f.action.endsWith("/enviar") + "," + f.method, "true,");
  check("button type", b.type + "," + (b.form === f), "submit,true");
});
attempt("template and documents", () => {
  check("template content", tpl.content.firstChild.tagName + "," + tpl.innerHTML, "I,<i>t</i>");
  check("importNode", document.importNode(tpl.content, true).firstChild.textContent, "t");
  const doc = new DOMParser().parseFromString("<p id=q>z</p>", "text/html");
  check("DOMParser", doc.getElementById("q").textContent + "," + !!doc.body, "z,true");
  check("XMLSerializer", new XMLSerializer().serializeToString($(".odd")), '<li class="odd">2</li>');
  const hd = document.implementation.createHTMLDocument("t");
  check("createHTMLDocument", hd.title + "," + hd.body.tagName, "t,BODY");
  document.title = "Nuevo";
  check("title", document.title + "," + $("title").textContent, "Nuevo,Nuevo");
});
attempt("custom elements", () => {
  class Hola extends HTMLElement {
    connectedCallback() { this.textContent = "hola " + this.getAttribute("n"); }
  }
  customElements.define("x-hola", Hola);
  const e = document.createElement("x-hola"); e.setAttribute("n", "2");
  check("custom element made", (e instanceof Hola) + "," + e.tagName, "true,X-HOLA");
  document.body.appendChild(e);
  check("connectedCallback", e.textContent, "hola 2");
  const e2 = new Hola(); check("new custom element", e2.localName, "x-hola");
  customElements.define("x-early", class extends HTMLElement { connectedCallback() { this.textContent = "up " + this.getAttribute("n"); } });
  check("upgrade", $("x-early").textContent, "up 1");
  check("customElements.get", customElements.get("x-hola") === Hola, true);
  const s = document.createElement("script"); s.textContent = "window.dyn = 5"; document.body.appendChild(s);
  check("dynamic script", window.dyn, 5);
});
attempt("web APIs", () => {
  const u = new URL("../x?a=1#h", "http://e.com/d/p/q");
  check("URL", u.href + "|" + u.searchParams.get("a") + "|" + u.origin + "|" + u.pathname, "http://e.com/d/x?a=1#h|1|http://e.com|/d/x");
  u.searchParams.append("b", "2 3"); check("URL searchParams update", u.search, "?a=1&b=2+3");
  let bad = false; try { new URL("nada"); } catch (e) { bad = e instanceof TypeError; } check("URL invalid", bad, true);
  const sp = new URLSearchParams("a=1&b=x%20y&a=2");
  check("URLSearchParams", sp.getAll("a").join() + "|" + sp.get("b") + "|" + sp, "1,2|x y|a=1&b=x+y&a=2");
  check("URLSearchParams object", new URLSearchParams({ k: "v", n: 1 }).toString(), "k=v&n=1");
  const enc = new TextEncoder().encode("é");
  check("TextEncoder", enc.length + "," + enc[0] + "," + new TextDecoder().decode(enc), "2,195,é");
  check("btoa/atob", btoa("hola") + "," + atob("aG9sYQ=="), "aG9sYQ==,hola");
  const h = new Headers({ "Content-Type": "a" }); h.append("X-A", "1"); h.append("x-a", "2");
  check("Headers", h.get("x-a") + "," + h.has("content-type"), "1, 2,true");
  check("Response ok", new Response("t", { status: 404 }).ok + "," + new Response("t").status, "false,200");
  localStorage.clear(); localStorage.setItem("k", 1); localStorage.foo = "bar";
  check("localStorage", localStorage.getItem("k") + "," + localStorage.getItem("foo") + "," + localStorage.length + "," + localStorage.k, "1,bar,2,1");
  localStorage.removeItem("k"); check("localStorage remove", localStorage.getItem("k"), null);
  const sc = structuredClone({ a: [1, { b: 2 }], d: new Date(0) });
  check("structuredClone", sc.a[1].b + "," + sc.d.getTime(), "2,0");
  history.pushState({ x: 1 }, "", "/nuevo?q=1");
  check("pushState", location.pathname + location.search + "," + history.state.x, "/nuevo?q=1,1");
  check("matchMedia", typeof matchMedia("(min-width: 100px)").matches, "boolean");
  check("getComputedStyle", typeof getComputedStyle(a).getPropertyValue("display"), "string");
  check("rect", typeof a.getBoundingClientRect().width, "number");
  check("navigator", typeof navigator.userAgent + "," + navigator.language, "string,es-ES");
  check("crypto", crypto.randomUUID().length + "," + crypto.getRandomValues(new Uint8Array(4)).length, "36,4");
  check("DOMException", new DOMException("m", "AbortError") instanceof Error, true);
});
const done = [];
document.addEventListener("DOMContentLoaded", () => done.push("dcl:" + document.readyState));
window.addEventListener("load", () => done.push("load"));
queueMicrotask(() => done.push("micro"));
setTimeout(() => done.push("t20"), 20);
setTimeout(() => done.push("t0"), 0);
requestAnimationFrame(() => done.push("raf"));
let ticks = 0; const iv = setInterval(() => { if (++ticks === 2) clearInterval(iv); }, 10);
const mo = new MutationObserver(r => done.push("mo:" + r.length + ":" + r[0].addedNodes.length));
mo.observe(l, { childList: true });
l.appendChild(document.createElement("li"));
(async () => {
  try {
    const r = await fetch('data:application/json,{"z":7}');
    check("fetch data: URL", (await r.json()).z, 7);
    const j = await new Response('{"a":[1,2]}').json(); check("Response.json", j.a.length, 2);
    await new Promise(res => {
      const x = new XMLHttpRequest(); x.open("GET", "data:text/plain,hola");
      x.onload = () => { check("XMLHttpRequest", x.readyState + "," + x.status + "," + x.responseText, "4,200,hola"); res(); };
      x.send();
    });
    await new Promise(r => setTimeout(r, 60));
    // raf and t20 may swap on a slow machine: frames follow the clock
    check("timers, frames, events", done.slice(0, 5).join() + "|" + done.slice(5).sort().join(), "micro,mo:1:1,dcl:interactive,load,t0|raf,t20");
    check("setInterval/clearInterval", ticks, 2);
  } catch (e) { check("async part threw", e + " " + e.stack, ""); }
  console.log("END " + T.n + " " + T.fail);
})();
</script></body></html>'''


def _engine(src):
    """Run one engine case; its print() output."""
    import js
    from js import rt, interp
    lines = []

    def show(x):
        if isinstance(x, rt.JSObject) and not isinstance(x, rt.JSFunction):
            try:
                return js._to_python(x) or rt.to_str(x)
            except Exception:
                return rt.to_str(x)
        return rt.to_str(x)

    def pr(F, this, *a):
        lines.append(" ".join(show(x) for x in a))
        return rt.UNDEF
    c = js.Context(None)
    rt.R.glob.define("print", interp.native_fn(pr, "print"))
    try:
        c.eval(src, "case", 60000)
        c.run_jobs()
    except Exception as e:
        lines.append("ERROR %s" % e)
    c.close()
    return lines


class FakePage:
    """What browser.script needs of a page, without pygame or a window."""

    def __init__(self, url, text):
        from browser import html
        self.url = url
        self.doc = html.parse(text)
        self.width = 800
        self.layout = None
        self.title = ""
        self.navigate_to = self.pending_submit = self.alert = self.scroll_request = None

    def resolve(self, href):
        from urllib.parse import urljoin
        return urljoin(self.url, href)

    def restyle(self):
        pass

    def _changed(self):
        pass


def run_dom(text=DOM_PAGE, url="http://example.com/carpeta/pagina.html", wait_ms=1500):
    """Load a page with scripts; the console lines."""
    from browser import script
    p = FakePage(url, text)
    s = script.Scripts(p)
    if s.start():
        s.sync()
    t0 = time.time()
    while time.time() - t0 < wait_ms / 1000 and not any(m.startswith("END") for _, m in s.log):
        time.sleep(0.01)
        s.tick()
    log = list(s.log)
    s.close()
    return log


TWO_PAGES = (
    '''<!doctype html><html><head><title>Uno</title></head><body><script>
Array.prototype.marca = 1; var mine = "A"; window.fetch = () => "propio";
setTimeout(() => console.log("A " + typeof [].marca + " " + mine + " " + fetch() + " " + document.title), 30);
</script></body></html>''',
    '''<!doctype html><html><head><title>Dos</title></head><body><script>
console.log("B " + typeof [].marca + " " + typeof mine + " " + typeof fetch("data:,x").then + " " + document.title);
</script></body></html>''')


def run_two_pages(wait_ms=1000):
    """Two pages open at once (two tabs): what each logged."""
    from browser import script
    a = script.Scripts(FakePage("http://example.com/uno.html", TWO_PAGES[0]))
    a.start()
    b = script.Scripts(FakePage("http://example.com/dos.html", TWO_PAGES[1]))
    b.start()
    t0 = time.time()
    while time.time() - t0 < wait_ms / 1000 and not a.log:
        time.sleep(0.01)
        a.tick()
        b.tick()
    out = [m for _, m in a.log + b.log]
    a.close()
    b.close()
    return sorted(out)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.join(here, "..", "pyos", "lib"))
    sys.setrecursionlimit(20000)
    verbose = "-v" in sys.argv
    ok = True
    for name, src, want in ENGINE:
        t = time.time()
        got = _engine(src)
        want = want.strip("\n").split("\n")
        bad = [(i, g, w) for i, (g, w) in enumerate(zip(got, want)) if g != w]
        if len(got) != len(want):
            bad.append((min(len(got), len(want)), "%d lines" % len(got), "%d lines" % len(want)))
        print("%s  engine: %s (%d lines, %.2fs)" % ("PASS" if not bad else "FAIL", name, len(got), time.time() - t))
        for i, g, w in bad[:10]:
            print("      line %d: got %r, want %r" % (i + 1, g, w))
        ok = ok and not bad
    ns = {}
    exec(REALM, ns)
    results, times = ns["realm_checks"]()
    for name, good, detail in results:
        if verbose or not good:
            print("%s  %s%s" % ("PASS" if good else "FAIL", name, "" if good else ": " + detail))
        ok = ok and good
    print("%s  realms: %d/%d checks (new realm %.2f ms, switch %.3f ms, %d built-ins)" % (
        "PASS" if all(r[1] for r in results) else "FAIL", sum(1 for r in results if r[1]), len(results),
        times["realm_ms"], times["switch_ms"], times["builtins"]))
    t = time.time()
    log = run_dom()
    end = [m for _, m in log if m.startswith("END")]
    fails = [m for _, m in log if m.startswith("FAIL")]
    other = [(lv, m) for lv, m in log if lv == "error"]
    for lv, m in log:
        if verbose or m.startswith("FAIL") or lv == "error":
            print("      %s %s" % (lv, m))
    good = end and not fails and not other
    print("%s  DOM: %s (%.2fs)" % ("PASS" if good else "FAIL", end[0] if end else "did not finish", time.time() - t))
    two = run_two_pages()
    want = ["A number A propio Uno", "B undefined undefined function Dos"]
    print("%s  DOM: two pages at once keep their own realms%s" % (
        "PASS" if two == want else "FAIL", "" if two == want else ": %r, want %r" % (two, want)))
    return ok and good and two == want


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
