"""Fincas y solares para EDIFICAR en Mallorca cuyo dueño admite PERMUTA (petición del usuario, 24-nov-2026).
Permuta = el dueño cambia el suelo por obra (pisos o casas ya construidos) en vez de cobrarlo todo en dinero.

Sin tope de precio ni de distancia: con permuta el precio de salida importa menos. Se avisa al bot de Mallorca con la
distancia a tu trabajo y el resto de criterios de radar/fincas.py (edificable, nada de huertos, cuotas, okupas…).

Portales que se pueden leer sin que bloqueen:
  - fotocasa: todos los terrenos de Mallorca (el listado trae la descripción entera).
  - pisos.com: todos los terrenos de la isla; el listado corta el texto, así que se lee la ficha de cada anuncio NUEVO
    (como mucho C.PER_FICHAS_POR_VUELTA por pasada; el resto en las siguientes).
  - milanuncios: búsqueda «permuta» en terrenos de Baleares (fuera «busco/compro»: eso es demanda, no oferta).
  - idealista: no deja leerse desde fuera. Va por el Apps Script (búsqueda guardada «FINCAS PERMUTA»).
  habitaclia y yaencontre devuelven vacío a los robots (probado el 24-nov-2026).
"""
import datetime as dt
import json
import re
import time

from . import config as C
from . import fincas as FI
from . import fotocasa as F
from . import pisoscom as P
from .milanuncios import BASE as MA_BASE, _PROPS as MA_PROPS, _tag as ma_tag
from .galicia import minutos_coche
from .main import eur

PERMUTA = re.compile(r"permut|a cambio de (obra|pisos?|viviendas?|unidades|m2|metros)|cambio por (obra|pisos?|viviendas?)|"
                     r"pago en (obra|especie)|entrega de (pisos|viviendas|obra)|(parte|pago) en (pisos|viviendas)", re.I)
# en un solar para promover es normal hablar de aparcamientos, trasteros o alquilar los pisos: aquí no descartan
TRAMPA = re.compile(r"proindiviso|pro indiviso|participaci[oó]n (del|de un|indivisa)|\b(?!100)\d{1,2}(,\d+)? ?% (de la (finca|parcela|propiedad)|indiviso)|"
                    r"cesi[oó]n de remate|nuda propiedad|usufructo|plaza de garaje en venta|se alquila|"
                    r"aprovechamiento urban[ií]stico|unidad de (actuaci[oó]n|ejecuci[oó]n)|\bUE-?\d|(solar|suelo|terreno|parcela) urbanizable|en junta de compensaci", re.I)
DEMANDA = re.compile(r"\bbusc(o|amos|a)\b|\bbuscos?\b|\bcompr(o|amos)\b|\bnecesit(o|amos)\b|\bse busca", re.I)


def _fotocasa():
    for p in range(1, 60):
        ruta = "/es/comprar/terrenos/mallorca/todas-las-zonas/l" + (f"/{p}" if p > 1 else "")
        d = F._props(F._get(F.BASE + ruta + "?sortType=publicationDate"))
        rs = (((d or {}).get("initialSearch") or {}).get("result") or {}).get("realEstates") or []
        if not rs:
            break
        for r in rs:
            if not PERMUTA.search(r.get("description") or ""):
                continue
            x = F.normalizar(r)
            x["subtipo"], x["fuente"] = r.get("buildingSubtype"), "fotocasa"
            x["n_fotos"] = len(x["fotos"])
            yield x
        time.sleep(0.8)


def _pisoscom(leidos, hoy):
    """Lee la ficha solo de los anuncios que no se han leído nunca (la descripción del listado viene cortada)."""
    fichas = 0
    for p in range(1, 40):
        lista = P.buscar("isla_de_mallorca", C.PER_PRECIO_TECHO, p, tipo="terrenos")
        if not lista:
            break
        for x in lista:
            if x["id"] in leidos:
                continue
            if not PERMUTA.search(x["descripcion"]):
                if fichas >= C.PER_FICHAS_POR_VUELTA:
                    continue
                f = P.ficha(x["url"])
                fichas += 1
                time.sleep(0.6)
                if not f:
                    continue
                x["descripcion"] = f.get("descripcion") or x["descripcion"]
                x["n_fotos"] = f.get("n_fotos") or x.get("n_fotos")
            leidos[x["id"]] = hoy
            if PERMUTA.search(x["descripcion"]):
                x["titulo"] = x.get("barrio", "")
                x["_ficha_leida"] = True
                yield x
        time.sleep(0.8)
    print(f"permutas: {fichas} fichas de pisos.com leídas")


