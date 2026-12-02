def zahl(x, n=2):
    if x is None or x != x:
        return "–"
    return f"{x:,.{n}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def eur(x, n=2):
    return "–" if x is None or x != x else zahl(x, n) + " €"


def pct(x, n=1, vorzeichen=True):
    if x is None or x != x:
        return "–"
    s = zahl(100 * x, n)
    return ("+" + s if vorzeichen and x > 0 else s) + " %"
