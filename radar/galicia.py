"""Casas de pueblo en Galicia para alquilar: ≤60.000 €, pequeñas, a ≤30 min en coche de una ciudad grande,
en una aldea o pueblo con más casas (no aisladas) y por fuera en buen estado (como mucho reforma interior).
Va por el bot de Inversión, una vez al día."""
import datetime as dt
import json
import math
import re
import time
import urllib.parse
import urllib.request

from . import config as C
from . import fotocasa as F
from .main import OBRAS

PROVINCIAS = ["a-coruna-provincia", "pontevedra-provincia", "ourense-provincia", "lugo-provincia"]
CIUDADES = {  # centro de cada ciudad grande
    "A Coruña": (43.3623, -8.4115), "Santiago": (42.8782, -8.5448), "Vigo": (42.2406, -8.7207),
    "Pontevedra": (42.4310, -8.6444), "Ourense": (42.3358, -7.8639), "Lugo": (43.0097, -7.5568),
    "Ferrol": (43.4832, -8.2369),
}
MUNIS_CIUDAD = {"A Coruña Capital", "Santiago de Compostela", "Vigo", "Pontevedra Capital", "Ourense Capital",
                "Lugo Capital", "Ferrol"}
TIPOS_CASA = {"House_Chalet", "SemidetachedHouse", "TerracedHouse", "CountryHouse", "Village_house",
              "VillageHouse", "Rustic", "Chalet"}

# ruina o problemas de fuera → fuera siempre
RUINA = re.compile(r"ruina|ruinos|derrib|sin tejado|tejado (a|para) (reparar|arreglar|cambiar|rehacer)|"
                   r"cubierta (a|para) (reparar|arreglar|cambiar|rehacer)|hundid|a rehabilitar|para rehabilitar|"
                   r"rehabilitaci[oó]n integral|reconstru|solo (los )?muros|paredes de piedra sin|sin luz ni agua|"
                   r"sin (agua|luz|electricidad)|no habitable|inhabitable|para restaurar|a restaurar|"
                   r"reforma integral|solo (es )?(un )?(pajar|alpendre|palleira|almac[eé]n)", re.I)
# señales de que lo de fuera está bien aunque el anuncio diga «a reformar»
FUERA_BIEN = re.compile(r"(tejado|cubierta|fachada|exterior)[^.]{0,40}(nuev|reparad|renovad|buen estado|perfecto|"
                        r"impecable|rehecho|reformad|cambiad)|(nuev[oa]|reciente)s? (tejado|cubierta|fachada)|"
                        r"para entrar a vivir|lista para vivir|habitable|solo (necesita|requiere) (pintura|"
                        r"actualizar|modernizar)|reforma (solo )?interior|actualizar (el )?interior|"
                        r"estructura en buen estado", re.I)
AISLADA = re.compile(r"\baislad[ao]|sin vecinos|lejos de todo|en plena naturaleza sin|totalmente independiente "
                     r"en medio", re.I)

UA = "radar-vivienda/1.0 (uso personal)"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def _json(url, data=None, timeout=30):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
    try:
        return json.load(urllib.request.urlopen(req, timeout=timeout))
    except Exception:  # noqa: BLE001
        return None


def minutos_coche(p, q):
    d = _json(f"https://router.project-osrm.org/route/v1/driving/{p[1]},{p[0]};{q[1]},{q[0]}?overview=false")
    if d and d.get("code") == "Ok":
        return d["routes"][0]["duration"] / 60
    return None


def ciudad_cercana(p):
    """(ciudad, minutos) de la ciudad grande más cercana en coche, mirando las dos más próximas en línea recta."""
    orden = sorted(CIUDADES.items(), key=lambda kv: km(p, kv[1]))[:2]
    mejor = None
    for nombre, c in orden:
        if km(p, c) > 32:
            continue
        m = minutos_coche(p, c)
        time.sleep(1)
        if m is not None and (mejor is None or m < mejor[1]):
            mejor = (nombre, m)
    return mejor


