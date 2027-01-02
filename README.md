# Lynkeus

Arbeitet wie ein Profi von oben nach unten, alle Beträge in Euro:

1. **Regime** (0–100) aus Trend des Markt-ETF, Marktbreite, Volatilität, Kreditaufschlägen und Zinskurve, getrennt für Deutschland und die USA. Das Regime bestimmt den Risiko-Faktor (stark 1,0 · neutral 0,5 · schwach 0,25 nur Note A · risk-off keine Alerts).
2. **Relative Stärke**: Sektoren und Aktien werden gerankt, nur die Spitze geht weiter.
3. **Universum und Watchlist**: Indexmitglieder von DAX, MDAX, SDAX, S&P 500, Nasdaq-100 und Dow, bereinigt nach Kurs, Umsatz und Datenqualität. Fundamentaldaten (0–10 Punkte) sortieren schwache Werte aus.
4. **Setup und Auslöser**: Ein Alert kommt nur bei einer Kombination, die unter `signals: pairs` in config.yaml steht (derzeit nur Trendfortsetzung + Ausbruch), außerhalb der Sperrfrist vor Quartalszahlen.
5. **Handelsplan**: Einstieg, Stop (ATR oder Swing-Tief), Stückzahl nach Depotgröße und Risiko. Mit `plan: exit: nachgezogen` folgt der Stop dem Kurs (3 ATR unter dem höchsten Schlusskurs), mit `exit: ziel` gilt ein festes Ziel bei 2,5R.
6. **Depotsteuerung**: offenes Risiko aller Positionen höchstens 4 % des Depots, je Branche höchstens 2 % und höchstens 25 % des Depots investiert (`depot:` in config.yaml). Die stärksten Aktien kommen zuerst.
7. **Journal**: jeder Alert wird automatisch bis Stop oder Ziel verfolgt (ohne Grenze für die Haltedauer) und in R ausgewertet. Freitags kommt eine Wochenbilanz.

Das Papierdepot wurde am 29.12.2026 neu gestartet. Die Trades nach den alten Regeln liegen unter `data/archiv/`.

## Euro-Länder (nur Beobachtung)
Region `EURO` in config.yaml: Leitindizes von Frankreich, den Niederlanden, Italien, Spanien, Belgien, Finnland und Portugal, mit denselben Regeln für Sektoren und Watchlist. `nur_watchlist: true` heißt: keine Alerts, keine Telegram-Nachricht, keine Käufe im Autodepot oder Momentum-Depot, nicht im Backtest. Der Lauf um 17:30 UTC nimmt Deutschland und die Euro-Länder zusammen. Im manuellen Depot sind die Aktien kaufbar, das Risiko richtet sich nach der Marktlage der Euro-Länder.

## Datenquellen (kostenlos)
- Kurse und Fundamentaldaten: Yahoo Finance über die Bibliothek yfinance (inoffiziell, für den privaten Gebrauch, kann zeitweise gedrosselt werden)
- Indexlisten: Wikipedia, wöchentlich
- Makrodaten: FRED
- Optional: `data: provider: eodhd` in config.yaml nutzt stattdessen einen bezahlten EODHD-Plan.

## Einmalig einrichten
- `config.yaml`: Depotgröße (`size_eur`) und Risiko je Trade (`risk_pct`) auf deine Werte setzen.
- Secrets: `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID` (`EODHD_KEY` nur bei EODHD).

## Workflow „scan“ von Hand starten (Actions → scan → Run workflow)
- `check`: zeigt für einzelne Werte, was die Datenquelle liefert und wie der Agent es liest.
- `universe`: lädt die Indexlisten neu (sonst automatisch wöchentlich).
- `scan`: der tägliche Lauf (automatisch werktags 17:30 UTC Deutschland, 22:30 UTC USA).
- `backtest`: testet die Regeln auf Kursen ab 2005, Ergebnis per Telegram und in der App.

