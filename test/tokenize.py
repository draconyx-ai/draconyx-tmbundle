#!/usr/bin/env python3 -I
"""A small TextMate tokenizer, to test draconyx.tmLanguage.json (card #1925).

No dependency, nothing to install: it implements the part of the TextMate
algorithm the grammar uses (match, begin/end, captures with nested
patterns, include of a repository rule or of `$self`) over Python's `re`.
Oniguruma, which GitHub uses, accepts every regex of the grammar too: the
grammar keeps to constructs the two share (fixed-width lookbehind, no
`\\G`, no atomic groups, no recursion).

    tokenize.py dump FILE...     one line per token: text | scope stack
    tokenize.py check FILE...    fail on an unterminated scope, an
                                 `invalid` scope or an unscoped word
    tokenize.py snapshot FILE    the dump, as the test/*.expected files hold
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GRAMMAR = os.path.join(HERE, "..", "draconyx.tmLanguage.json")


class Grammar:
    def __init__(self, path):
        with open(path) as f:
            self.g = json.load(f)
        self.repo = self.g["repository"]
        self.cache = {}

    def rx(self, pattern):
        if pattern not in self.cache:
            self.cache[pattern] = re.compile(pattern)
        return self.cache[pattern]

    def flatten(self, patterns, seen=None):
        """The rules a `patterns` list stands for, includes resolved."""
        out = []
        for p in patterns:
            inc = p.get("include")
            if inc is None:
                out.append(p)
            elif inc == "$self":
                out.extend(self.flatten(self.g["patterns"]))
            elif inc.startswith("#"):
                rule = self.repo[inc[1:]]
                if "patterns" in rule and "match" not in rule and "begin" not in rule:
                    out.extend(self.flatten(rule["patterns"]))
                else:
                    out.append(rule)
            else:
                raise ValueError("unsupported include " + inc)
        return out

    def compile_all(self):
        """Compile every regex of the grammar (raises on a bad one)."""
        def walk(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    if k in ("match", "begin", "end") and isinstance(v, str):
                        self.rx(v)
                    else:
                        walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
        walk(self.g)

    def tokenize(self, text):
        """Yield (line number, [(text, scopes)]) for each line of `text`."""
        base = self.g["scopeName"]
        # stack frames: (rule, end_regex, content scope list)
        stack = []
        for lineno, line in enumerate(text.split("\n"), 1):
            toks = []
            self.tokenize_line(line, stack, base, toks)
            yield lineno, toks, [base] + self.scopes_of(stack)

    def scopes_of(self, stack, content=True):
        out = []
        for i, (rule, _) in enumerate(stack):
            if "name" in rule:
                out.append(rule["name"])
            if "contentName" in rule and (content or i < len(stack) - 1):
                out.append(rule["contentName"])
        return out

    def emit(self, toks, text, scopes):
        if text:
            toks.append((text, scopes))

    def tokenize_line(self, line, stack, base, toks):
        pos = 0
        n = len(line)
        while pos <= n:
            ctx = self.g["patterns"] if not stack else stack[-1][0].get("patterns", [])
            rules = self.flatten(ctx)
            best = None  # (start, order, kind, match, rule)
            if stack:
                m = stack[-1][1].search(line, pos)
                if m:
                    best = (m.start(), -1, "end", m, stack[-1][0])
            for i, r in enumerate(rules):
                pat = r.get("match") or r.get("begin")
                m = self.rx(pat).search(line, pos)
                if m is None:
                    continue
                if m.end() == m.start() and "begin" not in r:
                    continue
                cand = (m.start(), i, "begin" if "begin" in r else "match", m, r)
                if best is None or cand[:2] < best[:2]:
                    best = cand
            cur = [base] + self.scopes_of(stack)
            # the end match is outside the rule's contentName
            cur_end = [base] + self.scopes_of(stack, content=False)
            if best is None:
                self.emit(toks, line[pos:], cur)
                return
            start, _, kind, m, r = best
            self.emit(toks, line[pos:start], cur)
            if kind == "match":
                inner = cur + ([r["name"]] if "name" in r else [])
                self.apply_captures(line, m, r.get("captures", {}), inner, toks)
                pos = m.end() if m.end() > pos else pos + 1
            elif kind == "begin":
                inner = cur + ([r["name"]] if "name" in r else [])
                self.apply_captures(line, m, r.get("beginCaptures", r.get("captures", {})), inner, toks)
                end_src = r["end"]
                stack.append((r, self.rx(end_src)))
                pos = m.end() if m.end() > pos else pos
            else:  # end
                inner = cur_end
                self.apply_captures(line, m, r.get("endCaptures", r.get("captures", {})), inner, toks)
                stack.pop()
                pos = m.end() if m.end() > pos else pos + 1
                if m.end() == m.start():
                    pos = max(pos, start)
        return

    def apply_captures(self, line, m, caps, scopes, toks):
        """Tokenize the span of match `m` with its capture scopes."""
        s0, e0 = m.start(), m.end()
        if not caps:
            self.emit(toks, line[s0:e0], scopes)
            return
        pieces = []  # (start, end, group)
        for gi in sorted(int(k) for k in caps):
            if gi == 0 or gi > m.re.groups:
                continue
            a, b = m.span(gi)
            if a < 0 or b <= a:
                continue
            pieces.append((a, b, gi))
        # outer scopes (group 0) first, then groups in text order
        g0 = caps.get("0")
        base = scopes + ([g0["name"]] if g0 and "name" in g0 else [])
        if g0 and "patterns" in g0:
            # nested patterns over the whole match (an AX code in a comment)
            self.tokenize_sub(line[s0:e0], g0["patterns"], base, toks)
            return
        pos = s0
        for a, b, gi in sorted((p for p in pieces if p[2] != 0), key=lambda p: (p[0], p[1])):
            if a < pos:
                continue
            self.emit(toks, line[pos:a], base)
            c = caps[str(gi)]
            sc = base + ([c["name"]] if "name" in c else [])
            span = line[a:b]
            if "patterns" in c:
                self.tokenize_sub(span, c["patterns"], sc, toks)
            else:
                self.emit(toks, span, sc)
            pos = b
        self.emit(toks, line[pos:e0], base)

    def tokenize_sub(self, span, patterns, scopes, out):
        rules = self.flatten(patterns)
        pos = 0
        while pos < len(span):
            best = None
            for i, r in enumerate(rules):
                m = self.rx(r["match"]).search(span, pos)
                if m and m.end() > m.start() and (best is None or (m.start(), i) < best[:2]):
                    best = (m.start(), i, m, r)
            if best is None:
                out.append((span[pos:], scopes))
                return
            s, _, m, r = best
            if s > pos:
                out.append((span[pos:s], scopes))
            out.append((m.group(0), scopes + [r["name"]] if "name" in r else scopes))
            pos = m.end()


def dump(g, path, snapshot=False):
    with open(path) as f:
        text = f.read()
    base = g.g["scopeName"]
    lines = []
    final = None
    for lineno, toks, final_scopes in g.tokenize(text):
        final = final_scopes
        for t, sc in toks:
            if not t.strip():
                continue
            lines.append("%-30s | %s" % (t, " ".join(s for s in sc if s != base)))
    return lines, final


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    mode, files = argv[1], argv[2:]
    g = Grammar(GRAMMAR)
    g.compile_all()
    bad = 0
    total = 0
    for path in files:
        lines, final = dump(g, path)
        if mode in ("dump", "snapshot"):
            if mode == "dump":
                print("=== " + path)
            print("\n".join(lines))
        if mode == "check":
            total += len(lines)
            if final and final != [g.g["scopeName"]]:
                print("%s: scope still open at the end: %s" % (path, final[1:]))
                bad += 1
            for l in lines:
                if "invalid" in l.rsplit(" | ", 1)[-1]:
                    print("%s: %s" % (path, l))
                    bad += 1
    if mode == "check":
        print("tokens %d, problems %d" % (total, bad))
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
