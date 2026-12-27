#!/usr/bin/env python3
"""Sends the same functions to Meilisearch and sic and compares what they make of a document, or why they fail.

    scripts.py MEILISEARCH SIC [--only TEXT]
"""
import argparse
import json
import random
import shutil
import sys
import tempfile

import both

DOCUMENT = {
    "title": "Hello World", "n": 3, "x": 2.5, "flag": True, "none": None, "word": "Ça va, l'été ?", "empty": "", "tags": ["b", "a", "c"], "list": [3, 1, 2, 3],
    "mixed": [1, "a", 2.0, None, [1], {"k": 1}], "nested": {"b": {"c": [1, 2, 3]}, "a": 1}, "first_name": "Ann", "last_name": "Lee", "price": 10.0,
}
CONTEXT = {"by": 2, "ids": [1, 2, 3], "tags": ["x", "y"], "text": "ctx", "map": {"a": 1}}

# A function that never stops calling itself isn't here: it ends Meilisearch.

# Each of these becomes `doc.r = …`.
VALUES = r'''
1 + 2 * 3 - 4 / 3 % 5
2 ** 3 ** 2
-2 ** 2
7 / 2
-7 / 2
-7 % 3
7.0 / 2
7.5 % 2
1 / 0
1.0 / 0
1 % 0
2 ** -1
2 ** 63
2.0 ** 0.5
9223372036854775807 + 1
-9223372036854775807 - 2
4611686018427387904 * 2
1 << 3
1 << 64
-8 >> 1
1 << -1
5 & 3 | 8 ^ 1
!true
!1
-"a"
+3
true & false
true | false
true ^ true
true && 1
1 && true
false && 1
true || 1
1 == 1.0
1 == "1"
1 != "1"
() == ()
doc.none == ()
1 < 2.5
"a" < "b"
"a" < 1
1 >= 1
'a' == "a"
'a' + 'b'
'a' + "b"
"a" + 1
1 + "a"
"a" + 1.0
"a" + 1.5
"a" + ()
"a" + true
"a" + [1, "b", 'c', 2.0, ()]
"a" + #{b: 1, a: "x"}
"abc" - "b"
"abc" - 'b'
"a" * 3
[1] + [2]
[1] + 2
#{a: 1} + #{b: 2, a: 3}
1 + ()
() + 1
0x1F
0b101
0o17
1_000
1.5e3
1e3
'\u0041'
"\x41\u00e9\t\n"
"say ""hi"""
"é".len
"é".bytes
"é".len()
"héllo"[1]
"héllo"[-1]
"héllo"[10]
"héllo"[-10]
"héllo"[1..3]
"héllo"[1..=3]
"héllo"[1..]
""[0]
`a${1 + 1}b`
`a${doc.title}b`
`${doc.first_name} ${doc.last_name}`
`${let a = 1; a + 1}`
`${doc.missing}|${doc.x}|${doc.flag}|${doc.tags}|${doc.nested}`
`back``quote`
"${1}"
doc.missing
doc.missing.other
doc.missing?.other
doc.missing ?? 5
doc.title ?? 5
doc.nested.b.c[1]
doc.nested["b"]["c"][-1]
doc["title"]
doc[0]
doc.tags["a"]
doc.tags[10]
doc.tags[-4]
doc.tags[-1]
[][0]
[1][5]
doc.n[0]
doc.x[0]
doc.flag.len
doc.n.foo
doc.title.foo
doc.tags.foo
doc.none.foo
doc.title.foo()
doc.tags.foo(1, "a")
doc.n.foo(1.5, true, 'c', (), #{}, [])
foo()
foo(1, "x")
foo
doc.title.len()
doc.title.len
doc.title.to_upper()
doc.title.to_lower()
doc.word.to_upper()
doc.word.split()
doc.title.split(" ")
doc.title.split("o")
doc.title.split("o", 2)
doc.title.split('l')
doc.title.split("zz")
doc.title.split("")
doc.title.split_rev("o")
doc.title.split_rev("o", 2)
doc.title.split(5)
doc.title.split(-3)
doc.title.split(0)
doc.title.split(50)
"".split(",")
"a,b,,c".split(",")
doc.title.contains("World")
doc.title.contains('W')
doc.title.contains(1)
doc.title.starts_with("He")
doc.title.ends_with("ld")
doc.title.index_of("o")
doc.title.index_of("o", 5)
doc.title.index_of("o", -4)
doc.title.index_of("zz")
doc.title.index_of('W')
doc.title.sub_string(3)
doc.title.sub_string(3, 4)
doc.title.sub_string(-3)
doc.title.sub_string(-3, 2)
doc.title.sub_string(1..4)
doc.title.sub_string(1..=4)
doc.title.sub_string(30)
doc.title.sub_string(3, -1)
doc.title.get(1)
doc.title.get(-1)
doc.title.get(99)
doc.title.chars
doc.title.to_chars()
doc.title.max("Z")
doc.title.min("Z")
"  a b ".trim()
"12".to_int()
" 12 ".parse_int()
"-12".parse_int()
"+12".parse_int()
"ff".parse_int(16)
"zz".parse_int(10)
"".parse_int()
"-".parse_int()
"99999999999999999999".parse_int()
"-99999999999999999999".parse_int()
"1".parse_int(99)
"1.5".to_float()
"x".parse_float()
"".parse_float()
doc.n.to_string()
doc.x.to_string()
doc.tags.to_string()
doc.title.to_debug()
doc.nested.to_string()
doc.n.to_float()
doc.x.to_int()
(-2.7).to_int()
1e30.to_int()
255.to_hex()
255.to_octal()
5.to_binary()
(-1).to_hex()
type_of(doc)
type_of(doc.n)
type_of(doc.x)
type_of(doc.title)
type_of(doc.tags)
type_of(doc.none)
type_of('a')
type_of(1..2)
type_of(|x| x)
doc.n.type_of()
(-3).abs()
(-3.5).abs()
(-3).sign()
0.sign()
3.is_odd()
3.is_even
0.is_zero
3.min(5)
3.max(5.5)
max(3, 4)
min(3.5, 4)
2.5.floor()
2.5.ceiling()
2.5.round()
(-2.5).round()
2.7.int()
2.7.fraction()
16.0.sqrt()
1.0.exp()
2.0.ln()
100.0.log()
8.0.log(2.0)
sqrt(2.0)
0.0.is_nan()
1.0 / 3.0
1e100
1e-9
0.1 + 0.2
100000000000000.0
12345678901234.5
0.00001
1.0
`${1e100} ${1e-9} ${0.00001} ${1e14} ${1e12} ${1.0/3.0} ${-0.0}`
doc.tags.len()
doc.tags.len
doc.tags.is_empty()
[].is_empty
doc.tags.contains("a")
doc.mixed.contains(2)
doc.mixed.contains(())
doc.mixed.contains([1])
doc.mixed.contains(#{k: 1})
"a" in doc.tags
"a" !in doc.tags
"title" in doc
"nope" in doc
"ell" in doc.title
3 in 1..5
5 in 1..5
5 in 1..=5
3 in 5
1 in "abc"
doc.contains("title")
doc.tags.index_of("c")
doc.tags.index_of("z")
doc.list.index_of(3, 1)
doc.list.index_of(|x| x == 2)
doc.tags.get(0)
doc.tags.get(9)
doc.tags.get(-1)
doc.tags.extract(1)
doc.tags.extract(1, 1)
doc.tags.extract(0..2)
doc.tags.extract(-2)
doc.list.filter(|x| x > 1)
doc.list.filter(|x, i| i > 1)
doc.list.filter(|| this > 1)
doc.list.filter(1)
doc.list.filter(|a, b, c| true)
doc.list.map(|x| x * 2)
doc.list.map(|x, i| x * i)
doc.list.map(|| this + 1)
doc.list.map(|x| x.foo())
doc.list.map(|x| missing)
doc.list.map(|x| x + ())
doc.tags.map(|t| t.to_upper())
doc.tags.map(|t| { let u = t + "!"; u + u })
doc.list.reduce(|sum, x| sum + x, 0)
doc.list.reduce(|sum, x| if sum == () { x } else { sum + x })
doc.list.reduce(|sum, x, i| sum + x * i, 0)
doc.tags.reduce(|sum, x| sum + x, "")
doc.tags.reduce_rev(|sum, x| sum + x, "")
doc.list.some(|x| x > 2)
doc.list.all(|x| x > 2)
doc.list.all(|x| x > 0)
doc.list.find(|x| x < 3)
doc.list.find(|x| x > 30)
doc.list.find_map(|x| if x < 3 { x * 10 })
doc.list.zip(doc.tags, |a, b| `${a}${b}`)
[1, 2] == [1, 2]
[1, 2] == [1, 2.0]
[1, 2] == [2, 1]
#{a: 1} == #{a: 1}
#{a: 1} == #{a: 2}
#{a: 1, "b c": [2]}
#{}
[1, 2, 3,]
[[1, 2], [3]]
doc.keys()
doc.nested.values()
doc.nested.len()
doc.nested.filter(|k, v| k == "a")
doc.nested.filter(|k| k == "a")
#{a: 1, b: 2}.map(|k, v| v + 1)
#{a: 1, b: [1, "x", 1.5]}.to_json()
if doc.n > 2 { "big" } else { "small" }
if doc.n > 5 { "big" }
if doc.n > 5 { "a" } else if doc.n > 2 { "b" } else { "c" }
if doc.n { 1 }
switch doc.n { 1 => "one", 3 => "three", _ => "many" }
switch doc.n { 1 | 3 => "odd", _ => "even" }
switch doc.n { 0..5 => "small", _ => "big" }
switch doc.n { 3 if doc.x > 5.0 => "a", 3 if doc.x > 1.0 => "b", _ => "c" }
switch doc.title { "Hello World" => 1, _ => 2 }
switch doc.n { 1 => 2 }
switch doc.x { 2.5 => 1, _ => 2 }
switch doc.tags { ["b", "a", "c"] => 1, _ => 2 }
{ let a = 1; a + 1 }
{ let a = 1; a + 1; }
(|x| x + 1).call(2)
Fn("foo")
|x| x
1..5
1..=5
()
doc
doc.n = 5
context.by
context.missing
context.ids.contains(doc.n)
context
this
1 +
(1
[1
#{a 1}
#{a: 1, a: 2}
"abc
`abc
'ab'
let
1 2
@
1 === 1
new
x => 1
doc.
doc[
foo(1
if
if true 1
switch 1
|x
"\q"
0xZZ
1.2.3
range(0, 5)
range(0, 10, 3)
print("a")
is_def_var("doc")
is_def_var("nope")
eval("1 + 1")
timestamp()
rand()
PI()
exit()
parse_json("{\"a\":[1,2.5,null]}")
[3, 1, 2].order()
[3, 1, 2].order_desc()
"abc".foo
doc.n.is_odd
debug("a")
len(doc.tags)
to_upper(doc.title)
split(doc.title, " ")
[1, 2, 3].len
doc.tags.concat(["z"])
[1,2,3].tag
"a" > "B"
true > false
() < ()
[1] < [2]
#{a: 1}.a
#{a: #{b: 2}}.a.b
#{f: |x| x + 1}.f(2)
#{f: |x| x + this.k, k: 5}.f(2)
"a".to_char()
'a'.to_int()
'a'.to_upper()
'ß'.to_upper()
'İ'.to_lower()
let c = 'é'; c.make_upper(); c
"Straße ŉ ΣΑΣ İ".to_upper()
"Straße ŉ ΣΑΣ İ".to_lower()
65.to_char()
loop { break 5 }
while false { }
do { break 7; } while true
'''.strip().split("\n")

