"""
Model portfoyun 15.04.2026'dan (10.000 $) beri tutulan eski islemleri.

Kaynak: "Model Portfolio.xlsx" (Long / Short sayfalari: tutar, maliyet, Final W/L,
kar). Tablo alis/satis tarihlerini tutmadigi icin tarihler tahminidir: giris =
15.04.2026'dan sonra maliyet fiyatinin gunluk fiyat araligina girdigi ilk gun,
cikis = maliyet x (1 + Final W/L) fiyatinin araliga girdigi ilk gun.

Alanlar
- tutar: pozisyonun USD buyuklugu (girdigi gun)
- fiyat: maliyet (pozisyonun islem gordugu para biriminde)
- cikis: kapanis tarihi; None = pozisyon hala acik
- kar: kapanan islemin portfoye kazandirdigi USD (short'ta fiyat dusunce +).
  Kapanan islemde kar None ise cikis gununun kapanis fiyatindan hesaplanir.
  Kapanmis islemlerde kar tablodaki gibi sabittir; gunluk yol fiyatlarla
  tahmin edilir, kapanis gununde kayitli kara esitlenir.
"""

L, S = "long", "short"

# (anahtar, ticker, borsa, yahoo, ad, yon, giris, cikis, tutar, fiyat, kar)
_HAM = [
    # --- kapanan long'lar
    ("NOW", "NOW", "NYSE", "NOW", "ServiceNow", L, "2026-04-15", "2026-04-27", 600, 90.25, 3.66),
    ("TTD", "TTD", "NASDAQ", "TTD", "The Trade Desk", L, "2026-04-15", "2026-05-08", 300, 22.17, -2.71),
    ("KRC", "KRC", "NYSE", "KRC", "Kilroy Realty", L, "2026-04-15", "2026-04-28", 1500, 29.47, 222.94),
    ("CHDN", "CHDN", "NASDAQ", "CHDN", "Churchill Downs", L, "2026-04-15", "2026-04-22", 600, 93.36, -23.52),
    ("LUV", "LUV", "NYSE", "LUV", "Southwest Airlines", L, "2026-04-15", "2026-04-23", 600, 41.55, -51.26),
    ("AESI-1", "AESI", "NYSE", "AESI", "Atlas Energy Solutions", L, "2026-04-15", "2026-04-22", 300, 12.21, 80.10),
    ("V", "V", "NYSE", "V", "Visa", L, "2026-04-15", "2026-07-28", 1200, 313.7, 212.30),
    ("SPT", "SPT", "NASDAQ", "SPT", "Sprout Social", L, "2026-04-15", "2026-08-07", 150, 5.52, 119.29),
    ("VOW3", "VOW3", "XETR", "VOW3.DE", "Volkswagen", L, "2026-04-15", "2026-04-23", 200, 107.57, -6.90),
    ("PATH", "PATH", "NYSE", "PATH", "UiPath", L, "2026-04-15", "2026-08-11", 150, 10.32, 82.41),
    # SharkNinja: 265.96 $ kapanis kari + 171.78 $ daha once gerceklesen kar
    ("SN", "SN", "NYSE", "SN", "SharkNinja", L, "2026-04-15", "2026-08-04", 600, 115.44, 437.74),
    ("CIFR", "CIFR", "NASDAQ", "CIFR", "Cipher Digital", L, "2026-04-15", "2026-04-17", 600, 18.07, 14.28),
    ("DOC", "DOC", "NYSE", "DOC", "Healthpeak Properties", L, "2026-04-16", "2026-04-28", 600, 17.29, -47.72),
    ("CRM", "CRM", "NYSE", "CRM", "Salesforce", L, "2026-04-16", "2026-08-27", 600, 182.14, 213.33),
    ("ADBE", "ADBE", "NASDAQ", "ADBE", "Adobe", L, "2026-04-16", "2026-06-15", 300, 247.18, -43.51),
    ("PGR", "PGR", "NYSE", "PGR", "Progressive Corp", L, "2026-04-16", "2026-04-24", 900, 203.69, -10.69),
    ("AMP", "AMP", "NYSE", "AMP", "Ameriprise Financial", L, "2026-04-16", "2026-08-04", 2000, 460.0, 413.17),
    ("BABA", "BABA", "NYSE", "BABA", "Alibaba", L, "2026-04-16", "2026-07-15", 500, 135.82, -64.75),
    ("BCO", "BCO", "NYSE", "BCO", "Brink's", L, "2026-04-16", "2026-04-28", 600, 111.02, -28.37),
    ("VICI", "VICI", "NYSE", "VICI", "VICI Properties", L, "2026-04-17", "2026-07-09", 1200, 28.99, -125.42),
    # tabloda tutar 300 $ ama kar 282.26 $ (%46.6) -> ~606 $'lik pozisyon
    ("HACK", "HACK", "AMEX", "HACK", "Amplify Cybersecurity ETF", L, "2026-04-17", "2026-07-15", 606.27, 78.57, 282.26),
    ("HAYW", "HAYW", "NYSE", "HAYW", "Hayward Holdings", L, "2026-04-17", "2026-05-04", 200, 15.26, -6.55),
    ("EBAY", "EBAY", "NASDAQ", "EBAY", "eBay", L, "2026-04-17", "2026-05-15", 300, 105.273, 28.00),
    ("EVLV", "EVLV", "NASDAQ", "EVLV", "Evolv Technologies", L, "2026-04-20", "2026-04-30", 600, 6.04, 118.71),
    ("GWIND", "GWIND", "BIST", "GWIND.IS", "Galata Wind", L, "2026-04-20", "2026-04-29", 300, 0.59, 40.68),
    ("AYI", "AYI", "NYSE", "AYI", "Acuity", L, "2026-04-21", "2026-05-12", 600, 299.08, -33.96),
    ("MA", "MA", "NYSE", "MA", "Mastercard", L, "2026-04-22", "2026-07-29", 800, 508.17, 96.57),
    ("CEG", "CEG", "NASDAQ", "CEG", "Constellation Energy", L, "2026-04-24", "2026-05-18", 500, 313.53, -76.56),
    ("UBER", "UBER", "NYSE", "UBER", "Uber", L, "2026-04-24", "2026-04-29", 600, 73.71, -3.46),
    ("TSM", "TSM", "NYSE", "TSM", "TSMC", L, "2026-04-28", "2026-05-14", 500, 392.36, 36.30),
    ("TW", "TW", "NASDAQ", "TW", "Tradeweb Markets", L, "2026-04-29", "2026-05-26", 900, 110.0, -53.59),
    ("ENR", "ENR", "NYSE", "ENR", "Energizer", L, "2026-04-29", "2026-05-13", 300, 18.695, -25.92),
    ("FDS", "FDS", "NYSE", "FDS", "FactSet", L, "2026-05-05", "2026-07-29", 600, 206.305, 245.33),
    ("MP", "MP", "NYSE", "MP", "MP Materials", L, "2026-05-18", "2026-07-13", 600, 57.37, -87.11),
    ("AMSC", "AMSC", "NASDAQ", "AMSC", "American Superconductor", L, "2026-06-11", "2026-06-22", 300, 33.22, 108.10),
    ("SPGI-1", "SPGI", "NYSE", "SPGI", "S&P Global", L, "2026-07-02", "2026-07-06", 600, 434.4, -0.44),
    # --- kapanan short'lar
    ("SBUX", "SBUX", "NASDAQ", "SBUX", "Starbucks", S, "2026-04-15", "2026-05-14", 1200, 98.72, -119.49),
    ("CNK", "CNK", "NYSE", "CNK", "Cinemark", S, "2026-04-15", "2026-08-03", 600, 30.0, -173.30),
    ("ASTS", "ASTS", "NASDAQ", "ASTS", "AST SpaceMobile", S, "2026-04-15", "2026-11-17", 300, 85.53, 204.67),
    ("DE", "DE", "NYSE", "DE", "Deere & Co", S, "2026-04-15", "2026-08-21", 200, 590.46, -21.08),
    ("GME", "GME", "NYSE", "GME", "GameStop", S, "2026-04-15", "2026-04-20", 300, 24.4086, 3.06),
    ("QBTS", "QBTS", "NASDAQ", "QBTS", "D-Wave Quantum", S, "2026-04-16", "2026-11-05", 300, 21.69, 165.56),
    ("CHRW", "CHRW", "NASDAQ", "CHRW", "C.H. Robinson", S, "2026-04-16", "2026-07-30", 200, 182.24, 40.87),
    ("SCHD", "SCHD", "AMEX", "SCHD", "Schwab US Dividend ETF", S, "2026-04-17", "2026-04-30", 1000, 30.91, -24.58),
    ("IONQ", "IONQ", "NYSE", "IONQ", "IonQ", S, "2026-04-17", "2026-10-14", 300, 46.09, 97.90),
    ("TSLA", "TSLA", "NASDAQ", "TSLA", "Tesla", S, "2026-04-17", "2026-04-27", 300, 400.62, 26.90),
    ("KODK", "KODK", "NYSE", "KODK", "Eastman Kodak", S, "2026-04-17", "2026-07-17", 200, 13.16, 84.04),
    ("INTC", "INTC", "NASDAQ", "INTC", "Intel", S, "2026-05-08", "2026-11-05", 600, 116.02, 313.76),
    ("HACKSAW", "HACK", "OMXSTO", "HACK.ST", "Hacksaw AB", S, "2026-10-12", "2026-10-28", 2000, 56.1, 224.39),
    # --- 15.12.2026'da o gunun kapanisindan kapatilanlar (kar fiyattan hesaplanir)
    ("AESI", "AESI", "NYSE", "AESI", "Atlas Energy Solutions", L, "2026-04-15", "2026-12-15", 400, 12.5, None),
    ("SPGI", "SPGI", "NYSE", "SPGI", "S&P Global", L, "2026-04-21", "2026-12-15", 600, 423.47, None),
    ("NVDA", "NVDA", "NASDAQ", "NVDA", "NVIDIA", L, "2026-11-20", "2026-12-15", 1000, 123.62, None),
    # --- hala acik (OMSE ve TLT: buyukluk ve maliyet 15.12.2026'da duzeltildi,
    # basindan beri 1.000 $ / 2.000 $ ve 4.31 / 80.61 maliyetli sayilir)
    ("OMSE", "OMSE", "NASDAQ", "OMSE", "OMS Energy Technologies Inc.", L, "2026-06-09", None, 1000, 4.31, None),
    ("TLT", "TLT", "NASDAQ", "TLT", "iShares 20+ Year Treasury Bond ETF", L, "2026-07-31", None, 2000, 80.61, None),
    ("TASK", "TASK", "NASDAQ", "TASK", "TaskUs", L, "2026-08-06", None, 600, 7.9, None),
    ("ASO", "ASO", "NASDAQ", "ASO", "Academy Sports and Outdoors", S, "2026-04-15", None, 600, 57.99, None),
    ("PBJ", "PBJ", "AMEX", "PBJ", "Invesco Food & Beverage ETF", S, "2026-04-15", None, 600, 49.08, None),
    ("XRT", "XRT", "AMEX", "XRT", "SPDR S&P Retail ETF", S, "2026-04-28", None, 600, 84.8, None),
    ("MSGK", "MSGK", "NYSE", "MSGK", "MSG Knickerbockers", S, "2026-12-08", None, 800, 333.3, None),
]

# Fiyat serisinin para birimi (yalnizca kapanmis islemlerin gunluk yolunda
# kullanilir; maliyet ve kar her zaman USD). TRY seriler USDTRY ile cevrilir,
# EUR/SEK seriler yerel getiriyle izlenir.
_PARA = {"GWIND": "TRY", "VOW3": "EUR", "HACKSAW": "SEK"}

ESKI_ISLEMLER = [
    dict(anahtar=k, ticker=t, borsa=b, yahoo=y, ad=ad, yon=yon, tarih=g, cikis=c,
         tutar=float(tu), fiyat=float(f), kar=None if kar is None else float(kar),
         para=_PARA.get(k, "USD"), eski=True)
    for (k, t, b, y, ad, yon, g, c, tu, f, kar) in _HAM
]

# Tarihi ve maliyeti olmayan kucuk kar (iShares MSCI EM short, +3.02 $): son
# gune nakit olarak eklenir.
NAKIT_DUZELTME = [("2026-12-14", 3.02, "iShares MSCI EM (EEM) short kârı")]
