"""Regime-Regler 0..100: bestimmt, wie viel Risiko der Markt gerade verdient."""
from . import fmt, indicators as ind

GEWICHT = {"Trend": 30, "Marktbreite": 30, "Volatilität": 15, "Kreditaufschläge": 15, "Zinskurve": 10}


def breite01(b50, b200):
    f = lambda x: min(1.0, max(0.0, (x - 0.3) / 0.4))
    return 0.5 * f(b50) + 0.5 * f(b200)


def stufe(score, cfg):
    for grenze, mult, name in cfg["regime"]["levels"]:
        if score >= grenze:
            return float(mult), name
    return 0.0, "risk-off"


def bewerten(bench_d, b50, b200, makro, cfg):
    c = bench_d["close"].iloc[-1]
    trend_txt = (f"Markt-ETF {'über' if c > bench_d['sma200'].iloc[-1] else 'unter'} SMA200, "
                 f"SMA200 {'steigt' if bench_d['sma200_stg'].iloc[-1] > 0 else 'fällt'}, "
                 f"{'über' if c > bench_d['sma50'].iloc[-1] else 'unter'} SMA50")
    teile = {"Trend": (float(ind.trend01(bench_d).iloc[-1]), trend_txt),
             "Marktbreite": (breite01(b50, b200),
                             f"{fmt.zahl(100 * b50, 0)} % über SMA50, {fmt.zahl(100 * b200, 0)} % über SMA200")}
    teile.update(makro)
    gw = sum(GEWICHT[k] for k in teile)
    score = 100 * sum(GEWICHT[k] * teile[k][0] for k in teile) / gw
    mult, name = stufe(score, cfg)
    return {"score": round(score), "stufe": name, "faktor": mult,
            "teile": {k: {"wert": round(100 * v[0]), "text": v[1]} for k, v in teile.items()},
            "fehlend": [k for k in GEWICHT if k not in teile]}
