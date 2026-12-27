#!/usr/bin/env python3
"""Fills in the same random templates in Meilisearch and sic and compares the texts and errors.

    templates.py MEILISEARCH SIC [--count N] [--seed N] [--kind trees|chains|dates]

`trees` are whole templates, often with a mistake. `chains` are filters with arguments that fit, on values that fit
more or less. `dates` are dates in many forms with random formats.
"""
import argparse
import collections
import json
import random
import shutil
import sys
import tempfile

import both

TEXTS = ["", "a", "Ab c", "The Quick brown fox jumps", "  pad\t\n", "line1\nline2\r\nline3", "ÉCOLE straße ŉ ﬁ", "İstanbul ΟΔΟΣ Σ", "日本語 テキスト", "a,b,,c", "a b  c ", "word " * 20,
         "<p class='x'>Hi &amp; <b>there</b></p>", "<script>x<b></SCRIPT>y<ſtyle>\nz</style><!-- a > -->w<br/>&lt;&copy;&&#39;", "%41%zz%C3%A9+~%", "%ff", "https://x.y/a?b=c&d=é ü~*'()",
         "👨‍👩‍👧 family", "\u3000x\u2003", "1", "-3", "2.50", "1e3", "+5", "9223372036854775807", "9223372036854775808", "inf", "NaN", "-0.0", "nil", "true", "2021-12-31 23:59:58 +0230"]
NUMBERS = [0, 1, -1, 2, 3, 7, 10, -13, 100, 0.5, 1.5, 2.0, 2.5, -2.5, 0.1, -0.0, 1.005, 123456.789, 1e15, 1e16, 1e21, -1e-7, 1e300, 9223372036854775807, -9223372036854775808, 18446744073709551615]
MONTHS = "January February March April May June July August September October November December".split()

# The kinds of a filter's arguments: a text, a number, a value, the name of a member or the format of a date. Those
# behind a bar may be missing.
FILTERS = {
    "append": "t", "capitalize": "", "downcase": "", "escape": "", "escape_once": "", "first": "", "last": "", "lstrip": "", "newline_to_br": "", "prepend": "t", "remove": "t", "remove_first": "t",
    "replace": "t|t", "replace_first": "t|t", "rstrip": "", "size": "", "slice": "n|n", "split": "t", "strip": "", "strip_html": "", "strip_newlines": "", "truncate": "|nt", "truncatewords": "|nt",
    "upcase": "", "url_decode": "", "url_encode": "", "default": "v",
    "abs": "", "at_least": "v", "at_most": "v", "ceil": "", "divided_by": "v", "floor": "", "minus": "v", "modulo": "v", "plus": "v", "round": "|n", "times": "v",
    "compact": "|k", "concat": "l", "join": "|t", "map": "k", "reverse": "", "sort": "|k", "sort_natural": "|k", "uniq": "", "where": "k|v",
    "date": "d",
}
FOR_TEXTS = list(FILTERS)[:27]
FOR_NUMBERS = list(FILTERS)[27:38]
FOR_LISTS = list(FILTERS)[38:47] + ["first", "last", "size", "slice", "default"]
FORMATS = ["%Y-%m-%d", "%d/%m/%y %I:%M %p", "%B %e, %Y", "%a %b %-d %j", "%A %U %W %V %G %g", "%:z %L %3N", "%^10b|%c", "%q %", ""]


def scalar(r):
    return r.choice([None, True, False, r.choice(NUMBERS), r.choice(NUMBERS), r.choice(TEXTS), r.choice(TEXTS), r.choice(TEXTS)])


def members(r):
    """An object with one member at most, since Meilisearch shows several in a random order."""
    return {r.choice("aab"): r.choice([scalar(r), scalar(r), [scalar(r)]])} if r.random() < 0.9 else {}


def items(r):
    kind = r.choice([lambda: members(r), lambda: r.choice(NUMBERS), lambda: r.choice(TEXTS), lambda: r.choice([scalar(r), members(r), [scalar(r)]])])
    return [kind() for _ in range(r.choice([0, 1, 2, 3, 5, 9]))]


def value(r):
    return r.choice([scalar, scalar, items, members])(r)


def literal(x):
    if x is None or isinstance(x, bool):
        return {None: "nil", True: "true", False: "false"}[x]
    if isinstance(x, str):
        return f"'{x}'" if "'" not in x else f'"{x}"' if '"' not in x else "'q'"
    return repr(x) if "e" not in repr(x) and abs(x) < 2**63 else "3"


def argument(r, kind):
    if kind == "t":
        return literal(r.choice([" ", ",", "", "a", "e", "-", "é", "&", "...", "ab"]))
    if kind == "n":
        return r.choice(["0", "1", "2", "3", "5", "-1", "-3", "20", "60", "300", "'4'", "99999999999"])
    return {"k": lambda: r.choice(["'a'", "'b'", "'z'"]), "l": lambda: "doc.list", "d": lambda: literal(r.choice(FORMATS)), "v": lambda: r.choice(["doc.any", literal(scalar(r)), literal(r.choice([0, 1, 2, -1, 2.5]))])}[kind]()


