"""Lectura de anuncios de pisos.com (listado y ficha) a partir del HTML. Devuelve el mismo formato que fotocasa."""
import html as H
import re
import time
import urllib.request

BASE = "https://www.pisos.com"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
_AD = re.compile(r'<div id="([\d.]+)" class="ad-preview[^"]*"\s*data-lnk-href="([^"]+)"')


def _get(url, intentos=3):
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "es-ES,es;q=0.9"})
            return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(3 * (i + 1))
        except Exception:  # noqa: BLE001
            time.sleep(3 * (i + 1))
    return None


def _txt(s):
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _num(s):
    m = re.search(r"\d[\d.]*", s or "")
    return int(m.group(0).replace(".", "")) if m else 0


def buscar(municipio, precio_max, pagina=1, tipo="pisos"):
    """municipio: slug de pisos.com (p. ej. 'tarragona_capital'); tipo: 'pisos' | 'terrenos'. Lo más nuevo primero.
    pisos.com rellena el listado con anuncios algo más caros: se filtra el precio fuera."""
    url = f"{BASE}/venta/{tipo}-{municipio}/hasta-{precio_max}/fecharecientedesde-desc/"
    if pagina > 1:
        url += f"{pagina}/"
    h = _get(url)
    if h is None:
        return None
    marcas = list(_AD.finditer(h))
    out = []
    for i, m in enumerate(marcas):
        b = h[m.start(): marcas[i + 1].start() if i + 1 < len(marcas) else len(h)]
        sub = _txt((re.search(r'ad-preview__subtitle">(.*?)</p>', b, re.S) or [None, ""])[1])
        barrio, muni = (re.match(r"(.*?)\s*\((.*)\)$", sub).groups() if "(" in sub else ("", sub))
        chars = [_txt(c) for c in re.findall(r'ad-preview__char p-sm">(.*?)</p>', b, re.S)]
        hab = next((_num(c) for c in chars if "hab" in c), 0)
        m2 = next((_num(c) for c in chars if "m²" in c), 0)
        planta_c = next((c for c in chars if "planta" in c.lower() or "bajo" in c.lower()), "")
        geo = re.search(r'"latitude":"([\d.-]+)",\s*"longitude":"([\d.-]+)"', b)
        foto = re.search(r'<img decoding="async" src="([^"]+)"', b) or re.search(r'data-src="(https://fotos[^"]+)"', b)
        out.append({
            "id": "pc" + m.group(1),
            "precio": _num((re.search(r'ad-preview__price">(.*?)</span>', b, re.S) or [None, ""])[1]),
            "m2": m2, "hab": hab,
            "banos": next((_num(c) for c in chars if "baño" in c), 0),
            "planta": 0 if "bajo" in planta_c.lower() else (_num(planta_c) if planta_c else None),
            "planta_txt": planta_c or None,
            "ascensor": None,
            "terraza": False, "garaje": False, "estado_cod": None,
            "tipo": "Flat" if re.search(r'ad-preview__title">\s*(Piso|Apartamento|Ático|Dúplex|Estudio|Planta baja)', b) else
                    _txt((re.search(r'ad-preview__title">(.*?)</a>', b, re.S) or [None, ""])[1]).split(" ")[0],
            "municipio": muni.strip(), "barrio": barrio.strip(), "distrito": barrio.strip(),
            "lat": float(geo.group(1)) if geo else None, "lon": float(geo.group(2)) if geo else None,
            "fotos": [foto.group(1)] if foto else [],
            "n_fotos": int((re.search(r"data-counter=(\d+)", b) or [None, "0"])[1]),
            "descripcion": _txt((re.search(r'ad-preview__description">(.*?)</p>', b, re.S) or [None, ""])[1]),
            "url": BASE + m.group(2),
            "anunciante": "", "particular": "particular" in b.lower() and "venta-particular" in b,
            "ocupado": False, "subasta": False, "nuda": False, "alquilado": False, "sin_visitas": False,
            "rebajado": "ad-preview__drop" in b,
            "fuente": "pisos.com",
        })
    return out


def ficha(url):
    """Descripción completa, planta, ascensor y estado de la ficha."""
    h = _get(url)
    if not h:
        return {}
    out = {}
    d = re.search(r'class="description__content">(.*?)</div>', h, re.S)
    if d:
        out["descripcion"] = _txt(d.group(1))
    feats = {}
    for icono, cuerpo in re.findall(r'features__icon icon-([a-z]+)">(.*?)</div>', h, re.S):
        t = _txt(cuerpo)
        feats[icono] = t.split(":", 1)[1].strip() if ":" in t else t
    if "planta" in feats:
        out["planta_txt"] = f"planta {feats['planta']}"
        out["planta"] = 0 if "baj" in feats["planta"].lower() else _num(feats["planta"])
    out["ascensor"] = "ascensor" in feats
    for k in ("conservacion", "estado"):
        if k in feats:
            out["estado"] = feats[k]
    if "antiguedad" in feats:
        out["antiguedad"] = feats["antiguedad"]
    out["n_fotos"] = max(len(set(re.findall(r'https://fotos\.imghs\.net/[^"\s]+\.jpg', h))) // 2, 0) or None
    return out
