from datetime import datetime, timezone, timedelta

from flask import Flask, abort, redirect, render_template, url_for

from sources import SOURCES
import storage

app = Flask(__name__)

SOURCES_BY_KEY = {s.key: s for s in SOURCES}

GIRIS_KAYNAK_KEY = "ekonomik_takvim"
MODEL_PORTFOY_KEY = "model_portfoy"
GUN_ADLARI = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
AY_ADLARI = [
    "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
]

# Turkiye saatine gore (UTC+3) bugunku tarihi gostermek icin
TR_TZ = timezone(timedelta(hours=3))


@app.route("/")
def giris():
    record = storage.load(GIRIS_KAYNAK_KEY)
    events = record["veri"] if record else []

    now = datetime.now(TR_TZ)
    bugun = now.date()
    bugun_iso = bugun.isoformat()
    bugun_gorunum = f"{now.day} {AY_ADLARI[now.month - 1]} {now.year}, {GUN_ADLARI[now.weekday()]}"

    # gecen hafta (bugun-7) ile onumuzdeki hafta (bugun+6) arasi, bugun dahil = 14 gun
    gun_sirasi = [(bugun + timedelta(days=i)).isoformat() for i in range(-7, 7)]
    gunler_map = {tarih: [] for tarih in gun_sirasi}
    for event in events:
        if event["tarih"] in gunler_map:
            gunler_map[event["tarih"]].append(event)
    gunler = [(tarih, gunler_map[tarih]) for tarih in gun_sirasi]

    return render_template(
        "giris.html",
        bugun_iso=bugun_iso,
        bugun_gorunum=bugun_gorunum,
        gunler=gunler,
        guncellenme_zamani=record["guncellenme_zamani"] if record else None,
    )


@app.route("/panel")
def panel():
    """Devam Et'ten sonra gelen secim ekrani: Piyasa Gostergeleri / Sirket Analizleri."""
    return render_template("panel.html")


@app.route("/panel/piyasa-gostergeleri")
def piyasa_gostergeleri():
    gruplar = {}
    for source in SOURCES:
        if source.key in (GIRIS_KAYNAK_KEY, MODEL_PORTFOY_KEY):
            continue
        record = storage.load(source.key)
        gruplar.setdefault(source.group, []).append({
            "key": source.key,
            "title": source.title,
            "guncellenme_zamani": record["guncellenme_zamani"] if record else None,
        })
    return render_template("piyasa_gostergeleri.html", gruplar=gruplar.items())


@app.route("/panel/sirket-analizleri")
def sirket_analizleri():
    # Henuz icerik yok - ileride sirket analizi kartlari buraya eklenecek.
    return render_template("sirket_analizleri.html")


@app.route("/panel/model-portfoy")
def model_portfoy():
    record = storage.load(MODEL_PORTFOY_KEY)
    return render_template("model_portfoy.html", record=record)


@app.route("/panel/model-portfoy/performans")
def model_portfoy_performans():
    record = storage.load(MODEL_PORTFOY_KEY)
    return render_template("model_portfoy_performans.html", record=record)


@app.route("/panel/model-portfoy/karsilastirma")
def model_portfoy_karsilastirma():
    record = storage.load(MODEL_PORTFOY_KEY)
    return render_template("model_portfoy_karsilastirma.html", record=record)


@app.template_filter("yuzde")
def yuzde_filtre(v, nd=1, isaret=True):
    """12.345 -> '+12.3%'; None -> '—'."""
    if v is None:
        return "—"
    if round(v, nd) == 0:
        return f"{0:.{nd}f}%"
    return (f"{v:+.{nd}f}" if isaret else f"{v:.{nd}f}") + "%"


@app.template_filter("dolar")
def dolar_filtre(v, nd=0, isaret=False):
    """1234.5 -> '$1,235'; isaret=True ile '+$1,235' / '-$1,235'."""
    if v is None:
        return "—"
    if round(v, nd) == 0:
        return f"${0:,.{nd}f}"
    on = ("+" if v > 0 else "-") if isaret else ("-" if v < 0 else "")
    return on + f"${abs(v):,.{nd}f}"


@app.template_filter("sayi")
def sayi_filtre(v, nd=2, isaret=False):
    if v is None:
        return "—"
    if round(v, nd) == 0:
        v = 0.0
    return f"{v:+.{nd}f}" if isaret else f"{v:,.{nd}f}"


@app.template_filter("renk")
def renk_filtre(v):
    if v is None or v == 0:
        return ""
    return "poz" if v > 0 else "neg"


CUSTOM_TEMPLATES = {
    "sp500_concentration": "sp500_concentration.html",
    "sp500_breadth": "sp500_breadth.html",
    "market_relative": "market_relative.html",
    "sector_breadth": "sector_breadth.html",
    "index_breadth": "index_breadth.html",
    "rsi_breadth": "rsi_breadth.html",
    "bist100_rsi_breadth": "bist100_rsi_breadth.html",
    "bist100_breadth": "bist100_breadth.html",
    "bist100_ma_breadth": "bist100_ma_breadth.html",
    "bist100_sector_drawdown": "bist100_sector_drawdown.html",
    "bist100_excess_return": "bist100_excess_return.html",
    "bist100_bank_excess_return": "bist100_bank_excess_return.html",
    "enflasyon_karsilastirma": "enflasyon_karsilastirma.html",
    "fx_dxy_us10y_correlation": "fx_dxy_us10y_correlation.html",
    "fx_dxy_us02y_correlation": "fx_dxy_us02y_correlation.html",
    "sp500_mag7_momentum_correlation": "sp500_mag7_momentum_correlation.html",
}


@app.route("/sayfa/<key>")
def page(key):
    if key == MODEL_PORTFOY_KEY:
        return redirect(url_for("model_portfoy_performans"))
    source = SOURCES_BY_KEY.get(key)
    if source is None:
        abort(404)
    record = storage.load(key)
    template = CUSTOM_TEMPLATES.get(key, "page.html")
    return render_template(template, source=source, record=record)


if __name__ == "__main__":
    app.run(debug=True)
