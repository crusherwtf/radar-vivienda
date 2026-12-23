"""Pisos en venta de Solvia (servicer de CaixaBank/Sabadell…) en Mallorca. Devuelve el mismo formato que fotocasa.
solvia.es es una SPA de Angular: el listado sale de una API JSON del mismo dominio (sin clave ni navegador):
  POST /api/inmuebles/v2/buscarInmuebles  {"tipoOperacion":"COMPRA","idProvincia":"07","idCategoriaTipoVivienda":"1",
                                          "paginacion":{"numeroPagina":0,"tamanoPagina":100}}   (página 0-based)
  GET  /api/inmuebles/v3/{id}             ficha completa (descripción, coordenadas, origen del producto)
El filtro de precio del listado no se aplica (devuelve toda Baleares, ~105 viviendas): se filtra aquí.
Menorca/Ibiza/Formentera se descartan por las coordenadas de la ficha."""
import json
import re
import time
import urllib.request

from . import config as C

BASE = "https://www.solvia.es"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
HEAD = {"User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json",
        "Accept-Language": "es-ES,es;q=0.9", "x-solv-idioma": "1", "x-solv-client": "web", "x-solv-land": "0",
        "Origin": BASE, "Referer": BASE + "/es/comprar/viviendas/balears-illes"}
# Mallorca: lon 2.3-3.5 y lat 39.25-39.98 (Ibiza/Formentera < 1.7, Menorca > 3.7)
LON, LAT = (2.3, 3.5), (39.25, 39.98)
# atributos de la ficha que interesan para clasificar (el resto es ruido de «cerca hay metro»…)
ATRIBUTOS = re.compile(r"planta|ascensor|ocup|posesi|alquil|inquilin|estado|situaci", re.I)


def _llamar(ruta, cuerpo=None, intentos=4):
    """GET (cuerpo=None) o POST JSON con reintentos: Cloudflare da 502 a ratos."""
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    for i in range(intentos):
        try:
            req = urllib.request.Request(BASE + ruta, data=datos, headers=HEAD, method="POST" if datos else "GET")
            return json.loads(urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):
                return None
            time.sleep(4 * (i + 1))
        except Exception:  # noqa: BLE001
            time.sleep(4 * (i + 1))
    return None


def _foto(u):
    return (u or "").replace("\\", "/")


def _url(l):
    """Misma composición que el JS de la web: /es/propiedades/comprar/{tipo}-{poblacion}-{n}-dormitorios-{promo}-{id}."""
    s = f"{l['tipoVivienda']['nombre']}-{l['poblacion']['nombre'].replace('/', '-')}"
    if l.get("totalDormitorios"):
        s += f"-{l['totalDormitorios']}-{'dormitorios' if l['totalDormitorios'] > 1 else 'dormitorio'}"
    if (l.get("promocion") or {}).get("id"):
        s += f"-{l['promocion']['id']}"
    s += f"-{l['idVivienda']}"
    s = s.lower().replace(" ", "-").replace("'", "-")
    for a, b in zip("áàäéèëíìïóòöúùüñ", "aaaeeeiiiooouuuny"):
        s = s.replace(a, b)
    s = re.sub(r"[^a-z0-9/-]", "", s)
    return f"{BASE}/es/propiedades/comprar/{s}"


def _normalizar(l, f):
    """l = fila del listado, f = ficha v3."""
    db = f.get("datosBasicos") or {}
    geo = db.get("geo") or {}
    dyn = {(a.get("atributo") or {}).get("atributo", ""): (a.get("atributo") or {}).get("valor", "")
           for a in f.get("caracteristicasDinamicas") or []}
    extra = [f"{k}: {v}" for k, v in dyn.items() if ATRIBUTOS.search(k)]
    desc = (f.get("textoDescripcion") or "").replace("\r", " ").strip()
    if extra:
        desc += " | " + " · ".join(extra)
    planta = next((int(re.search(r"\d+", v).group(0)) for k, v in dyn.items() if "planta" in k.lower() and re.search(r"\d+", v)), None)
    ascensor = next((v.upper().startswith("S") for k, v in dyn.items() if "ascensor" in k.lower()), None)
    fotos = [_foto(i["url"]) for i in f.get("listaImagenesInmueble_vPC") or [] if i.get("url")] or \
            [_foto(u) for u in l.get("listaImagenesInmueble_vPC") or []]
    nota = None
    if l.get("enSubasta"):
        fin = (l.get("fechaFinSubasta") or "")[:10]
        nota = "Subasta ONLINE de Solvia (venta del banco, no judicial)" + (f" hasta el {fin[8:]}/{fin[5:7]}/{fin[:4]}" if fin else "")
    return {
        "id": "sv" + str(l["idVivienda"]),
        "precio": l.get("precio") or 0,
        "m2": l.get("m2") or 0, "hab": l.get("totalDormitorios") or 0, "banos": l.get("totalBanyos") or 0,
        "planta": planta, "planta_txt": None, "ascensor": ascensor,
        "terraza": False, "garaje": bool((db.get("caracteristicas") or {}).get("garaje")), "estado_cod": None,
        "tipo": (l.get("tipoVivienda") or {}).get("nombre") or "Piso",
        "municipio": (l.get("poblacion") or {}).get("nombre") or "",
        "barrio": l.get("direccion") or "", "distrito": "",
        "lat": geo.get("latitud"), "lon": geo.get("longitud"),
        "fotos": fotos, "n_fotos": len(fotos),
        "descripcion": desc,
        "url": _url(l),
        "anunciante": "Solvia", "origen": db.get("fichaOrigenProducto") or (f.get("datosBasicos") or {}).get("origenProducto") or "",
        "particular": False,
        "ocupado": bool(l.get("sinPosesion")),
        "subasta": False,   # la «subasta» de Solvia es una venta online del banco: se avisa en `nota`, no se descarta
        "nuda": False, "alquilado": False, "sin_visitas": False,
        "rebajado": bool(l.get("precioAntes")), "fuente": "solvia", "nota": nota,
    }


def buscar(precio_max=None):
    """Viviendas de Mallorca ≤ precio_max. None si la API no responde."""
    precio_max = precio_max or C.BAN_PRECIO_MAX
    filas, pag = [], 0
    while pag < 6:
        j = _llamar("/api/inmuebles/v2/buscarInmuebles",
                    {"tipoOperacion": "COMPRA", "idProvincia": "07", "idCategoriaTipoVivienda": "1",
                     "paginacion": {"numeroPagina": pag, "tamanoPagina": 100}})
        if j is None:
            return None if not filas else _detalles(filas, precio_max)
        filas += j.get("inmuebles") or []
        if not (j.get("paginacion") or {}).get("hayPaginaSiguiente"):
            break
        pag += 1
        time.sleep(1)
    return _detalles(filas, precio_max)


def _detalles(filas, precio_max):
    out = []
    for l in filas:
        if not 0 < (l.get("precio") or 0) <= precio_max:
            continue
        f = _llamar(f"/api/inmuebles/v3/{l['id']}")
        time.sleep(0.8)
        if not f:
            continue
        x = _normalizar(l, f)
        if x["lat"] and x["lon"] and not (LAT[0] <= x["lat"] <= LAT[1] and LON[0] <= x["lon"] <= LON[1]):
            continue  # Menorca, Ibiza o Formentera
        out.append(x)
    return out
