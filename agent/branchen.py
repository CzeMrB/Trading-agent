"""Branchen der Heatmap: 20 Gruppen aus der genauen Yahoo-Branche („industry“) jeder Aktie.

Nur Anzeige. Regeln und Limits der Depots rechnen weiter mit der Spalte sector aus universe.csv.
branchen.csv merkt sich die Yahoo-Branche je Kürzel, geholt werden nur neue Aktien.
"""
import csv
import os
import time

from . import data

PFAD = "branchen.csv"
MAX_NEU = 80            # Abrufe je Lauf, damit Yahoo nicht sperrt; der Rest folgt beim nächsten Lauf

GRUPPEN = {
    "Software & IT": "Software - Application|Software - Infrastructure|Information Technology Services",
    "Halbleiter": "Semiconductors|Semiconductor Equipment & Materials",
    "Hardware & Elektronik": "Communication Equipment|Computer Hardware|Consumer Electronics|Electronic Components|"
                             "Electronics & Computer Distribution|Scientific & Technical Instruments",
    "Internet & Medien": "Advertising Agencies|Broadcasting|Electronic Gaming & Multimedia|Entertainment|"
                         "Internet Content & Information|Publishing",
    "Telekom": "Telecom Services",
    "Auto": "Auto Manufacturers|Auto Parts|Auto & Truck Dealerships|Recreational Vehicles",
    "Handel": "Internet Retail|Apparel Retail|Specialty Retail|Home Improvement Retail|Department Stores|"
              "Discount Stores|Grocery Stores|Food Distribution",
    "Mode & Luxus": "Apparel Manufacturing|Footwear & Accessories|Luxury Goods|Textile Manufacturing",
    "Nahrung & Haushalt": "Beverages - Brewers|Beverages - Non-Alcoholic|Beverages - Wineries & Distilleries|Confectioners|"
                          "Farm Products|Packaged Foods|Tobacco|Household & Personal Products|"
                          "Furnishings, Fixtures & Appliances|Education & Training Services",
    "Reisen & Freizeit": "Lodging|Resorts & Casinos|Restaurants|Travel Services|Gambling|Leisure",
    "Verkehr & Logistik": "Airlines|Airports & Air Services|Integrated Freight & Logistics|Marine Shipping|Railroads|"
                          "Rental & Leasing Services|Trucking|Infrastructure Operations",
    "Luftfahrt & Rüstung": "Aerospace & Defense",
    "Industrie": "Specialty Industrial Machinery|Farm & Heavy Construction Machinery|Electrical Equipment & Parts|Conglomerates|"
                 "Industrial Distribution|Tools & Accessories|Metal Fabrication|Pollution & Treatment Controls|"
                 "Waste Management|Consulting Services|Specialty Business Services|Staffing & Employment Services|"
                 "Security & Protection Services|Business Equipment & Supplies|Personal Services",
    "Bau & Immobilien": "Engineering & Construction|Building Products & Equipment|Building Materials|Residential Construction|"
                        "Real Estate Services|Real Estate - Development|Real Estate - Diversified|REIT - Diversified|"
                        "REIT - Healthcare Facilities|REIT - Hotel & Motel|REIT - Industrial|REIT - Mortgage|REIT - Office|"
                        "REIT - Residential|REIT - Retail|REIT - Specialty",
    "Chemie & Rohstoffe": "Agricultural Inputs|Aluminum|Chemicals|Coking Coal|Copper|Gold|Lumber & Wood Production|"
                          "Other Industrial Metals & Mining|Other Precious Metals & Mining|Paper & Paper Products|Silver|"
                          "Specialty Chemicals|Steel|Packaging & Containers",
    "Energie & Versorger": "Oil & Gas Drilling|Oil & Gas E&P|Oil & Gas Equipment & Services|Oil & Gas Integrated|"
                           "Oil & Gas Midstream|Oil & Gas Refining & Marketing|Thermal Coal|Uranium|Solar|"
                           "Utilities - Diversified|Utilities - Independent Power Producers|Utilities - Regulated Electric|"
                           "Utilities - Regulated Gas|Utilities - Regulated Water|Utilities - Renewable",
    "Banken & Finanzen": "Banks - Diversified|Banks - Regional|Asset Management|Capital Markets|Credit Services|"
                         "Financial Conglomerates|Financial Data & Stock Exchanges|Mortgage Finance",
    "Versicherungen": "Insurance - Diversified|Insurance - Life|Insurance - Property & Casualty|Insurance - Reinsurance|"
                      "Insurance - Specialty|Insurance Brokers",
    "Pharma & Biotech": "Biotechnology|Drug Manufacturers - General|Drug Manufacturers - Specialty & Generic",
    "Gesundheit": "Diagnostics & Research|Health Information Services|Healthcare Plans|Medical Care Facilities|Medical Devices|"
                  "Medical Distribution|Medical Instruments & Supplies|Pharmaceutical Retailers",
}
ZU_GRUPPE = {b: g for g, liste in GRUPPEN.items() for b in liste.split("|")}

