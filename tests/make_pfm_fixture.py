"""Rebuild the Mt. Clemens block of the 239 PM EST Tue Dec 15 2026 PFMDTX with fixed-width columns,
from the values in the real product, to test the column parser."""
def row(label, cells, ncol, pos):
    line = [" "] * (pos[-1] + 3)
    line[:len(label)] = list(label)
    for k, v in cells.items():
        v = str(v); end = pos[k] + 2
        line[end - len(v):end] = list(v)
    return "".join(line).rstrip()

def table3():
    pos = [15 + 3 * k for k in range(22)]
    U = "21 00 03 06 09 12 15 18 21 00 03 06 09 12 15 18 21 00 03 06 09 12".split()
    E = "16 19 22 01 04 07 10 13 16 19 22 01 04 07 10 13 16 19 22 01 04 07".split()
    full = lambda vals: {k: v for k, v in enumerate(vals.split())}
    at = lambda ks, vals: dict(zip(ks, vals.split()))
    L = ["Date           12/15/26      Wed 12/16/26            Thu 12/17/26            Fri",
         row("EST 3hrly", dict(enumerate(E)), 22, pos), row("UTC 3hrly", dict(enumerate(U)), 22, pos), "",
         row("Min/Max", at([5, 9, 13, 17, 21], "22 35 18 36 26"), 22, pos),
         row("Temp", full("34 30 28 27 24 23 28 34 34 27 24 21 20 22 30 35 35 32 31 30 27 27"), 22, pos),
         row("Dewpt", full("28 25 24 22 21 20 24 27 27 22 19 16 15 18 26 30 31 30 29 28 26 25"), 22, pos),
         row("Wind spd", full("6 4 4 4 4 4 5 8 6 5 5 4 3 4 6 9 6 3 3 3 4 5"), 22, pos),
         row("Wind gust", {15: 19}, 22, pos),
         row("PoP 12hr", at([5, 9, 13, 17, 21], "5 0 10 20 20"), 22, pos),
         row("QPF 12hr", at([5, 9, 13, 17, 21], "0 0 0 0.02 0.01"), 22, pos),
         row("Snow 12hr", at([5, 9, 13], "00-00 00-00 00-00"), 22, pos),
         row("Rain", {19: "S"}, 22, pos),
         row("Snow", at([14, 15, 16, 17, 18, 19], "S S S S S S"), 22, pos), "", ""]
    return L

def table6():
    pos, p = [], 15
    for k in range(18):
        if k in (2, 6, 10, 14): p += 2
        pos.append(p); p += 3
    U = "18 00 06 12 18 00 06 12 18 00 06 12 18 00 06 12 18 00".split()
    E = "13 19 01 07 13 19 01 07 13 19 01 07 13 19 01 07 13 19".split()
    odd = list(range(1, 18, 2))
    return ["Date           12/18  Sat 12/19/26  Sun 12/20/26  Mon 12/21/26  Tue 12/22/26",
            row("EST 6hrly", dict(enumerate(E)), 18, pos), row("UTC 6hrly", dict(enumerate(U)), 18, pos), "",
            row("Max/Min", dict(zip(odd, "35 24 35 25 39 28 41 31 48".split())), 18, pos),
            row("Temp", dict(enumerate("35 29 28 25 34 29 29 28 37 36 33 30 39 36 36 35 45 45".split())), 18, pos),
            row("PoP 12hr", dict(zip(odd, "0 0 0 20 30 5 5 5 20".split())), 18, pos), ""]

head = ["\x01", "007", "FOUS53 KDTX 151939", "PFMDTX", "", "Point Forecast Matrices",
        "National Weather Service Detroit/Pontiac MI", "239 PM EST Tue Dec 15 2026", "",
        "MIZ070-160915-", "Mt. Clemens-Macomb MI", "42.61N  82.83W Elev. 577 ft", "239 PM EST Tue Dec 15 2026", ""]
open("tests/fixtures/pfm_dtx.txt", "w").write("\n".join(head + table3() + table6() + ["$$", "\x03"]))
print("\n".join(table3()[:6]))
