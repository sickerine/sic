import json, statistics as st, sys
d = json.load(open(sys.argv[1])); p = d["programs"]; q = d["searches"]; n = len(q); print(d["processor"])
g = lambda name, e: [st.median(x) for x in p[name][e]]
E = ["instructions", "branch misses", "loads from L3", "loads from memory"]
def solve(A, y):
    m = len(A[0]); M = [[sum(r[i] * r[j] for r in A) for j in range(m)] + [sum(r[i] * v for r, v in zip(A, y))] for i in range(m)]
    for i in range(m):
        k = max(range(i, m), key=lambda k: abs(M[k][i])); M[i], M[k] = M[k], M[i]
        for r in range(m):
            if r != i: f = M[r][i] / M[i][i]; M[r] = [a - f * b for a, b in zip(M[r], M[i])]
    return [M[i][m] / M[i][i] for i in range(m)]
for name in ("base", "walk-loops"):
    cols = [g(name, e) for e in E]; y = g(name, "cycles"); w = [1 / max(v, 1) for v in y]; A = [[c[i] * w[i] for c in cols] + [w[i]] for i in range(n)]; c = solve(A, [v * u for v, u in zip(y, w)])
    s = [sum(col) for col in cols]; total = sum(y); fit = [sum(a * b for a, b in zip([col[i] for col in cols] + [1], c)) for i in range(n)]; off = st.median(abs(f / v - 1) for f, v in zip(fit, y))
    print(f"{name}: cycles for each: " + ", ".join(f"{e} {k:.2f}" for e, k in zip(E, c)) + f", each search {c[-1] / 1e3:.0f} thousand; off by {100 * off:.0f}% in the middle"); print("   shares of the cycles: " + ", ".join(f"{e} {100 * k * t / total:.0f}%" for e, k, t in zip(E, c, s)) + f", fixed {100 * c[-1] * n / total:.0f}%")
b, w = g("base", "cycles"), g("walk-loops", "cycles"); bi, wi = g("base", "instructions"), g("walk-loops", "instructions"); aa = g("base-again", "cycles")
print("cycles a search, walk-loops against base: median", f"{100 * (st.median(x / y for x, y in zip(w, b)) - 1):+.1f}%", " base again", f"{100 * (st.median(x / y for x, y in zip(aa, b)) - 1):+.1f}%", " instructions", f"{100 * (st.median(x / y for x, y in zip(wi, bi)) - 1):+.1f}%")
o = sorted(range(n), key=lambda i: b[i]); 
for a, z, t in ((0, 100, "cheaper half"), (100, 180, "next 80"), (180, 200, "dearest 20")):
    k = o[a:z]; S = lambda e, name="base": sum(g(name, e)[i] for i in k); print(f"{t:13} cycles {S('cycles') / 1e6:7.0f} M, instr/cycle {S('instructions') / S('cycles'):.2f}, per 1000 instr: branch misses {1000 * S('branch misses') / S('instructions'):.2f}, L2 {1000 * S('L2 misses') / S('instructions'):.2f}, memory {1000 * S('loads from memory') / S('instructions'):.2f}; walk-loops cycles {100 * (S('cycles', 'walk-loops') / S('cycles') - 1):+.1f}% instr {100 * (S('instructions', 'walk-loops') / S('instructions') - 1):+.1f}%")
