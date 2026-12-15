"""
Model portfoy: pozisyonlar, gunluk deger, takvim getirileri, zirveden dusus,
faktor analizi ve endekslerle getiri karsilastirmasi.

Kurallar
--------
- Portfoy BASLANGIC_TARIHI'nde BASLANGIC_SERMAYE (USD) ile baslar. 15.04.2026 -
  08.12.2026 arasindaki eski islemler (tutar USD olarak sabit, tarihler
  tahmini) model_portfoy_eski.py'de; kapanmis olanlarin fiyatlari degismedigi
  icin model_portfoy_eski_fiyat.json'da saklanir (eski_fiyat_onbellegi_olustur).
  Kapanan islemin kari tablodaki gibidir; gunluk yolu fiyatlardan izlenir.
  Portfoy kaldiracli olabilir: nakit eksiye duserse faiz islenmez. Her sey
  USD cinsinden hesaplanir; TL hisselerin fiyatlari o gunun USDTRY
  kapanisiyla (FX_IDC:USDTRY) dolara cevrilir.
- ALIMLAR'daki her alimin tutari = agirlik x portfoyun alim gunundeki degeri
  (bir onceki kapanis; ilk gun icin baslangic sermayesi).
- Hisseler alindiktan sonra kalan para nakitte (USD, faizsiz) durur; sonraki
  her alimin parasi nakitten dusulur. Istenirse FON'a bir ETF verilebilir:
  o zaman ilk gun kalan nakit (short teminati haric) kapanistan FON'a yatirilir
  ve sonraki alimlar FON payi satilarak karsilanir (yetmezse nakitten).
- Temettuler (Yahoo Finance) hak dusum gununde, o gun elde tutulan pay
  sayisi x hisse basi temettu olarak nakde eklenir (yeniden yatirilmaz).
  TL temettuler o gunun kuruyla dolara cevrilir. Hak dusum gunu alim
  gunuyle ayni ya da once ise temettu alinmaz.
- Bolunme/bedelsiz: TradingView fiyatlari ve Yahoo temettuleri bolunmeye gore
  geriye donuk duzeltilir; alimdan sonraki bolunmelerde alim fiyati ayni
  oranda duzeltilir, boylece pay x fiyat dogru kalir.
- Short pozisyonlar (yon="short"): tutar = agirlik x portfoy degeri kadar
  pay acigi satilir; satistan gelen para nakitte teminat olarak durur (varsa
  fona yatirilmaz, fondan da para cekilmez). Pozisyon degeri negatiftir (borc);
  fiyat dustukce portfoy kazanir. Short'taki hissenin temettusu portfoyden
  odenir (hak dusum gununde nakitten dusulur).
- Getiriler zaman agirlikli; dis para giris/cikisi olmadigi icin portfoy
  degerinin oranlarina esittir. Cumartesi/Pazar yok; tatil gunlerinde son
  kapanis tasinir.

Yeni bir hisse alindiginda (ya da short acildiginda) ALIMLAR'a bir satir
eklemek yeterli. Var olan bir pozisyona ekleme icin agirlik yerine
hedef_agirlik verilir: alim tutari = hedef_agirlik x portfoy degeri - pozisyonun
alim fiyatindan degeri (yani ekleme sonrasi pozisyon hedef agirliga cikar).
Tablodaki alis fiyati, eklemelerle agirlikli ortalama maliyettir. Pozisyon kapatma
simdilik yalnizca eski islemlerde (cikis + kar) var.
"""
import json
import logging
import time
from datetime import date, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from tvDatafeed import Interval, TvDatafeed

from sources.model_portfoy_eski import ESKI_ISLEMLER, NAKIT_DUZELTME

log = logging.getLogger(__name__)

TR_TZ = timezone(timedelta(hours=3))
N_BARS = 1100  # ~4 yil: 3Y karsilastirma ve 2Y beta icin yeterli

BASLANGIC_TARIHI = "2026-04-15"
BASLANGIC_SERMAYE = 10_000.0
ESKI_FIYAT_DOSYASI = Path(__file__).with_name("model_portfoy_eski_fiyat.json")

# Kalan paranin tutuldugu ETF; None = duz nakit (faizsiz). Ornek:
# FON = dict(ticker="SGOV", borsa="NYSE", yahoo="SGOV", para="USD",
#            ad="iShares 0-3 Month Treasury Bond ETF")
FON = None