def _milanuncios():
    for p in range(1, 6):
        h = P._get(f"{MA_BASE}/terrenos-en-venta-en-baleares/?s=permuta&orden=date&pagina={p}")
        m = MA_PROPS.search(h or "")
        if not m:
            break
        ads = ((json.loads(json.loads(m.group(1))).get("adListPagination") or {}).get("adList") or {}).get("ads") or []
        if not ads:
            break
        for a in ads:
            loc = a.get("location") or {}
            if (loc.get("province") or {}).get("name") != "Baleares":
                continue
            if (a.get("origin") or {}).get("provider") == "fotocasa_pro":
                continue  # ya se lee en fotocasa
            desc = f"{a.get('title') or ''}. {a.get('description') or ''}"
            if DEMANDA.search(desc) or not PERMUTA.search(desc):
                continue
            yield {
                "id": "ma" + str(a["id"]), "fuente": "milanuncios",
                "precio": ((a.get("price") or {}).get("cashPrice") or {}).get("value") or 0,
                "m2": ma_tag(a, "metros cuadrados"), "subtipo": None,
                "municipio": (loc.get("city") or {}).get("name") or "", "barrio": "", "titulo": a.get("title") or "",
                "lat": None, "lon": None,
                "fotos": ["https://" + i if not i.startswith("http") else i for i in a.get("images") or []],
                "n_fotos": len(a.get("images") or []),
                "descripcion": desc, "url": MA_BASE + a.get("url", ""),
                "particular": a.get("sellerType") == "private", "rebajado": False,
                "ocupado": False, "subasta": False, "nuda": False,
            }
        time.sleep(0.8)


def evaluar(x):
    if x.get("nuda"):
        return "nuda propiedad"
    if FI.OTRA_ISLA.search(x["municipio"] or ""):
        return "otra isla"
    if DEMANDA.search(f"{x.get('titulo', '')} {x['descripcion'][:200]}"):
        return "busca, no vende"
    n = x.get("n_fotos") or len(x["fotos"])
    tipo, motivo = FI.clasificar(x, TRAMPA)
    if motivo:
        return motivo
    if tipo == "rústico" and n < C.FIN_FOTOS_MIN:
        return f"solo {n} fotos"
    x["suelo"] = tipo
    return None


def texto(x):
    m2 = x["m2"] or 0
    frase = PERMUTA.search(x["descripcion"])
    trozo = x["descripcion"][max(0, frase.start() - 90): frase.end() + 120].strip() if frase else ""
    lin = [
        f"🔁 <b>Admite PERMUTA</b> · {'Solar urbano' if x['suelo'] == 'urbano' else 'Finca rústica (dice edificable)'} "
        f"en <b>{x['municipio']}</b>",
        f"💶 <b>{eur(x['precio']) if x['precio'] > 1 else 'precio a consultar'}</b> · {m2 or '¿?'} m²"
        + (f" · {eur(x['precio'] / m2)}/m²" if m2 and x["precio"] > 1 else ""),
    ]
    if x.get("minutos"):
        lin.append(f"🚗 {x['minutos']:.0f} min a tu trabajo")
    else:
        lin.append("🚗 sin ubicación exacta: mira en el mapa a cuánto queda")
    if trozo:
        lin.append("📝 «…" + trozo.replace("<", "‹").replace(">", "›") + "…»")
    if re.search(r"subasta|okupa|ocupad", x["descripcion"], re.I) or x.get("ocupado") or x.get("subasta"):
        x["subasta"] = x.get("subasta") or bool(re.search("subasta", x["descripcion"], re.I))
        x["ocupado"] = x.get("ocupado") or bool(re.search("okupa|ocupad", x["descripcion"], re.I))
    if x.get("ocupado") or x.get("subasta"):
        lin.append("⚠️ " + " y ".join(k for k, v in (("ocupado", x.get("ocupado")), ("en subasta", x.get("subasta"))) if v))
    if x["suelo"] == "rústico":
        lin.append("⚠️ Rústico: pide la <b>cédula urbanística</b> antes de nada (parcela mínima, zona protegida)")
    else:
        lin.append("ℹ️ Pregunta la edificabilidad (m² de techo y alturas) y cuántos pisos o m² construidos pide a cambio")
    n = x.get("n_fotos") or len(x["fotos"])
    lin.append(f"📸 {n} fotos · {x['fuente']}" + (" · particular" if x.get("particular") else ""))
    return "\n".join(lin)


def modo_permutas(estado, bot, prueba=False):
    hoy = dt.date.today().isoformat()
    vistos = estado.setdefault("per_vistos", {})
    leidos = estado.setdefault("per_pc_leidos", {})
    huellas = estado.setdefault("fin_huellas", {})  # compartidas con fincas: el mismo solar no llega dos veces
    marcar = bool(bot.subs) and not prueba
    enviados, ya = 0, set()
    fuentes = [_fotocasa(), _pisoscom(leidos if marcar else dict(leidos), hoy), _milanuncios()]
    for gen in fuentes:
        for x in gen:
            h = FI._huella(x)
            if x["id"] in vistos or h in huellas or h in ya:
                continue
            ya.add(h)
            motivo = evaluar(x)
            if not motivo and x["lat"] and x["lon"]:
                x["minutos"] = minutos_coche((x["lat"], x["lon"]), FI.ORIGEN)
                time.sleep(1)
            if marcar:
                vistos[x["id"]] = hoy
            if motivo:
                print("permuta descartada", x["fuente"], x["municipio"], x["precio"], x["m2"], "→", motivo)
                continue
            if marcar:
                huellas[h] = hoy
            txt = texto(x)
            print("PERMUTA\n" + txt + "\n" + x["url"] + "\n")
            enviados += 1
            if not prueba:
                bot.anuncio(txt, x["url"], x["fotos"][0] if x["fotos"] else None)
                time.sleep(0.5)
    limite = (dt.date.today() - dt.timedelta(days=180)).isoformat()
    for d in (vistos, leidos):
        for k in [k for k, v in d.items() if v < limite]:
            del d[k]
    print(f"permutas: {enviados} avisos")
    return enviados