## Fonds (13F), Zusatzansicht
- Secret `SEC_CONTACT` (E-Mail-Adresse) anlegen, dann Workflow mit Modus `fonds` starten. Danach läuft er nach jeder 13F-Frist selbst.
- Fondsliste in `agent/fonds.csv`, Ergebnis in `docs/fonds.json`, Seite `docs/fonds.html`. Ändert keine Signale.
- Die Meldungen stehen in Dollar. Umgerechnet wird mit dem Referenzkurs der EZB am Quartalsende. Ist er nicht zu bekommen, bleiben die Beträge in Dollar und tragen das Dollarzeichen.

## News, Zusatzansicht
- `agent/news.py` holt mehrmals täglich Schlagzeilen (Workflow „news“), Ergebnis in `docs/news.json`, Seite `docs/news.html`. Ändert keine Signale.
- `agent/aktien.py` fasst für den Reiter „Meine Aktien“ neue Firmenmeldungen (SEC 8-K, EQS, eigene Feeds) je Aktie zusammen, Ergebnis in `docs/aktien.json`. Die Datei enthält alle handelbaren Aktien mit Neuigkeiten; das manuelle Depot wird nur im Browser abgeglichen.
- `agent/themen.py` lässt eine KI alle Rubriken prüfen und kurz auf Deutsch betiteln (jeder Lauf) und stellt einmal am Tag die „Themen des Tages“ zusammen. Braucht das Secret `ANTHROPIC_API_KEY` (kostenpflichtig, geschätzt rund 1 € im Monat). Ohne den Schlüssel gelten feste Regeln.
- Gezeigt werden nur Überschrift, Quelle und Link. Axios, Reuters, Bloomberg, finanzen.net, Seeking Alpha und Der Standard stehen nur als Link da, weil ihre Feeds gesperrt, eingestellt oder nur privat nutzbar sind.
- Insiderkäufe kommen aus den Form-4-Meldungen der SEC und brauchen das Secret `SEC_CONTACT`.

## Zwischenstände
Workflow `live` holt etwa alle 15 Minuten Aktienkurse für Europa und die USA (zu Börsenzeiten) sowie Indizes, Rohstoffe und Bitcoin (auch nachts, am Wochenende stündlich). Er legt sie als `live.json` auf den Zweig `live` (wird jedes Mal überschrieben). Nur Anzeige: Signale, Stops und Buchungen rechnen weiter mit dem Tagesschluss. `docs/live.js` liest die Datei für alle Seiten.

## Manuelles Depot
Aktie und Kaufzeitpunkt wählt der Nutzer, alles andere folgt den Regeln des Autodepots aus config.yaml: Stückzahl aus dem Risiko, Limits, nachgezogener Stop, automatischer Verkauf. Unterstützt nur `plan: exit: nachgezogen`.
- Die Buchungen liegen im Browser (localStorage), gerechnet wird in `docs/depot.js`. `agent/handel.py` liefert dazu bei jedem Lauf der Startseite `docs/handel.json` (Regeln, Risiko-Faktor, ATR) und fortlaufend `docs/tage/N.json` (neue Tageskerzen). Diese Dateien nicht löschen: Offene Positionen holen sich dort nach, was seit dem letzten Besuch passiert ist.
- Am Kauftag löst nur ein Schlusskurs unter dem Stop den Verkauf aus, weil offen ist, ob das Tagestief vor dem Kauf lag.
- `tests/test_handel.py` vergleicht die Rechnung im Browser mit `agent/journal.py`.

## Trendwechsel-Depot
Zweites Depot mit Käufen von Hand (`ta_wende` im Browser), für Swing-Trades. `agent/wende.py` füllt bei jedem Scan die Umkehr-Watchlist `docs/wende.json` (DE und US): Umkehrkerze an einer Unterstützung, relative Stärke und Fundamentaldaten wie im Autodepot, Werte in config.yaml unter `wende`. Der erste Stop liegt unter der Unterstützung und wird wie im manuellen Depot nachgezogen. Am Widerstand darüber wird nicht verkauft: Start- und Depotseite warnen nur, der Trade läuft weiter. Test mit alten Kursen: Workflow „scan“, Modus `umkehr` (`umkehr_test` prüft die Signale, `umkehr_ziel` den Ausstieg: Laufenlassen mit nachgezogenem Stop brachte mehr als der Verkauf am Widerstand).