def filter_(r, names):
    name = r.choice(names)
    needed, _, more = FILTERS[name].partition("|")
    given = [argument(r, k) for k in needed + more[: r.randrange(len(more) + 1)]]
    return f"{name}: {', '.join(given)}" if given else name


def chain(r):
    """Filters on a value, and a template that shows what comes of them."""
    x, names = r.choice([(r.choice(TEXTS), FOR_TEXTS), (r.choice(NUMBERS), FOR_NUMBERS), (items(r), FOR_LISTS), (value(r), list(FILTERS))])
    filters = " | ".join(filter_(r, names) for _ in range(r.choice([1, 1, 2, 3])))
    after = r.choice(["", "{% for y in z %}[{{ y }}]{% endfor %}", "{{ z | size }}", "{% if z %}1{% endif %}{% if z == empty %}2{% endif %}"])
    return f"{{% assign z = doc.x | {filters} %}}{{{{ z }}}}{after}", {"id": 1, "x": x, "any": scalar(r), "list": items(r)}


def path(r, names):
    out = r.choice(names) if names and r.random() < 0.5 else "doc"
    for _ in range(r.choice([1, 1, 2, 3]) if out == "doc" else r.choice([0, 0, 1])):
        key = r.choice(["a", "b", "c", "d-e", "a", "b", "size", "first", "last", "index", "nope"])
        out += r.choice([f".{key}", f".{key}", f".{key}", f"['{key}']", f"[{r.choice([0, 1, -1, 9])}]", f"[{r.choice(['doc.a', 'doc.id', 'x', 'nil', '1.5'])}]"])
    return out


def expression(r, names):
    return r.choice([path(r, names), path(r, names), literal(scalar(r)), r.choice(["empty", "blank", "+4", "007"])])


def output(r, names):
    return expression(r, names) + "".join(f" | {filter_(r, list(FILTERS))}" for _ in range(r.choice([0, 0, 1, 2])))


def condition(r, names):
    one = lambda: expression(r, names) + (f" {r.choice(['==', '!=', '<', '>', '<=', '>=', '<>', 'contains'])} {expression(r, names)}" if r.random() < 0.7 else "")
    return one() + "".join(f" {r.choice(['and', 'or'])} {one()}" for _ in range(r.choice([0, 0, 1, 2])))


def body(r, names, depth):
    return "".join(node(r, names, depth) for _ in range(r.choice([1, 1, 2, 3])))


def tag(r, text):
    return f"{{%{r.choice(['', '', '', '-'])} {text} {r.choice(['', '', '', '-'])}%}}"


def node(r, names, depth):
    """A random part of a template. `names` are the variables that there may be besides the document."""
    inner = lambda *more: body(r, names + list(more), depth + 1)
    over = lambda: r.choice([path(r, names), path(r, names), f"(1..{r.choice(['3', 'doc.a', '0'])})", f"({expression(r, names)}..{expression(r, names)})"])
    otherwise = lambda: tag(r, "else") + inner() if r.random() < 0.4 else ""
    limits = lambda *all_: "".join(f" {x}:{r.choice(['1', '2', '0', '-1', 'doc.id', '9'])}" for x in all_ if r.random() < 0.2)
    simple = [
        lambda: f"{{{{ {output(r, names)} {r.choice(['', '', '-'])}}}}}",
        lambda: r.choice([" ", "\n", "x", "é, ", "} }", "{ %", " - \n "]),
        lambda: tag(r, f"assign {r.choice('xyz')} = {output(r, names)}"),
        lambda: tag(r, f"cycle {r.choice(['', 'g: '])}{', '.join(expression(r, names) for _ in range(r.randint(1, 3)))}"),
        lambda: tag(r, r.choice(["increment x", "decrement c", "break", "continue", "include 'p'", "render doc.a, x: 1", "zork a", "else"])),
    ]
    blocks = [
        lambda: tag(r, f"if {condition(r, names)}") + inner() + (tag(r, f"elsif {condition(r, names)}") + inner() if r.random() < 0.3 else "") + otherwise() + tag(r, "endif"),
        lambda: tag(r, f"unless {condition(r, names)}") + inner() + otherwise() + tag(r, "endunless"),
        lambda: tag(r, f"for x in {over()}{limits('limit', 'offset')}{r.choice(['', '', ' reversed'])}") + inner("x", "forloop") + otherwise() + tag(r, "endfor"),
        lambda: tag(r, f"tablerow y in {over()}{limits('cols', 'limit', 'offset')}") + inner("y", "tablerow") + tag(r, "endtablerow"),
        lambda: tag(r, f"case {expression(r, names)}") + "".join(tag(r, f"when {expression(r, names)}{r.choice([' or ', ', '])}{expression(r, names)}") + inner() for _ in range(2)) + otherwise() + tag(r, "endcase"),
        lambda: tag(r, "capture z") + inner() + tag(r, "endcapture") + "{{ z }}",
        lambda: tag(r, "ifchanged") + inner() + tag(r, "endifchanged"),
        lambda: (lambda w: f"{{% {w} %}}{inner()}{{% end{w} %}}")(r.choice(["comment", "raw"])),
    ]
    return r.choices(simple, [8, 2, 2, 1, 1])[0]() if depth > 3 or r.random() < 0.55 else r.choice(blocks)()