def nucleo(p):
    """Nombre de la aldea/pueblo y nº de edificios a ≤150 m (None si Overpass no responde)."""
    d = _json("https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=18&addressdetails=1"
              f"&lat={p[0]}&lon={p[1]}")
    time.sleep(1.1)
    a = (d or {}).get("address") or {}
    lugar = next((a[k] for k in ("hamlet", "village", "town", "suburb", "neighbourhood", "isolated_dwelling")
                  if a.get(k)), None)
    aislada = bool(a.get("isolated_dwelling")) and not any(a.get(k) for k in ("hamlet", "village", "town"))
    q = f"[out:json][timeout:20];way[building](around:150,{p[0]},{p[1]});out count;"
    edificios = None
    for url in OVERPASS:
        r = _json(url, urllib.parse.urlencode({"data": q}).encode(), timeout=35)
        if r and r.get("elements"):
            edificios = int(r["elements"][0].get("tags", {}).get("ways", 0))
            break
        time.sleep(2)
    return lugar, aislada, edificios


def alquileres(estado):
    """Alquileres de Galicia (fuera de las 7 ciudades) con coordenadas; se renuevan cada 7 días."""
    g = estado.setdefault("galicia", {})
    r = g.get("alquileres")
    if r and (dt.date.today() - dt.date.fromisoformat(r["fecha"])).days < 7:
        return r["lista"]
    lista = []
    for prov in PROVINCIAS:
        for pag in range(1, 41):
            l, _ = F.buscar("alquiler", prov, pag)
            if not l:
                break
            for x in l:
                if x["lat"] and 40 <= (x["m2"] or 0) <= 150 and 250 <= x["precio"] <= 2000 \
                        and x["municipio"] not in MUNIS_CIUDAD and (x["tipo"] or "") not in ("Room",):
                    lista.append([round(x["lat"], 5), round(x["lon"], 5), x["m2"], x["precio"]])
            time.sleep(0.4)
    if len(lista) < 50:
        return (r or {}).get("lista", [])
    g["alquileres"] = {"fecha": dt.date.today().isoformat(), "lista": lista}
    return lista


def renta_pueblo(alq, x):
    """Alquiler prudente: percentil 30 de alquileres cercanos (≤12 km, si no ≤20 km) de tamaño parecido, −10 %."""
    p = (x["lat"], x["lon"])
    m2 = min(x["m2"], 90)
    for radio in (12, 20):
        cerca = sorted(a[3] for a in alq if km(p, (a[0], a[1])) <= radio and 0.6 * m2 <= a[2] <= 1.5 * m2)
        if len(cerca) >= 5:
            return cerca[int(len(cerca) * 0.30)] * 0.9, f"{len(cerca)} alquileres a ≤{radio} km, −10 % por ser aldea"
    return None, None