## Mein Depot
Bildet die Positionen eines echten Kontos nach: Aus Wert und Plus/Minus in Prozent ergeben sich eingesetzter Betrag und Stückzahl, danach läuft der Wert mit den Kursen mit (`docs/echt.js`). Die Bestände liegen nur im Browser (localStorage `ta_echt`); der Link zum Übertragen trägt sie hinter dem `#`, das nie an einen Server geht. Der Chart einer Position nutzt `docs/lang/` (DAX, Dow Jones, Nasdaq-100 und die Werte aus `ECHT`). Werte außerhalb der Indizes stehen in `ECHT` in `agent/start.py` (Tagesstand in `docs/echt.json`, Zwischenstände im Workflow `live`).

## Signale
`docs/signale.js`: „Mein Depot“ hat je Position einen nachziehenden Stop nach den Regeln der anderen Depots (ab dem Tag des Eintragens), aber keinen Verkauf, nur ein Signal. Dazu ein Backtest (Halten gegen Stop, Wiedereinstieg beim Ausbruch), die Rubrik „Signale“ in den News mit allen Depots und ein Hinweis beim Öffnen. Alles rechnet im Browser.

## Aussehen
- `docs/stil.css` enthält Farben, Schriften und Bausteine für alle Seiten, hell und dunkel. Der Hintergrund heißt `--bg`. Grün und Rot stehen nur für Plus und Minus, der rote Punkt gehört zum Logo.
- `agent/branchen.py` teilt die Aktien der Heatmap in 20 Branchen ein, nach der genauen Yahoo-Branche. `branchen.csv` merkt sie sich, neue Aktien werden beim nächsten Lauf ergänzt. Ausnahmen stehen in `SONDER`. Nur Anzeige: Regeln und Depotlimits nutzen weiter die Spalte `sector` aus `universe.csv`.
- `docs/kopf.js` setzt Logo, Menü und Umschalter für hell und dunkel auf jede Seite und liefert gemeinsame Hilfen für Zahlen, Daten, Firmennamen und Branchen auf Deutsch.
- Bulle und Bär im Kopf zeigen die Stimmung: den Durchschnitt der Marktlage von DE und US aus `docs/stimmung.json`. `agent/stimmung.py` schreibt die Datei bei jedem Scan fort, mit dem Stand der letzten 260 Tage. Darunter steht der VIX auf einer Skala von 50 (Panik) bis 10 (ruhig): Tagesstand aus `agent/start.py`, Zwischenstände aus dem Workflow `live`. Nur Anzeige.
- Browser merken sich diese Dateien. Wer `stil.css`, `kopf.js`, `depot.js` oder `live.js` ändert, erhöht die Nummer hinter `?v=` auf allen Seiten. `tests/test_seiten.py` prüft, dass sie überall gleich ist.

## Dateien
- `data/journal.csv` Journal aller Alerts, `data/state.json` Sperrfristen
- `docs/index.html` Startseite, `docs/app.html` Watchlist, Aktienseiten und Depots, `docs/data.json` und `docs/backtest.json` ihre Daten

## Grenzen
Fundamental- und Makrofilter sind im Backtest nicht enthalten, und das Universum enthält nur heutige Indexmitglieder, was Backtest-Ergebnisse schönt. Alle Signale sind Filter und Pläne, keine Anlageberatung.

**Momentum-Depot** (`agent/momentum.py`, Werte in config.yaml unter `momentum`): Jeden Monat die bis zu 20 stärksten Aktien über zwölf Monate ohne den letzten. Je Branche und je Aktie gilt beim Kauf eine Obergrenze, ruhige Aktien bekommen mehr Geld als wilde. Gekauft wird nur mit Gewinnwachstum, steigenden Gewinnschätzungen und genug Handelsumsatz. Der Stop wird nachgezogen. Test mit alten Kursen: Workflow scan, Modus `momentum`; Gewinnwachstum und Schätzungen kann er nicht prüfen.
