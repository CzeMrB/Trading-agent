# Trading-Agent (Cloud, läuft über GitHub Actions)

Ablauf bei jedem Lauf: Markt-Momentum der Indizes, Branchen-ETFs gegen Markt, Einzelaktien mit Turnaround/Ausbruch/Ichimoku/Stochastik, Gegenprüfung mit Makrodaten (FRED), optional Fundamentaldaten, dann Telegram-Alert.

## Einrichtung
1. Neues privates GitHub-Repository anlegen und diese Dateien hochladen.
2. Unter Settings > Secrets and variables > Actions drei Secrets anlegen: EODHD_KEY, TELEGRAM_TOKEN, TELEGRAM_CHAT_ID.
3. Telegram: Bot über @BotFather anlegen (liefert den Token), dem Bot eine Nachricht schreiben, die Chat-ID über @userinfobot herausfinden.
4. Unter Actions den Workflow "scan" einmal manuell starten (Run workflow) und das Log prüfen.

## Anpassen
- config.yaml: Schwellen für Markt, Branche, Signale, Makro, Fundamentaldaten.
- universe.csv: Aktienliste mit Markt und Branchen-ETF. Ohne Branchen-ETF wird gegen den Markt verglichen.
- Symbole in config.yaml (EXS1.XETRA, EXS3.XETRA) und universe.csv vor dem ersten Lauf bei EODHD prüfen.

## Lokaler Test
    pip install -r requirements.txt
    EODHD_KEY=... python -m agent.scan

## Noch nicht geprüft
Abruf von EODHD, FRED und Telegram ist nur offline mit Probedaten getestet. Die Makrodaten sind US-lastig, für DAX-Werte ist das nur ein grober Filter. Die Fundamentaldaten-Feldnamen bitte einmal gegen echte Antworten prüfen.