def tree(r):
    text = body(r, [], 0)
    if r.random() < 0.15:
        at = r.randrange(len(text) + 1)
        text = r.choice([text[:at] + text[at + r.choice([1, 2, 4]):], text[:at] + r.choice(list("{}%|:,'\"()[] -=é1.") + [".."]) + text[at:]])
    return text, {"id": 1, **{k: value(r) for k in ["a", "b", "c", "d-e"] if r.random() < 0.9}}


def date(r):
    number = lambda low, high, wrong: f"{r.randint(low, high) if r.random() < 0.97 else wrong:02}"
    time = f"{number(0, 23, 24)}:{number(0, 59, 60)}:{number(0, 59, 60)}"
    year = r.choice(["", "", "", "", "", "-", "+"]) + f"{r.choice([r.randint(1900, 2100), r.randint(0, 9999), 2020, 1900, 0]):04}"
    month, day, name = number(1, 12, 13), number(1, 31, 32), r.choice(MONTHS)
    text = r.choice([
        f"{year}-{month}-{day} {time}", f"{year}-{month}-{day} {time}.{r.randrange(10 ** r.choice([1, 3, 9, 12]))}", f"{day} {name} {year} {time}", f"{day} {name[:3]} {year} {time}",
        f"{month}/{day}/{year} {time}", f"Tue {name[:3]} {int(day)} {time} {year}", str(r.randint(-(10 ** r.randint(1, 16)), 10 ** r.randint(1, 16))), f"{year}-{month}-{day}",
    ]) + r.choice(["", "", " +0000", " -0330", " +1400", " -0030", " +1960", " +2000", "+0100"])
    if r.random() < 0.05:
        at = r.randrange(len(text))
        text = text[:at] + r.choice(["", " ", "é", "-", "1"]) + text[at + 1:]
    form = "".join(r.choice(["", " ", "é", "-"]) + "%" + "".join(r.choice("-_0^#") for _ in range(r.choice([0, 0, 1, 2]))) + r.choice(["", "", "", "2", "5", "12", "25"]) + r.choice(["", "", "", "E", "O"])
                   + r.choice(list("YCymdewuUWGgVjHkIlMSsbhBaApPFvRDxTXrc%ntLNzZ") + [":z", "::z", ":x", "q", ""]) for _ in range(r.randint(1, 3)))
    return "{{ doc.x | date: doc.form }}", {"id": 1, "x": text, "form": form}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("meilisearch")
    parser.add_argument("sic")
    parser.add_argument("--count", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--kind", choices=["trees", "chains", "dates"])
    options = parser.parse_args()
    r = random.Random(options.seed)
    folder = tempfile.mkdtemp()
    old, new = both.Server(options.meilisearch, f"{folder}/meilisearch"), both.Server(options.sic, f"{folder}/sic")
    made, differ = collections.Counter(), 0

    def fill(server, template, document):
        status, answer = server.ask("POST", "/render-template", {"template": {"kind": "inlineDocumentTemplate", "inline": template}, "input": {"kind": "inlineDocument", "inline": document}})
        return status, answer["rendered"] if status == 200 else answer["message"]

    try:
        for _ in range(options.count):
            template, document = {"trees": tree, "chains": chain, "dates": date}[options.kind or r.choice(["trees", "chains", "dates"])](r)
            new_answer = fill(new, template, document)
            if "Too many turns" in new_answer[1]:
                # Meilisearch would take memory for all of them.
                made["too long"] += 1
                continue
            old_answer = fill(old, template, document)
            if old_answer[0] == 500:
                made["crashes in Meilisearch"] += 1
            elif old_answer == new_answer:
                made["texts" if old_answer[0] == 200 else "errors"] += 1
            elif sorted(old_answer[1]) == sorted(new_answer[1]) and "sort" not in template or any(fill(old, template, document) != old_answer for _ in range(6)):
                # The members of an object, or of `forloop`, come in a random order.
                made["in another order"] += 1
            else:
                differ += 1
                print(f"--- {template!r}\n  document    {json.dumps(document, ensure_ascii=False)}\n  meilisearch {old_answer}\n  sic         {new_answer}")
    except OSError:
        sys.exit(f"A server ended with {template!r} and {json.dumps(document, ensure_ascii=False)}")
    finally:
        old.stop()
        new.stop()
    shutil.rmtree(folder)
    print(f"{options.count} templates, {differ} differ. {', '.join(f'{n} {k}' for k, n in made.items())}")


if __name__ == "__main__":
    main()