SCRIPTS = [
    "", ";", "// nothing", "/* a /* b */ c */ doc.n = 1", "doc = ()", "doc = 5", "doc = []", "doc = #{}", "doc = #{id: doc.id}", "doc = #{id: doc.id, z: 1, a: 2}", "let doc = 5", "let doc = #{id: 1}",
    "doc.id = 0", "doc.id = `${doc.id}`", "doc.id = -1", "doc.id = 1.5", "doc.remove(\"id\")", "doc.id = ()", "doc.id = \"a b\"", "doc.n = doc.n", "doc.x = 2.5", "doc.n = 3.0", "doc.price = 10",
    "doc.title = doc.title.to_upper()", "doc.title = `✨ ${doc.title.to_upper()} ✨`", "if context.ids.contains(doc.n) { doc.price = doc.price * 0.8 }", "doc.remove(\"title\")", "doc.name = `${doc.first_name} ${doc.last_name}`;\ndoc.remove(\"first_name\");\ndoc.remove(\"last_name\");",
    "doc.tags = context.tags", "doc.list = doc.list.filter(|id| id != context.by)", "doc.list = doc.list.filter(|id| id != doc.n)", "doc.list.filter(|id| id != doc.n)", "doc.list.retain(|id| id != doc.n)", "let n = doc.n; doc.list.retain(|id| id != n)",
    "doc.nested.b.c[1] = 9", "doc.nested.b.d = 9", "doc.missing.b = 9", "doc.new = 9", "doc[\"new key\"] = 9", "doc.nested[\"a\"] += 5", "doc.n += 1", "doc.n -= 1; doc.n *= 5; doc.n /= 2; doc.n %= 3; doc.n **= 2", "doc.n <<= 2; doc.n |= 1; doc.n &= 5; doc.n ^= 2; doc.n >>= 1",
    "doc.title += \"!\"", "doc.title += 5", "doc.title += 'c'", "doc.title -= \"l\"", "doc.tags += \"z\"", "doc.tags += [\"y\", \"z\"]", "doc.nested += #{z: 1}", "doc.missing += 1", "doc.n += \"a\"", "doc.flag += 1", "doc.none += \"a\"", "doc.missing += \"a\"", "doc.x += 1", "doc.n += 0.5",
    "doc.title[0] = 'J'", "doc.title[0] = \"J\"", "doc.title[-1] = 'J'", "doc.title[50] = 'J'", "doc.tags[0] = \"J\"", "doc.tags[5] = \"J\"", "doc.tags[-1] = 1", "doc.title.foo = 1", "doc.n.foo = 1", "doc.tags.len = 1",
    "doc.tags.push(\"z\")", "doc.tags.pop()", "doc.r = doc.tags.pop()", "doc.r = doc.tags.shift()", "doc.r = doc.tags.remove(1)", "doc.r = doc.tags.remove(10)", "doc.r = doc.tags.remove(-1)", "doc.tags.insert(1, \"z\")", "doc.tags.insert(-1, \"z\")", "doc.tags.insert(99, \"z\")", "doc.tags.sort()", "doc.tags.reverse()", "doc.list.sort()", "doc.list.sort(|a, b| b - a)", "doc.list.sort(|a, b| a < b)", "doc.mixed.sort()", "doc.list.sort_desc()",
    "doc.tags.clear()", "doc.tags.truncate(1)", "doc.tags.chop(1)", "doc.r = doc.tags.splice(1, 1, [\"q\", \"r\"])", "doc.tags.splice(0..2, [\"q\"])", "doc.r = doc.tags.split(1)", "doc.r = doc.tags.drain(|x| x == \"a\")", "doc.r = doc.tags.drain(0..1)", "doc.r = doc.tags.drain(1, 1)", "doc.r = doc.tags.retain(|x| x == \"a\")", "doc.r = doc.tags.retain(0, 1)", "doc.list.dedup()", "doc.list = [1, 1, 2, 1]; doc.list.dedup()", "doc.tags.pad(5, \"z\")", "doc.tags.append([1, 2])", "doc.tags.set(0, 5)", "doc.tags.set(9, 5)", "doc.tags.for_each(|| this += \"!\")", "doc.tags.for_each(|i| this += i)",
    "doc.title.trim()", "doc.title.clear()", "doc.title.truncate(3)", "doc.title.make_upper()", "doc.title.replace(\"l\", \"L\")", "doc.title.replace('l', 'L')", "doc.title.remove(\"l\")", "doc.title.pad(15, '.')", "doc.title.pad(15, \"ab\")", "doc.title.crop(3)", "doc.title.crop(3, 2)", "doc.title.crop(1..3)", "doc.title.append(\"x\")", "doc.title.append(1)", "doc.r = doc.title.pop()", "doc.r = doc.title.pop(3)", "doc.title.set(0, 'x')",
    "doc.nested.clear()", "doc.nested.mixin(#{a: 5})", "doc.nested.fill_with(#{a: 5, q: 6})", "doc.nested.set(\"a\", 5)", "doc.r = doc.nested.remove(\"zz\")", "doc.r = doc.nested.drain(|k, v| k == \"a\")", "doc.r = doc.nested.retain(|k, v| k == \"a\")",
    "for t in doc.tags { doc[t] = 1 }", "for (t, i) in doc.tags { doc[t] = i }", "for i in 0..3 { doc.n += i }", "for i in 0..=3 { doc.n += i }", "for c in doc.title { doc.r = c }", "for c in doc.title.chars() { doc.r = c }", "for x in doc.nested { }", "for x in 5 { }", "for i in 0..10 { if i == 3 { continue } if i == 5 { break } doc.n += i }",
    "let i = 0; while i < 5 { i += 1; doc.n += i }", "let i = 0; loop { i += 1; if i > 5 { break } } doc.r = i", "let i = 0; do { i += 1 } while i < 3; doc.r = i", "let i = 0; do { i += 1 } until i > 3; doc.r = i", "loop { }", "while true { doc.n += 1 }", "for i in 0..10000000 { }",
    "let a = 1; { let a = 2; doc.r = a } doc.s = a", "let a; doc.r = a", "const A = 5; doc.r = A", "const A = 5; A = 6", "const A = 5; A += 6", "let a = 1; let a = 2; doc.r = a", "a = 5", "a.b = 5", "5 = 6", "foo() = 5", "doc.foo() = 5", "(doc.n) = 5",
    "context.by = 5", "context = 5", "context.ids.push(5)", "context.ids.len()", "context.map.a += 1", "context.ids[0] = 1", "doc.r = context.text.to_upper()", "context.text.make_upper()", "context.ids.sort()", "let c = context; c.by = 9; doc.r = c",
    "fn up(x) { x.to_upper() } doc.title = up(doc.title)", "fn up() { this.to_upper() } doc.title = doc.title.up()", "fn bump() { this += 1 } doc.n.bump()", "fn f(x) { doc.n = x } f(1)", "fn f(x) { context.by } f(1)", "fn f(x) { if x == 0 { return 0; } 1 + f(x - 1) } doc.r = f(50)", "fn f(x) { x + () } doc.r = f(1)", "fn f(x) { g(x) } fn g(x) { x.nope() } f(1)", "fn f(a, a) { }", "fn f(a) { } fn f(b) { }", "fn f(a) { 1 } fn f(a, b) { 2 } doc.r = f(1) + f(1, 2)", "fn f() { this } f()", "fn { }", "fn f { }", "fn f( { }", "if true { fn f() { } }", "f(1); fn f(x) { x }", "fn f(x) { x.push(1); x } let a = [0]; doc.r = f(a); doc.s = a",
    "let f = |x| x + doc.n; doc.r = f.call(1)", "let n = 0; doc.tags.for_each(|| n += 1); doc.r = n", "let n = 0; let f = || { n += 1; n }; f.call(); f.call(); doc.r = n", "let f = Fn(\"g\"); fn g(x) { x * 2 } doc.r = f.call(4)", "let f = Fn(\"to_upper\"); doc.r = f.call(\"abc\")", "let f = |a, b| a - b; let g = f.curry(10); doc.r = g.call(3)", "let f = |x| x; f(1)", "let f = |x| x; f.call()", "let f = |x| x; doc.r = call(f, 5)", "doc.r = [1, 2].map(Fn(\"g\")); fn g(x) { x * 2 }", "doc.f = |x| x + 1; doc.r = doc.f(1); doc.remove(\"f\")",
    "throw \"no\"", "throw", "throw 5", "throw #{a: 1}", "throw \"\"", "try { throw \"no\" } catch (e) { doc.r = e }", "try { doc.foo() } catch (e) { doc.r = e.message }", "try { doc.n / 0 } catch { doc.r = 1 }", "try { throw } catch (e) { doc.r = e }", "try { try { throw 1 } catch (e) { throw e + 1 } } catch (e) { doc.r = e }", "try { throw 1 } catch { throw }",
    "return", "return; doc.n = 5", "doc.n = 5; return 1; doc.n = 6", "break", "continue", "fn f() { break } f()", "if doc.n > 2 { doc.r = 1 } else { doc.r = 2 }", "if doc.n > 2 { return } doc.r = 1", "doc.n = 1 doc.x = 2", "doc.n = 1, doc.x = 2", "{ doc.n = 1", "doc.n = 1 }", "if true { doc.n = 1 } doc.x = 1", "let x = if true { 1 } else { 2 } doc.r = x",
    "let parts = doc.title.split(\" \"); doc.a = parts[0]; doc.b = parts[1];", "let u = \"https://a.b/c#d\"; let p = u.split(\"#\"); let anchor = if p.len() > 1 { p[1] } else { () }; doc.anchor = anchor; if doc.anchor == () { doc.remove(\"anchor\") }", "if [\"a\", \"b\"].contains(doc.tags[1]) { doc.r = true }",
    "doc.r = doc", "doc.r = doc.nested; doc.r.a = 100", "let d = doc; d.n = 100", "doc.a.b.c = 1", "doc.push(1)", "doc.tags.push(1, 2)", "doc.title()", "doc.n()", "push(doc.tags, 1)", "let t = doc.tags; push(t, 1); doc.r = t", "let t = doc.tags; t.push(1); doc.r = t", "clear(doc)", "doc.clear()", "doc.clear(); doc.id = 1",
    "let a = [1, 2, 3]; a[1] += 5; doc.r = a", "let a = [[1], [2]]; a[1].push(3); a[0][0] = 9; doc.r = a", "let s = \"\"; for i in 0..200 { s += i; } doc.r = s", "let a = []; for i in 0..20000 { a.push(i) } doc.r = a.len()", "let a = []; a.pad(20000, 1)", "let m = #{}; for i in 0..20000 { m[`k${i}`] = 1 }",
    "let doc2 = doc; doc = doc2", "doc.n = 9007199254740993", "doc.r = 1e400", "doc.r = 123456789012345678901234567890", "doc.r = -5; doc.s = - 5; doc.t = 3-1", "doc.r = 0.1 + 0.2; doc.s = 1.0; doc.t = 1e25", "doc.r = 'a'", "doc.r = 1..3", "doc.r = [1..3]", "doc.r = |x| x", "doc._vectors = #{}", "doc.r = [(), 1]", "nope()", "doc.n = ",
    "print(\"a\")", "sleep(0)", "import \"x\" as y", "export doc", "eval(\"doc.n = 7\")", "let 1 = 2", "let a.b = 1", "let if = 1", "let a = 1 let b = 2", "_ = 1", "let _x = 1; doc.r = _x", "let __ = 1", "doc.n = 1;;; doc.x = 1", "\ufeffdoc.n = 1", "doc . n = 1", "doc\n.n\n=\n1", "doc.n = 1 // end",
]