# 08.12.2026'dan beri eklenenler (agirlik x o gunku portfoy degeri). OMSE ve
# TLT eski islemlerden acik oldugu icin burada yok.
ALIMLAR = [
    dict(ticker="BIMAS", borsa="BIST", yahoo="BIMAS.IS", para="TRY",
         ad="BİM Birleşik Mağazalar", tarih="2026-12-08", fiyat=369.50, agirlik=0.05),
    dict(ticker="TABGD", borsa="BIST", yahoo="TABGD.IS", para="TRY",
         ad="TAB Gıda Sanayi ve Ticaret", tarih="2026-12-08", fiyat=172.9, agirlik=0.04),
    dict(ticker="TABGD", borsa="BIST", yahoo="TABGD.IS", para="TRY",  # ekleme: %5'e tamamla
         ad="TAB Gıda Sanayi ve Ticaret", tarih="2026-12-11", fiyat=166.0, hedef_agirlik=0.05),
    dict(ticker="IGV", borsa="CBOE", yahoo="IGV", para="USD", yon="short",
         ad="iShares Expanded Tech-Software Sector ETF", tarih="2026-12-08", fiyat=101.0, agirlik=0.02),
    dict(ticker="AKGRT", borsa="BIST", yahoo="AKGRT.IS", para="TRY",
         ad="Aksigorta", tarih="2026-12-11", fiyat=4.08, agirlik=0.03),
    dict(ticker="KSPI", borsa="NASDAQ", yahoo="KSPI", para="USD",
         ad="Kaspi.kz", tarih="2026-12-11", fiyat=85.52, agirlik=0.03),
    dict(ticker="AGESA", borsa="BIST", yahoo="AGESA.IS", para="TRY",
         ad="Agesa Hayat ve Emeklilik", tarih="2026-12-11", fiyat=199.5, agirlik=0.03),
]

BETA_REFERANS = ("VT", "AMEX")  # pozisyon betalari ve faktor egilimi icin

# (anahtar, gorunen ad, sembol, borsa)
KARSILASTIRMA = [
    ("spx", "S&P 500", "SPX", "SP"),
    ("ndx", "Nasdaq 100", "NDX", "NASDAQ"),
    ("altin", "Altın (ons, USD)", "XAUUSD", "OANDA"),
    ("xu100", "BIST 100 (TL)", "XU100", "BIST"),
    ("xu100_usd", "BIST 100 (USD)", "XU100.USD", "BIST"),
]

# Faktorler: (ad, uzun bacak, kisa bacak ya da None). Kisa bacakli olanlar
# fark getirisidir (uzun - kisa), piyasadan ayristirilmis stil/bolge etkisi.
FAKTOR_ETF = {
    "VT": "AMEX", "UUP": "AMEX", "USO": "AMEX", "GLD": "AMEX", "IEF": "NASDAQ",
    "VTV": "AMEX", "VUG": "AMEX", "IWM": "AMEX", "SPY": "AMEX", "EEM": "AMEX",
    "TUR": "NASDAQ", "XLE": "AMEX", "XLP": "AMEX",
}
FAKTORLER = [
    ("Piyasa (VT)", "VT", None),
    ("ABD Doları (UUP)", "UUP", None),
    ("Petrol (USO)", "USO", None),
    ("Altın (GLD)", "GLD", None),
    ("Faiz: 7-10Y Tahvil (IEF)", "IEF", None),
    ("Değer (VTV - VUG)", "VTV", "VUG"),
    ("Küçük Ölçek (IWM - SPY)", "IWM", "SPY"),
    ("Gelişen Piyasalar (EEM - VT)", "EEM", "VT"),
    ("Türkiye (TUR - EEM)", "TUR", "EEM"),
    ("Sektör: Enerji (XLE - SPY)", "XLE", "SPY"),
    ("Sektör: Temel Tüketim (XLP - SPY)", "XLP", "SPY"),
]
FAKTOR_PENCERE = 252


# ---------------------------------------------------------------- veri cekme
class _Tv:
    """Kopan baglantida yeniden baglanan, yeniden deneyen tvDatafeed sarmalayici."""

    def __init__(self):
        self.tv = TvDatafeed()

    def gunluk(self, symbol, exchange, deneme=3):
        for i in range(deneme):
            try:
                df = self.tv.get_hist(symbol=symbol, exchange=exchange,
                                      interval=Interval.in_daily, n_bars=N_BARS)
                if df is not None and not df.empty:
                    out = {}
                    for ts, row in df.iterrows():
                        ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
                        d = ts.astimezone(TR_TZ).date()
                        if d.weekday() < 5:
                            out[pd.Timestamp(d)] = float(row["close"])
                    return pd.Series(out).sort_index()
            except Exception:
                log.warning("tv hata: %s:%s (deneme %d)", exchange, symbol, i + 1)
            time.sleep(2 + 3 * i)
            self.tv = TvDatafeed()
        return None