# Hier passt die Yahoo-Branche nicht zum Geschäft (Yahoo-Kürzel)
SONDER = {k: g for g, liste in {
    "Energie & Versorger": "ENR.DE NDX1.DE NCH2.DE F3C.DE GEV BE",             # Windräder, Netze, Wasserstoff
    "Auto": "DTG.DE 8TRA.DE",                                                # Lkw-Hersteller
    "Banken & Finanzen": "ADYEN.AS NEXI.MI GPN FISV FIS CPAY JKHY",           # Zahlungsabwickler
    "Verkehr & Logistik": "UBER",
    "Reisen & Freizeit": "EVD.DE BVB.DE CWC.DE LYV TKO",                      # Konzerte, Sport, Fotobücher
    "Nahrung & Haushalt": "KWS.DE",
    "Industrie": "URI",
    "Software & IT": "NBIS",
}.items() for k in liste.split()}

# Ersatz, solange die genaue Branche fehlt: Sektor aus universe.csv
SEKTOR = {"Technology": "Software & IT", "Healthcare": "Gesundheit", "Financial Services": "Banken & Finanzen",
          "Real Estate": "Bau & Immobilien", "Energy": "Energie & Versorger", "Utilities": "Energie & Versorger",
          "Basic Materials": "Chemie & Rohstoffe", "Industrials": "Industrie", "Communication Services": "Internet & Medien",
          "Consumer Cyclical": "Handel", "Consumer Defensive": "Nahrung & Haushalt", "Automotive": "Auto"}


def laden(pfad=PFAD):
    if not os.path.exists(pfad):
        return {}
    return {z["symbol"]: z["branche"] for z in csv.DictReader(open(pfad, encoding="utf-8"))}


def _yahoo(ysym):
    import yfinance as yf
    return (yf.Ticker(ysym).info or {}).get("industry") or ""


def ergaenzen(symbole, pfad=PFAD, abruf=_yahoo, pause=0.3):
    """Yahoo-Branche fehlender Aktien nachladen und merken. Gibt {Yahoo-Kürzel: Branche} zurück."""
    bekannt = laden(pfad)
    fehlt = [y for y in dict.fromkeys(data.yahoo_symbol(s) for s in symbole) if y not in bekannt]
    neu = {}
    for y in fehlt[:MAX_NEU]:
        try:
            b = abruf(y)
        except Exception as e:
            print(f"  Branche {y}: {e.__class__.__name__}")
            if "RateLimit" in e.__class__.__name__:
                break
            continue
        if b:
            neu[y] = b
            if b not in ZU_GRUPPE:
                print(f"  Branche {y}: {b} ist keiner Gruppe zugeordnet")
        time.sleep(pause)
    if neu:
        bekannt.update(neu)
        with open(pfad, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["symbol", "branche"])
            w.writerows(sorted(bekannt.items()))
    if fehlt:
        print(f"Branchen: {len(neu)} von {len(fehlt)} fehlenden ergänzt")
    return bekannt


def gruppe(sym, bekannt, sektor=""):
    """Gruppe der Heatmap. Ohne Yahoo-Branche hilft der Sektor aus, sonst „Sonstige“."""
    y = data.yahoo_symbol(sym)
    return SONDER.get(y) or ZU_GRUPPE.get(bekannt.get(y, "")) or SEKTOR.get(sektor or "", "Sonstige")