def expression(r, depth):
    """A random expression of numbers, texts and lists that's often wrong."""
    if depth == 0:
        return r.choice(["1", "2", "0", "-3", "2.5", "0.0", "7", '"a"', '"B2"', "'c'", "true", "false", "()", "doc.n", "doc.x", "doc.title", "doc.tags", "doc.list", "[1, 2]", "context.by", "9223372036854775807"])
    a, b = expression(r, r.randrange(depth)), expression(r, r.randrange(depth))
    shape = r.randrange(10)
    if shape < 7:
        return f"({a} {r.choice(['+', '-', '*', '/', '%', '**', '==', '!=', '<', '<=', '>', '>=', '&&', '||', '&', '|', '^', '<<', '>>', '??', 'in', '!in'])} {b})"
    if shape < 8:
        return f"(if {a} == {b} {{ {b} }} else {{ {a} }})"
    if shape < 9:
        return f"[{a}, {b}]"
    return f"`${{{a}}}-${{{b}}}`"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("meilisearch")
    parser.add_argument("sic")
    parser.add_argument("--only", default="")
    parser.add_argument("--random", type=int, default=0)
    parser.add_argument("--seed", type=int, default=1)
    options = parser.parse_args()
    r = random.Random(options.seed)
    scripts = [f"doc.r = {x}" for x in VALUES] + SCRIPTS if not options.random else [f"doc.r = {expression(r, 3)}" for _ in range(options.random)]
    scripts = [x for x in scripts if options.only in x]
    documents = [{"id": i, **DOCUMENT} for i in range(len(scripts))]
    results = []
    folder = tempfile.mkdtemp()
    for name, binary in (("meilisearch", options.meilisearch), ("sic", options.sic)):
        s = both.Server(binary, f"{folder}/{name}")
        try:
            s.ask("PATCH", "/experimental-features", {"editDocumentsByFunction": True})
            s.ask("PUT", "/indexes/a/settings/filterable-attributes", ["id"])
            s.ask("POST", "/indexes/a/documents?primaryKey=id", documents)
            answers = [s.ask("POST", "/indexes/a/documents/edit", {"function": x, "context": CONTEXT, "filter": f"id = {i}"})[1] for i, x in enumerate(scripts)]
            s.settle()
            out = []
            for i, answer in enumerate(answers):
                done = s.ask("GET", f"/tasks/{answer['taskUid']}")[1] if "taskUid" in answer else {"status": "refused", "error": answer}
                error = done.get("error")
                out.append((done.get("status"), error and (error["code"], error["message"]), json.dumps(s.ask("GET", f"/indexes/a/documents/{i}")[1], ensure_ascii=False)))
            results.append(out)
        except OSError:
            sys.exit(f"{name} ended: {(s.folder / 'output').read_text()[-3000:]}")
        finally:
            s.stop()
    shutil.rmtree(folder)
    differ = 0
    for script, a, b in zip(scripts, *results):
        if a == b:
            continue
        differ += 1
        print(f"--- {script}")
        for name, (status, error, text), other in (("meilisearch", a, b), ("sic        ", b, a)):
            there = {tuple(x) for x in json.loads(other[2], object_pairs_hook=lambda x: [(k, json.dumps(v, ensure_ascii=False)) for k, v in x])}
            changed = [f"{k}: {v}" for k, v in json.loads(text, object_pairs_hook=lambda x: [(k, json.dumps(v, ensure_ascii=False)) for k, v in x]) if (k, v) not in there]
            print(f"  {name} {status} {error[1].split('function: ')[-1] if error else ''} {', '.join(changed)}")
    print(f"{len(scripts)} scripts, {differ} differ")


if __name__ == "__main__":
    main()