def _yahoo_olaylar(sembol):
    """Yahoo Finance'ten (temettuler, bolunmeler). Hata olursa istisna atar -
    eksik temettuyle yanlis hesap kaydetmektense o turu atlamak daha iyi."""
    son_hata = None
    for i in range(3):
        try:
            r = requests.get(
                f"https://query1.finance.yahoo.com/v8/finance/chart/{sembol}",
                params={"range": "5y", "interval": "1d", "events": "div,splits"},
                headers={"User-Agent": "Mozilla/5.0"}, timeout=30,
            )
            r.raise_for_status()
            ev = r.json()["chart"]["result"][0].get("events", {})
            gun = lambda ts: pd.Timestamp(pd.Timestamp(ts, unit="s").date())
            temettu = {gun(v["date"]): float(v["amount"]) for v in ev.get("dividends", {}).values()}
            bolunme = {}
            for v in ev.get("splits", {}).values():
                pay, payda = (float(x) for x in v["splitRatio"].split(":"))
                if pay > 0 and payda > 0:
                    bolunme[gun(v["date"])] = pay / payda
            return temettu, bolunme
        except Exception as e:  # noqa: BLE001
            son_hata = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"Yahoo temettu verisi alinamadi: {sembol}: {son_hata}")


def _izgara(seriler, bitis):
    bas = min(s.index[0] for s in seriler)
    return pd.bdate_range(bas, bitis)


def _hizala(seri, izgara):
    return seri.reindex(seri.index.union(izgara)).ffill().reindex(izgara)


# ------------------------------------------------------------- hesaplamalar
def _yuzde(x, nd=2):
    return None if x is None or not np.isfinite(x) else round(float(x) * 100, nd)


def _beta(y, x):
    m = np.isfinite(y) & np.isfinite(x)
    y, x = y[m], x[m]
    if len(x) < 20 or np.var(x) == 0:
        return None
    return float(np.cov(y, x, ddof=0)[0, 1] / np.var(x))