def modo_galicia(estado, bot, prueba=False):
    g = estado.setdefault("galicia", {})
    primera = not g.get("inicializado")
    hoy = dt.date.today().isoformat()
    alq = alquileres(estado)
    nuevos = []
    for prov in PROVINCIAS:
        for pag in range(1, 81 if primera else 6):
            l, _ = F.buscar("comprar", prov, pag, minPrice=C.GAL_PRECIO_MIN, maxPrice=C.GAL_PRECIO_MAX,
                            sortType="publicationDate")
            time.sleep(0.4)
            if not l:
                break
            vistos_pag = 0
            for x in l:
                clave = f"gal:{x['id']}"
                if clave in estado["vistos"]:
                    vistos_pag += 1
                    continue
                estado["vistos"][clave] = hoy
                nuevos.append(x)
            if not primera and vistos_pag == len(l):
                break  # ya hemos llegado a lo visto
    print(f"galicia: {len(nuevos)} anuncios nuevos, {len(alq)} alquileres de referencia")
    pre = []
    for x in nuevos:
        if (x["tipo"] or "") not in TIPOS_CASA or not x["lat"]:
            continue
        if x["ocupado"] or x["subasta"] or x["nuda"] or x["alquilado"] or x["sin_visitas"]:
            continue
        if not (C.GAL_M2_MIN <= (x["m2"] or 0) <= C.GAL_M2_MAX) or x["hab"] < 1 or len(x["fotos"]) < C.GAL_FOTOS_MIN:
            continue
        if RUINA.search(x["descripcion"]) or AISLADA.search(x["descripcion"]):
            continue
        p = (x["lat"], x["lon"])
        if min(km(p, c) for c in CIUDADES.values()) > 32:
            continue
        renta, fuente = renta_pueblo(alq, x)
        if not renta:
            continue
        # corte rápido suponiendo reforma interior
        if renta * 12 / (x["precio"] * 1.10 + x["m2"] * C.GAL_REFORMA_INTERIOR_M2) * 100 < C.GAL_RENTAB_MIN:
            continue
        pre.append((x, renta, fuente))
    finales = []
    vistas = []
    for x, renta, fuente in sorted(pre, key=lambda t: -t[1] / t[0]["precio"])[:100]:
        det = F.ficha(x["url"])
        time.sleep(0.5)
        x.update({k: v for k, v in det.items() if v is not None})
        est = x.get("estado") or ""
        obras = OBRAS.search(x["descripcion"]) or est in ("A reformar", "Para reformar")
        fuera_bien = FUERA_BIEN.search(x["descripcion"])
        if obras and not fuera_bien:
            continue  # «para reformar» sin decir que tejado/fachada estén bien: fuera
        # a estos precios el estado que pone la agencia no es fiable (p. ej. «Muy bien» con el techo hundido):
        # siempre se cuenta una reforma interior
        extra = x["m2"] * C.GAL_REFORMA_INTERIOR_M2
        nota_estado = (f"anuncio: {est or 'estado no consta'}"
                       + ("; dice que lo de fuera está bien" if fuera_bien else "")
                       + f" · cuento {C.GAL_REFORMA_INTERIOR_M2} €/m² de reforma interior por prudencia")
        # la misma casa anunciada por otra agencia (las agencias mueven el punto del mapa)
        if any(v[0] == x["m2"] and v[1] == x["hab"] and km((x["lat"], x["lon"]), v[2]) < 3 for v in vistas):
            continue
        vistas.append((x["m2"], x["hab"], (x["lat"], x["lon"])))
        p = (x["lat"], x["lon"])
        cc = ciudad_cercana(p)
        if not cc or cc[1] > C.GAL_MINUTOS_MAX:
            continue
        lugar, aislada, edificios = nucleo(p)
        if aislada or (edificios is not None and edificios < C.GAL_EDIFICIOS_MIN):
            continue
        coste = x["precio"] * 1.10 + extra
        rentab = renta * 12 / coste * 100
        if rentab < C.GAL_RENTAB_MIN:
            continue
        finales.append((rentab, x, renta, fuente, coste, extra, nota_estado, cc, lugar, edificios))
    finales.sort(key=lambda t: -t[0])
    tope = 10 if primera else C.GAL_MAX_AVISOS_DIA
    if finales and not prueba:
        bot.texto_todos(f"🏡 <b>Casas de pueblo en Galicia</b> (≤{C.GAL_PRECIO_MAX // 1000}k, a ≤{C.GAL_MINUTOS_MAX} min "
                        f"de ciudad, con vecinos y por fuera bien): {len(finales)} "
                        + ("encajan ahora mismo" if primera else "nuevas hoy")
                        + (f"; te paso las {tope} mejores" if len(finales) > tope else ""))
    for rentab, x, renta, fuente, coste, extra, nota_estado, cc, lugar, edificios in finales[:tope]:
        vida = f"aldea/pueblo: {lugar}" if lugar else "núcleo no identificado"
        if edificios is not None:
            vida += f" · {edificios} edificios a ≤150 m"
        txt = "\n".join([
            f"🏡 <b>{x['municipio']}</b>" + (f" · {lugar}" if lugar else ""),
            f"💶 <b>{F_eur(x['precio'])}</b> · {x['m2']} m² · {x['hab']} hab · {x['banos']} baños",
            f"🚗 {round(cc[1])} min en coche a {cc[0]}",
            f"🏘️ {vida}",
            f"🔑 Alquiler estimado {F_eur(round(renta, -1))}/mes ({fuente})",
            f"📊 Rentabilidad <b>{rentab:.1f} %</b> sobre {F_eur(coste)} (con ITP y gastos"
            + (f" y {F_eur(extra)} de reforma interior" if extra else "") + ")",
            f"🧱 {nota_estado}",
            "⚠️ Mira las fotos del tejado y la fachada, y en el mapa que haya casas alrededor",
            f"📸 {len(x['fotos'])} fotos",
        ])
        print("GALICIA\n" + txt + "\n" + x["url"] + "\n")
        if not prueba:
            bot.anuncio(txt, x["url"], x["fotos"][0] if x["fotos"] else None)
            time.sleep(0.5)
    g["inicializado"] = True
    print(f"galicia: {len(pre)} preseleccionadas, {len(finales)} avisables")


def F_eur(n):
    return f"{n:,.0f} €".replace(",", ".")
