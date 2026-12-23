"""Lectura de pisos en venta de milanuncios a partir del JSON de la página. Devuelve el mismo formato que fotocasa.
Los anuncios de agencias que vienen de fotocasa («fotocasa_pro») se saltan: ya se leen en fotocasa."""
import json
import re
import urllib.parse

from .pisoscom import _get

BASE = "https://www.milanuncios.com"
_PROPS = re.compile(r'window\.__INITIAL_PROPS__\s*=\s*JSON\.parse\((".*?")\);</script>', re.S)


def _tag(a, tipo):
    t = next((x["text"] for x in a.get("tags") or [] if x.get("type") == tipo), "")
    m = re.search(r"\d+", t)
    return int(m.group(0)) if m else 0


def buscar(ciudad, provincia, precio_max):
    """ciudad/provincia: slugs de milanuncios ('reus', 'tarragona'). Lo más nuevo primero."""
    q = urllib.parse.urlencode({"hasta": precio_max, "orden": "date", "fromSearch": 1})
    h = _get(f"{BASE}/venta-de-pisos-en-{ciudad}-{provincia}/?{q}")
    m = _PROPS.search(h or "")
    if not m:
        return None
    ads = ((json.loads(json.loads(m.group(1))).get("adListPagination") or {}).get("adList") or {}).get("ads") or []
    out = []
    for a in ads:
        if (a.get("origin") or {}).get("provider") == "fotocasa_pro":
            continue
        desc = a.get("description") or ""
        p = re.search(r"(\d{1,2})\s*[ºª°]?\s*(?:planta|piso)\b", desc, re.I)
        out.append({
            "id": "ma" + str(a["id"]),
            "precio": ((a.get("price") or {}).get("cashPrice") or {}).get("value") or 0,
            "m2": _tag(a, "metros cuadrados"), "hab": _tag(a, "dormitorios"), "banos": _tag(a, "baños"),
            "planta": int(p.group(1)) if p else None, "planta_txt": None,
            "ascensor": True if re.search(r"con ascensor", desc, re.I) else None,
            "terraza": False, "garaje": False, "estado_cod": None, "tipo": "Flat",
            "municipio": ((a.get("location") or {}).get("city") or {}).get("name") or "",
            "barrio": a.get("title") or "", "distrito": "",
            "lat": None, "lon": None,
            "fotos": ["https://" + i if not i.startswith("http") else i for i in a.get("images") or []],
            "n_fotos": len(a.get("images") or []),
            "descripcion": desc,
            "url": BASE + a.get("url", ""),
            "anunciante": a.get("seoTitle") or "",
            "particular": a.get("sellerType") == "private",
            "ocupado": False, "subasta": False, "nuda": False, "alquilado": False, "sin_visitas": False,
            "rebajado": False, "fuente": "milanuncios",
        })
    return out