def _takvim(tarihler, degerler, baz):
    """Aylik / ceyreklik / yillik getiriler; her donem bir onceki donemin son
    degerine (ilk donemde baslangic sermayesine) gore."""
    s = pd.Series(degerler, index=pd.DatetimeIndex(tarihler))

    def donemsel(anahtarlar):
        sonuc, onceki = {}, baz
        for k, grup in s.groupby(anahtarlar, sort=True):
            son = float(grup.iloc[-1])
            sonuc[k] = son / onceki - 1
            onceki = son
        return sonuc

    aylik = donemsel([s.index.year, s.index.month])
    ceyrek = donemsel([s.index.year, (s.index.month - 1) // 3 + 1])
    yillik = donemsel(s.index.year)
    yillar = []
    for y in sorted(yillik):
        yillar.append({
            "yil": int(y),
            "aylar": [_yuzde(aylik.get((y, m)), 1) for m in range(1, 13)],
            "ceyrekler": [_yuzde(ceyrek.get((y, q)), 1) for q in range(1, 5)],
            "yillik": _yuzde(yillik[y], 1),
        })
    return yillar


def _eski_fiyatlar():
    """Kapanmis eski islemlerin onbellekteki fiyatlari: "TICKER:BORSA" -> Series."""
    if not ESKI_FIYAT_DOSYASI.exists():
        return {}
    ham = json.loads(ESKI_FIYAT_DOSYASI.read_text(encoding="utf-8"))
    return {k: pd.Series(v["c"], index=pd.DatetimeIndex(v["t"]), dtype=float)
            for k, v in ham.items()}


def eski_fiyat_onbellegi_olustur():
    """Kapanmis eski islemlerin gunluk kapanislarini (faktor penceresi icin
    girisin ~14 ay oncesinden cikisin 10 gun sonrasina) dosyaya yazar. Islem
    listesi degisince elle calistirilir."""
    tv = _Tv()
    out = {}
    for a in ESKI_ISLEMLER:
        if a.get("kar") is None:  # acik ya da piyasa fiyatindan kapanan: canli fiyat
            continue
        anahtar = f'{a["ticker"]}:{a["borsa"]}'
        s = tv.gunluk(a["ticker"], a["borsa"])
        if s is None:
            raise RuntimeError(f"fiyat cekilemedi: {anahtar}")
        bas = pd.Timestamp(a["tarih"]) - pd.DateOffset(months=14)
        bit = pd.Timestamp(a["cikis"]) + pd.Timedelta(days=10)
        s = s[(s.index >= bas) & (s.index <= bit)]
        out[anahtar] = {"t": [d.date().isoformat() for d in s.index],
                        "c": [round(float(v), 4) for v in s]}
    ESKI_FIYAT_DOSYASI.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    return len(out)


def fetch():
    tv = _Tv()
    bas = pd.Timestamp(BASLANGIC_TARIHI)

    # --- varliklar: anahtar -> tanim (eski islemlerde ayni ticker birden fazla
    # kez acilmis olabilir, o yuzden ticker yerine anahtar)
    varliklar = {}
    for a in ESKI_ISLEMLER:
        varliklar[a["anahtar"]] = a
    for a in ALIMLAR:
        k = a.get("anahtar", a["ticker"])
        if k in varliklar and not varliklar[k].get("eski"):
            continue
        if k in varliklar:
            raise RuntimeError(f"anahtar cakismasi: {k}")
        varliklar[k] = dict(a, anahtar=k)
    if FON:
        varliklar[FON["ticker"]] = dict(FON, anahtar=FON["ticker"])
    usdtry = tv.gunluk("USDTRY", "FX_IDC")
    if usdtry is None:
        raise RuntimeError("USDTRY cekilemedi")
    onbellek = _eski_fiyatlar()
    ham = {}
    for k, a in varliklar.items():
        s = onbellek.get(f'{a["ticker"]}:{a["borsa"]}') if a.get("kar") is not None else None
        if s is None:
            s = tv.gunluk(a["ticker"], a["borsa"])
        if s is None:
            raise RuntimeError(f"fiyat cekilemedi: {a['borsa']}:{a['ticker']}")
        ham[k] = s

    bitis = max(s.index[-1] for s in ham.values())
    izgara = _izgara(list(ham.values()), bitis)
    kur = _hizala(usdtry, izgara)
    yerel = {k: _hizala(s, izgara) for k, s in ham.items()}
    usd = {k: (yerel[k] / kur if varliklar[k]["para"] == "TRY" else yerel[k]) for k in ham}

    # kapanmis islemlerin kari sabit: temettu/bolunme gerekmez
    olaylar = {k: (({}, {}) if a.get("kar") is not None else _yahoo_olaylar(a["yahoo"]))
               for k, a in varliklar.items()}

    # --- simulasyon
    gunler = izgara[izgara >= bas]
    if len(gunler) == 0:
        raise RuntimeError("baslangic tarihinden sonra fiyat yok")

    def ilk_gun(tarih):
        g = gunler[gunler >= pd.Timestamp(tarih)]
        return g[0] if len(g) else None

    alim_gunu, cikis_gunu, duzeltme_gunu = {}, {}, {}
    for a in ESKI_ISLEMLER + ALIMLAR:
        g = ilk_gun(a["tarih"])
        if g is not None:
            alim_gunu.setdefault(g, []).append(a)
        if a.get("cikis") and (g := ilk_gun(a["cikis"])) is not None:
            cikis_gunu.setdefault(g, []).append(a)
    for tarih, tutar, aciklama in NAKIT_DUZELTME:
        if (g := ilk_gun(tarih)) is not None:
            duzeltme_gunu.setdefault(g, []).append((tutar, aciklama))

    pay = {k: 0.0 for k in varliklar}
    maliyet = {k: 0.0 for k in varliklar}
    maliyet_yerel = {k: 0.0 for k in varliklar}  # yerel para birimiyle, ortalama alis fiyati icin
    giris_fiyati = {}  # ilk alimin fiyati (yerel para birimi)
    temettu_toplam = {k: 0.0 for k in varliklar}
    ilk_alim = {}
    nakit = BASLANGIC_SERMAYE
    teminat = 0.0  # short satislardan gelen, nakitte bekleyen para
    onceki_deger = BASLANGIC_SERMAYE
    seri, agirlik_gecmisi, temettu_kayitlari, islemler, kapananlar = [], [], [], [], []

    def islem(d, k, tur, fiyat, para, tutar):
        islemler.append({"tarih": d.date().isoformat(), "anahtar": k,
                         "ticker": varliklar[k]["ticker"] if k in varliklar else k, "tur": tur,
                         "fiyat": None if fiyat is None else round(float(fiyat), 4), "para": para,
                         "tutar_usd": round(float(tutar), 2),
                         "agirlik": round(float(tutar) / onceki_deger * 100, 2)})
    fon_t = FON["ticker"] if FON else None

    for d in gunler:
        # temettuler: hak dusum gunu d'de, onceki kapanista elde tutulan paylar
        for k, (temettu, _) in olaylar.items():
            if pay[k] != 0 and d in temettu and d > ilk_alim.get(k, d):
                hisse_basi = temettu[d] / (kur[d] if varliklar[k]["para"] == "TRY" else 1.0)
                tutar = pay[k] * hisse_basi
                nakit += tutar
                temettu_toplam[k] += tutar
                temettu_kayitlari.append({
                    "tarih": d.date().isoformat(), "ticker": varliklar[k]["ticker"],
                    "hisse_basi": round(temettu[d], 6), "para": varliklar[k]["para"],
                    "pay": round(pay[k], 4), "tutar_usd": round(tutar, 2),
                })

        # kapanan eski islemler: kar kayitliysa o karla, yoksa o gunun kapanisindan
        for a in cikis_gunu.get(d, []):
            k = a["anahtar"]
            if pay[k] == 0:
                continue
            kar = a["kar"]
            if kar is None:
                piyasa = -pay[k] * float(usd[k][d]) if a["yon"] == "short" else pay[k] * float(usd[k][d])
                kar = a["tutar"] - piyasa if a["yon"] == "short" else piyasa - a["tutar"]
            oran = kar / a["tutar"]
            cikis_fiyat = float(yerel[k][d]) if a["kar"] is None else None
            cikis_para = "USD" if a["para"] == "TRY" else a["para"]
            if a["yon"] == "short":
                odenen = a["tutar"] - kar
                nakit -= odenen
                teminat -= a["tutar"]
                islem(d, k, "SHORT KAPAMA", cikis_fiyat or a["fiyat"] * (1 - oran), cikis_para, odenen)
            else:
                alinan = a["tutar"] + kar
                nakit += alinan
                islem(d, k, "SATIŞ", cikis_fiyat or a["fiyat"] * (1 + oran), cikis_para, alinan)
            kapananlar.append({
                "anahtar": k, "ticker": a["ticker"], "ad": a["ad"], "yon": a["yon"],
                "acilis": ilk_alim[k].date().isoformat(), "kapanis": d.date().isoformat(),
                "gun": int((d - ilk_alim[k]).days), "tutar_usd": round(a["tutar"], 2),
                "kar_usd": round(kar, 2), "getiri": _yuzde(oran),
            })
            pay[k] = 0.0
            maliyet[k] = 0.0

        # alimlar
        for a in alim_gunu.get(d, []):
            k = a.get("anahtar", a["ticker"])
            _, bolunme = olaylar[k]
            # eski islemlerin tarihleri bolunmeye gore duzeltilmis fiyatlardan
            # tahmin edildi: maliyetleri de duzeltilmis kabul edilir
            carpan = 1.0 if a.get("eski") else float(
                np.prod([r for g, r in bolunme.items() if g > d] or [1.0]))
            islem_para = "USD" if a.get("eski") and a["para"] == "TRY" else a["para"]
            if a.get("kar") is not None:
                # kari kayitli eski islem: gunluk yol o gunun kapanisindan izlenir
                fiyat_usd = float(usd[k][d])
            else:
                fiyat_usd = a["fiyat"] / (kur[d] if a["para"] == "TRY" else 1.0) / carpan
            if "tutar" in a:
                tutar = a["tutar"]
            elif "hedef_agirlik" in a:
                tutar = max(0.0, a["hedef_agirlik"] * onceki_deger - pay[k] * fiyat_usd)
            else:
                tutar = a["agirlik"] * onceki_deger
            if a.get("yon", "long") == "short":
                pay[k] -= tutar / fiyat_usd
                maliyet[k] -= tutar
                maliyet_yerel[k] -= tutar / fiyat_usd * (a["fiyat"] / carpan)
                nakit += tutar
                teminat += tutar
                giris_fiyati.setdefault(k, a["fiyat"] / carpan)
                ilk_alim.setdefault(k, d)
                islem(d, k, "SHORT", a["fiyat"], islem_para, tutar)
                continue
            if fon_t and (d != gunler[0] or pay[fon_t] > 0):
                # parayi fondan cikar (kapanistan sat), yetmezse nakitten
                fon_fiyat = usd[fon_t][d]
                satilan = min(pay[fon_t], tutar / fon_fiyat)
                if pay[fon_t] > 0:
                    maliyet[fon_t] *= (pay[fon_t] - satilan) / pay[fon_t]
                pay[fon_t] -= satilan
                nakit += satilan * fon_fiyat
                if satilan > 0:
                    islem(d, fon_t, "FON SATIŞ", yerel[fon_t][d], FON["para"], satilan * fon_fiyat)
            nakit -= tutar
            pay[k] += tutar / fiyat_usd
            maliyet[k] += tutar
            maliyet_yerel[k] += tutar / fiyat_usd * (a["fiyat"] / carpan)
            islem(d, k, "LONG EKLEME" if k in ilk_alim else "LONG", a["fiyat"], islem_para, tutar)
            giris_fiyati.setdefault(k, a["fiyat"] / carpan)
            ilk_alim.setdefault(k, d)

        for tutar, aciklama in duzeltme_gunu.get(d, []):
            nakit += tutar
            islemler.append({"tarih": d.date().isoformat(), "anahtar": "", "ticker": "—",
                             "tur": aciklama, "fiyat": None, "para": "USD",
                             "tutar_usd": round(tutar, 2),
                             "agirlik": round(tutar / onceki_deger * 100, 2)})

        if d == gunler[0] and fon_t:
            # ilk gun: kalan tum nakit (short teminati haric) fona, kapanistan
            fon_fiyat = usd[fon_t][d]
            yatirilan = nakit - teminat
            pay[fon_t] += yatirilan / fon_fiyat
            maliyet[fon_t] += yatirilan
            nakit -= yatirilan
            islem(d, fon_t, "FON ALIM", yerel[fon_t][d], FON["para"], yatirilan)
            ilk_alim.setdefault(fon_t, d)

        # elde olmayan varlik 0 (fiyati o gun henuz yoksa NaN olmasin)
        degerler = {k: (pay[k] * usd[k][d] if pay[k] else 0.0) for k in varliklar}
        if not np.isfinite(sum(degerler.values())):
            eksik = [varliklar[k]["ticker"] for k, v in degerler.items() if not np.isfinite(v)]
            raise RuntimeError(f"{d.date()} fiyat yok: {eksik}")
        toplam = sum(degerler.values()) + nakit
        agirlik_gecmisi.append({k: v / toplam for k, v in degerler.items()})
        long_d = sum(v for v in degerler.values() if v > 0)
        short_d = -sum(v for v in degerler.values() if v < 0)
        seri.append({
            "tarih": d.date().isoformat(),
            "deger": round(toplam, 2),
            "nakit": round(nakit, 2),
            "brut": round((long_d + short_d) / toplam * 100, 1),
        })
        onceki_deger = toplam

    deger = np.array([r["deger"] for r in seri])
    tum = np.concatenate([[BASLANGIC_SERMAYE], deger])
    zirve = np.maximum.accumulate(tum)
    for i, r in enumerate(seri):
        r["getiri_yuzde"] = _yuzde(deger[i] / BASLANGIC_SERMAYE - 1)
        r["dd_yuzde"] = _yuzde(deger[i] / zirve[i + 1] - 1)
    zirve_i = max(i for i in range(len(tum)) if tum[i] == tum.max())  # en son zirve
    zirve_tarihi = BASLANGIC_TARIHI if zirve_i == 0 else seri[zirve_i - 1]["tarih"]

    # --- pozisyon tablosu (betalar BETA_REFERANS'a gore)
    etf_ham = {t: s for t, b in FAKTOR_ETF.items() if (s := tv.gunluk(t, b)) is not None}
    ref_s = etf_ham.get(BETA_REFERANS[0])
    ref = _hizala(ref_s, izgara) if ref_s is not None else None
    son = gunler[-1]
    toplam_son = deger[-1]
    pozisyonlar = []
    for t, a in varliklar.items():
        if pay[t] == 0:
            continue
        r = usd[t].pct_change().to_numpy()
        satir = {
            "ticker": a["ticker"], "anahtar": t, "ad": a["ad"], "para": a["para"], "fon": t == fon_t,
            "eski": bool(a.get("eski")),
            "yon": "short" if pay[t] < 0 else "long",
            "agirlik": _yuzde(pay[t] * usd[t][son] / toplam_son),
            "deger_usd": round(float(pay[t] * usd[t][son]), 2),
            "maliyet_usd": round(maliyet[t], 2),
            "acilis_tarihi": ilk_alim[t].date().isoformat(),
            "giris_fiyati": round(float(yerel[t][ilk_alim[t]]) if t == fon_t
                                  else giris_fiyati.get(t, a.get("fiyat")), 4),
            "alis_fiyati": (round(float(yerel[t][ilk_alim[t]]), 4) if t == fon_t
                            else round(maliyet_yerel[t] / pay[t], 4) if maliyet_yerel[t]
                            else a.get("fiyat")),
            "son_fiyat": round(float(yerel[t][son]), 4),
            "getiri_usd": _yuzde((pay[t] * usd[t][son] - maliyet[t]) / abs(maliyet[t])),
            "temettu_usd": round(temettu_toplam[t], 2),
            "getiri_6a": _yuzde(usd[t].iloc[-1] / usd[t].iloc[-127] - 1, 1) if len(usd[t]) > 127 else None,
        }
        if ref is not None:
            rr = ref.pct_change().to_numpy()
            y1, x1 = r[-252:], rr[-252:]
            satir["beta"] = _beta(y1, x1)
            satir["beta_yukari"] = _beta(y1[x1 > 0], x1[x1 > 0])
            satir["beta_asagi"] = _beta(y1[x1 < 0], x1[x1 < 0])
            satir["beta_2y"] = _beta(r[-504:], rr[-504:])
        pozisyonlar.append(satir)
    pozisyonlar.sort(key=lambda p: (p["yon"] == "short", -abs(p["deger_usd"])))
    for p in pozisyonlar:
        w = p["agirlik"] / 100
        for k, h in (("beta", "delta"), ("beta_yukari", "delta_yukari"),
                     ("beta_asagi", "delta_asagi"), ("beta_2y", "delta_2y")):
            p[h] = None if p.get(k) is None else round(w * p[k], 3)
            if p.get(k) is not None:
                p[k] = round(p[k], 2)
    nakit_w = nakit / toplam_son
    toplam_satir = {"agirlik": 100.0, "deger_usd": round(toplam_son, 2)}
    for h in ("delta", "delta_yukari", "delta_asagi", "delta_2y"):
        vals = [p[h] for p in pozisyonlar if p.get(h) is not None]
        toplam_satir[h] = round(sum(vals), 3) if vals else None
    long_w = sum(p["agirlik"] for p in pozisyonlar if p["yon"] == "long")
    short_w = sum(p["agirlik"] for p in pozisyonlar if p["yon"] == "short")
    r6 = [p["agirlik"] / 100 * p["getiri_6a"] for p in pozisyonlar if p["getiri_6a"] is not None]
    toplam_satir["getiri_6a"] = round(sum(r6), 1) if r6 else None
    toplam_satir["temettu_usd"] = round(sum(temettu_toplam.values()), 2)

    # --- kapanan islemler (en son kapanan ustte) ve ozet istatistik
    for tarih, tutar, aciklama in NAKIT_DUZELTME:
        kapananlar.append({"anahtar": "", "ticker": "EEM", "ad": aciklama.split(" short")[0],
                           "yon": "short", "acilis": None, "kapanis": None, "gun": None,
                           "tutar_usd": None, "kar_usd": round(tutar, 2), "getiri": None})
    kapananlar.sort(key=lambda x: x["kapanis"] or "", reverse=True)
    karlar = [x["kar_usd"] for x in kapananlar]
    kazanc = [x for x in karlar if x > 0]
    kayip = [x for x in karlar if x < 0]
    kapanan_ozet = {
        "adet": len(karlar),
        "kar_usd": round(sum(karlar), 2),
        "kazanan_oran": _yuzde(len(kazanc) / len(karlar), 0) if karlar else None,
        "ort_kazanc": round(sum(kazanc) / len(kazanc), 2) if kazanc else None,
        "ort_kayip": round(sum(kayip) / len(kayip), 2) if kayip else None,
        "kar_faktoru": round(sum(kazanc) / -sum(kayip), 2) if kayip else None,
        "long_kar": round(sum(x["kar_usd"] for x in kapananlar if x["yon"] == "long"), 2),
        "short_kar": round(sum(x["kar_usd"] for x in kapananlar if x["yon"] == "short"), 2),
    }

    # --- faktor analizi
    faktor = _faktor_analizi(etf_ham, izgara, usd, gunler, agirlik_gecmisi, deger)

    # --- karsilastirma
    karsilastirma = _karsilastirma(tv, seri)

    return {
        "baslangic_tarihi": BASLANGIC_TARIHI,
        "baslangic_sermaye": BASLANGIC_SERMAYE,
        "son_tarih": seri[-1]["tarih"],
        "fon": fon_t,
        "ozet": {
            "deger": round(toplam_son, 2),
            "toplam_getiri": _yuzde(toplam_son / BASLANGIC_SERMAYE - 1),
            "son_gun_getiri": _yuzde(deger[-1] / tum[-2] - 1),
            "guncel_dd": _yuzde(toplam_son / zirve[-1] - 1),
            "zirve_tarihi": zirve_tarihi,
            "temettu_toplam": round(sum(temettu_toplam.values()), 2),
            "nakit": round(nakit, 2),
            "nakit_agirlik": _yuzde(nakit_w),
            "teminat": round(teminat, 2),
            "long_agirlik": round(long_w, 2),
            "short_agirlik": round(short_w, 2),
            "net_agirlik": round(long_w + short_w, 2),
            "gun_sayisi": len(seri),
        },
        "seri": seri,
        "takvim": _takvim([r["tarih"] for r in seri], deger, BASLANGIC_SERMAYE),
        "pozisyonlar": pozisyonlar,
        "toplam": toplam_satir,
        "temettuler": temettu_kayitlari[::-1],
        "islemler": islemler[::-1],
        "kapananlar": kapananlar,
        "kapanan_ozet": kapanan_ozet,
        "faktor": faktor,
        "karsilastirma": karsilastirma,
    }


def _faktor_analizi(etf_ham, izgara, usd, gunler, agirlik_gecmisi, deger):
    """Her gun icin: bir onceki gunun agirliklariyla olusturulan portfoyun son
    252 gunluk getirileri faktor getirilerine (OLS, sabit terimli) regresyonu.
    Gunluk katki = beta x o gunun faktor getirisi; donem boyunca toplanir."""
    etf = {t: _hizala(s, izgara).pct_change() for t, s in etf_ham.items()}
    adlar, kolonlar = [], []
    for ad, uzun, kisa in FAKTORLER:
        if uzun in etf and (kisa is None or kisa in etf):
            adlar.append(ad)
            kolonlar.append(etf[uzun] - (etf[kisa] if kisa else 0.0))
    if not adlar:
        return None
    F = pd.concat(kolonlar, axis=1).to_numpy()
    R = pd.concat([usd[t].pct_change() for t in agirlik_gecmisi[0]], axis=1).to_numpy()
    tickerlar = list(agirlik_gecmisi[0])
    konum = {d: i for i, d in enumerate(izgara)}

    katki = np.zeros(len(adlar))
    son_beta, son_r2 = None, None
    for j, d in enumerate(gunler):
        i = konum[d]
        w = agirlik_gecmisi[j - 1] if j > 0 else agirlik_gecmisi[0]
        wv = np.array([w[t] for t in tickerlar])
        lo = max(1, i - FAKTOR_PENCERE)
        y = np.nan_to_num(R[lo:i]) @ wv
        X = F[lo:i]
        m = np.all(np.isfinite(X), axis=1)
        y, X = y[m], X[m]
        if len(y) < 60:
            continue
        A = np.column_stack([np.ones(len(y)), X])
        coef, *_ = np.linalg.lstsq(A, y, rcond=None)
        b = coef[1:]
        tahmin = A @ coef
        ss = np.sum((y - y.mean()) ** 2)
        son_r2 = float(1 - np.sum((y - tahmin) ** 2) / ss) if ss > 0 else None
        son_beta = b
        f = F[i]
        if np.all(np.isfinite(f)):
            katki += b * f
    if son_beta is None:
        return None

    toplam = deger[-1] / BASLANGIC_SERMAYE - 1
    faktor_getiri = float(katki.sum())
    satirlar = []
    for k, ad in enumerate(adlar):
        vt_beta = 1.0 if ad.startswith("Piyasa") else 0.0  # VT'nin kendi egilimi
        satirlar.append({
            "ad": ad,
            "katki": round(float(katki[k]) * 100, 3),
            "beta": round(float(son_beta[k]), 3),
            "egilim": round(float(son_beta[k]) - vt_beta, 3),
        })
    return {
        "toplam_getiri": _yuzde(toplam),
        "faktor_getiri": _yuzde(faktor_getiri),
        "alfa": _yuzde(toplam - faktor_getiri),
        "r2": _yuzde(son_r2, 1) if son_r2 is not None else None,
        "gozlem": len(gunler),
        "pencere": FAKTOR_PENCERE,
        "donem": [gunler[0].date().isoformat(), gunler[-1].date().isoformat()],
        "faktorler": satirlar,
    }


def _karsilastirma(tv, seri):
    """Endekslerin gunluk kapanislari (ortak is gunu izgarasinda) + portfoy
    degeri. Donem secimi ve yeniden bazlama sayfada (JS) yapilir."""
    ham = {}
    for anahtar, ad, sembol, borsa in KARSILASTIRMA:
        s = tv.gunluk(sembol, borsa)
        if s is not None:
            ham[anahtar] = (ad, s)
    if not ham:
        return None
    bitis = max(max(s.index[-1] for _, s in ham.values()), pd.Timestamp(seri[-1]["tarih"]))
    bas = pd.Timestamp(date.fromisoformat(BASLANGIC_TARIHI) - timedelta(days=3 * 366 + 10))
    izgara = pd.bdate_range(bas, bitis)
    out_seriler = []
    for anahtar, (ad, s) in ham.items():
        h = _hizala(s, izgara)
        out_seriler.append({
            "anahtar": anahtar, "ad": ad,
            "degerler": [None if not np.isfinite(v) else round(float(v), 4) for v in h],
        })
    # portfoy: baslangic gununden onceki is gunu = baslangic sermayesi (baz)
    p = pd.Series({pd.Timestamp(r["tarih"]): r["deger"] for r in seri})
    baz_gun = pd.Timestamp(BASLANGIC_TARIHI) - pd.offsets.BDay(1)
    p[baz_gun] = BASLANGIC_SERMAYE
    p = p.sort_index()
    ph = p.reindex(p.index.union(izgara)).ffill().reindex(izgara)
    ph[izgara < baz_gun] = np.nan
    out_seriler.insert(0, {
        "anahtar": "portfoy", "ad": "Model Portföy",
        "degerler": [None if not np.isfinite(v) else round(float(v), 2) for v in ph],
    })
    return {
        "tarihler": [d.date().isoformat() for d in izgara],
        "baz_tarihi": baz_gun.date().isoformat(),
        "seriler": out_seriler,
    }
