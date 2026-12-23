"""Lectura de anuncios de fotocasa (búsqueda y ficha) a partir del JSON de la página."""
import json
import re
import time
import urllib.parse
import urllib.request

BASE = "https://www.fotocasa.es"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
_PROPS = re.compile(r'id="__initial_props__"[^>]*>(.*?)</script>', re.S)


def _get(url, intentos=3):
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "es-ES,es;q=0.9"})
            return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(3 * (i + 1))
        except Exception:
            time.sleep(3 * (i + 1))
    return None


def _props(html):
    if not html:
        return None
    m = _PROPS.search(html)
    return json.loads(m.group(1)) if m else None


def buscar(operacion, municipio, pagina=1, **params):
    """operacion: 'comprar' | 'alquiler'. Devuelve (lista_de_anuncios, total) o (None, 0) si falla."""
    ruta = f"/es/{operacion}/viviendas/{municipio}/todas-las-zonas/l"
    if pagina > 1:
        ruta += f"/{pagina}"
    q = {k: v for k, v in params.items() if v is not None}
    url = BASE + ruta + ("?" + urllib.parse.urlencode(q) if q else "")
    d = _props(_get(url))
    if d is None:
        return None, 0
    res = (d.get("initialSearch") or {}).get("result") or {}
    total = (res.get("counters") or {}).get("realEstates", 0)
    return [normalizar(r) for r in res.get("realEstates") or []], total


def _planta(codigo):
    """En la búsqueda fotocasa codifica la planta: 6=1.ª, 7=2.ª … (código-5). ≤5 = bajo/entresuelo/principal."""
    if codigo is None:
        return None
    return max(0, codigo - 5)


def normalizar(r):
    f = {x["key"]: x.get("value") for x in r.get("features") or []}
    dyn = set(r.get("dynamicFeatures") or [])
    a = r.get("address") or {}
    return {
        "id": str(r.get("id")),
        "precio": r.get("rawPrice") or 0,
        "m2": f.get("surface") or 0,
        "hab": f.get("rooms") or 0,
        "banos": f.get("bathrooms") or 0,
        "planta": _planta(f.get("floor")),
        "ascensor": True if "elevator" in f else None,   # None = no consta (se confirma en la ficha)
        "terraza": "terrace" in f or "balcony" in f,
        "garaje": "parking" in f,
        "estado_cod": f.get("conservationStatus"),
        "tipo": r.get("buildingSubtype") or r.get("buildingType"),
        "municipio": (a.get("municipality") or "").strip(),
        "barrio": (a.get("neighborhood") or a.get("district") or "").strip(),
        "distrito": (a.get("district") or "").strip(),
        "lat": (r.get("coordinates") or {}).get("latitude"),
        "lon": (r.get("coordinates") or {}).get("longitude"),
        "fotos": [m["src"] for m in r.get("multimedia") or [] if m.get("type") == "image"],
        "descripcion": r.get("description") or "",
        "url": BASE + ((r.get("detail") or {}).get("es-ES") or ""),
        "anunciante": r.get("clientAlias") or "",
        "particular": r.get("clientType") == "private",
        "ocupado": bool(r.get("isOccupied")) or "IS_OCCUPIED" in dyn,
        "subasta": bool(r.get("isAuctioned")) or "IS_AUCTIONED" in dyn,
        "nuda": bool(r.get("isBareOwnership")),
        "alquilado": bool(r.get("isRentedWithTenants")) or "IS_RENTED" in dyn,
        "sin_visitas": "NO_VISIT_ALLOWED" in dyn,
        "rebajado": bool(r.get("reducedPrice")),
        "dias": ((r.get("date") or {}).get("diff"), (r.get("date") or {}).get("unit")),
    }


def ficha(url):
    """Completa planta, ascensor y estado con los textos de la ficha del anuncio."""
    d = _props(_get(url))
    if not d:
        return {}

    def buscar_lista(o):
        if isinstance(o, dict):
            if "featuresList" in o:
                return o["featuresList"]
            for v in o.values():
                r = buscar_lista(v)
                if r:
                    return r
        elif isinstance(o, list):
            for v in o:
                r = buscar_lista(v)
                if r:
                    return r
        return None

    out = {}
    for f in buscar_lista(d) or []:
        lab, val = f.get("label"), f.get("value")
        if lab == "elevator":
            out["ascensor"] = str(val).upper() == "YES"
        elif lab == "conservationState":
            out["estado"] = val
        elif lab == "floor":
            out["planta_txt"] = val
            m = re.match(r"(\d+)", str(val))
            out["planta"] = int(m.group(1)) if m else 0
        elif lab == "antiquity":
            out["antiguedad"] = val
        elif lab == "energy" and isinstance(val, dict):
            out["energia"] = val.get("energyEfficiencyRatingType")
    out.setdefault("ascensor", False)
    return out
