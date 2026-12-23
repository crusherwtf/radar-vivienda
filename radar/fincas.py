"""Fincas y solares en Mallorca donde se pueda EDIFICAR una casa, hasta 100.000 € (petición del usuario, 5-nov-2026).
Fuentes: fotocasa (terrenos de toda Mallorca) y pisos.com (terrenos de la isla de Mallorca). Bot Mallorca.

El portal no dice si el terreno es urbano o rústico: se deduce del texto.
  - Solar / suelo urbano → vale (mínimo C.FIN_URBANO_M2_MIN m²).
  - Rústico → en Mallorca solo se puede hacer vivienda con parcela grande (≈14.000 m² en suelo rústico común según el
    PTI; más en zonas protegidas, y varios municipios lo limitan aún más). Solo pasa si el anuncio dice que es
    edificable y tiene ≥ C.FIN_RUSTICO_M2_MIN m²; siempre lleva el aviso de pedir la cédula urbanística.
  - Huertos, «no edificable», casetas de aperos, suelo industrial, urbanizable sin desarrollar, proindivisos… fuera.
"""
import os
import datetime as dt
import re
import time

from . import config as C
from . import fotocasa as F
from . import pisoscom as P
from .galicia import minutos_coche
from .main import eur

# Punto desde el que se miden los minutos en coche: secreto RADAR_ORIGEN («lat,lon»). Sin él, el centro de Palma.
ORIGEN = tuple(float(x) for x in (os.environ.get("RADAR_ORIGEN") or "39.5696,2.6502").split(","))

URBANO = re.compile(r"\bsolar(es)?\b|suelo urban[oa]|(terreno|parcela|finca) urban[oa]|calificad[oa] como urban|"
                    r"urbano consolidado|zona urbana|entre medianeras|unifamiliar (aislada|adosada|entre)|plurifamiliar|"
                    r"edificabilidad|coeficiente de edificab|ocupaci[oó]n (m[aá]xima|del \d)|altura (m[aá]xima|permitida)|"
                    r"\bPB ?\+ ?\d|planta baja (\+|y) \d|todos los servicios|servicios (urbanos|a pie de)|"
                    r"urbanizaci[oó]n consolidada|dentro del (casco|n[uú]cleo) urbano|en (pleno )?casco urbano|"
                    r"(en|dentro de) (la )?urbanizaci[oó]n", re.I)
RUSTICO = re.compile(r"r[uú]stic|no urbanizable|regad[ií]o|secano|marjal|cultivo|almendro|olivo|algarrob|frutal|aperos|huerto|"
                     r"\bpozo\b|agr[ií]col|agrari|ganad|forestal|\bANEI\b|\bARIP\b|\bAANP\b|\bSRC\b|suelo r[uú]stico", re.I)
EDIFICABLE = re.compile(r"(?<!no )(?<!no es )\bedificable\b|se puede (edificar|construir)|posibilidad de (edificar|construir)|"
                        r"permite (edificar|construir)|apt[oa] para (edificar|construir)|para construir (tu|una|su) (casa|vivienda)|"
                        r"licencia (de obra|concedida|aprobada|en vigor)|proyecto (aprobado|visado|b[aá]sico|de ejecuci)|"
                        r"cédula urban[ií]stica", re.I)
NO_EDIFICABLE = re.compile(r"no (es )?edificable|no urbanizable|no se puede (edificar|construir)|sin posibilidad de (edificar|construir)|"
                           r"no (permite|admite) (edificar|construir)|no (hay|tiene) (posibilidad|opci[oó]n) de (edificar|construir)|"
                           r"no apt[oa] para (edificar|construir)|imposible (edificar|construir)|"
                           r"\bhuerto|caseta de aperos|casita de aperos|aperos de labranza|zona de recreo|para (el )?ocio|"
                           r"fines de semana|caravana|autocaravana|casa (prefabricada|m[oó]vil)|\btiny\b|mobil ?home|"
                           r"suelo (industrial|terciario|dotacional)|uso (industrial|terciario|comercial)|pol[ií]gono industrial|"
                           r"moratoria|vallgornera|cala pi\b|cala llombards|suspensi[oó]n de licencias|licencias suspendidas|\bnave\b|urbanizable (no|sin) (desarrollar|programado|sectorizado)|pendiente de desarrollo|"
                           r"(suelo|uso|zona) (verde|de equipamiento|dotacional)|calificad[oa] como (zona verde|equipamiento)", re.I)
TRAMPA = re.compile(r"proindiviso|pro indiviso|participaci[oó]n|\b(?!100)\d{1,2}(,\d+)? ?% (de la|del|indiviso)|cuota (de|del) \d|"
                    r"subasta|cesi[oó]n de remate|nuda propiedad|usufructo|okupa|ocupad[oa] ilegal|\bbusco\b|\bcompro\b|"
                    r"\bparking\b|aparcamiento|plaza de garaje|trastero|alquiler|se alquila|"
                    r"aprovechamiento urban[ií]stico|unidad de (actuaci[oó]n|ejecuci[oó]n)|\bUE-?\d|(solar|suelo|terreno|parcela) urbanizable|en junta de compensaci", re.I)
# pisos.com mete a veces Menorca/Ibiza o pueblos de alrededor de otra isla
OTRA_ISLA = re.compile(r"menorca|ma[oó]\b|ciutadella|ibiza|eivissa|formentera|sant antoni|santa eul[aà]lia|"
                       r"sant josep|alaior|ferreries|es mercadal|es migjorn|sant llu[ií]s|es castell", re.I)


def m2_en_texto(d):
    m = re.search(r"(\d{1,3}(?:[.,]\d{3})+|\d{2,6})\s*(?:m2|m²|metros)", d, re.I)
    return int(re.sub(r"[.,]", "", m.group(1))) if m else 0


def clasificar(x, trampa=None):
    """(tipo, motivo_descarte). tipo = 'urbano' | 'rústico'. trampa: regex alternativa (las permutas usan una más suave)."""
    trampa = trampa or TRAMPA
    d = f"{x.get('titulo', '')} {x['descripcion']}"
    if not x["m2"]:
        x["m2"] = m2_en_texto(d)
    if trampa.search(d):
        return None, "trampa: " + trampa.search(d).group(0)
    if NO_EDIFICABLE.search(d):
        return None, "no edificable: " + NO_EDIFICABLE.search(d).group(0)
    urb, rus, edi = URBANO.search(d), RUSTICO.search(d), EDIFICABLE.search(d)
    fuerte = re.search(r"suelo urban|solar urban|parcela urban|terreno urban|\bsolar\b", d, re.I)
    # el precio delata al rústico: un solar urbano en Mallorca no baja de ~100 €/m², aunque el anuncio diga «solar»
    barato = x["m2"] and x["precio"] > 1 and x["precio"] / x["m2"] < C.FIN_URBANO_EUR_M2_MIN
    if barato:
        urb = fuerte = None
    if urb and (not rus or fuerte):
        if x["m2"] and x["m2"] < C.FIN_URBANO_M2_MIN:
            return None, f"solar de {x['m2']} m²"
        return "urbano", None
    if x.get("subtipo") in ("Residential", "Solar") and not rus and not barato:
        return "urbano", None
    if rus or not urb:
        if not edi:
            return None, "rústico sin decir que es edificable" if rus else "no dice qué suelo es"
        if (x["m2"] or 0) < C.FIN_RUSTICO_M2_MIN:
            return None, f"rústico de {x['m2']} m² (< {C.FIN_RUSTICO_M2_MIN})"
        return "rústico", None
    return None, "sin clasificar"


def candidatos():
    for p in range(1, 15):
        ruta = "/es/comprar/terrenos/mallorca/todas-las-zonas/l" + (f"/{p}" if p > 1 else "")
        d = F._props(F._get(F.BASE + ruta + f"?maxPrice={C.FIN_PRECIO_MAX}&sortType=publicationDate"))
        rs = (((d or {}).get("initialSearch") or {}).get("result") or {}).get("realEstates") or []
        if not rs:
            break
        for r in rs:
            x = F.normalizar(r)
            x["subtipo"], x["fuente"] = r.get("buildingSubtype"), "fotocasa"
            x["n_fotos"] = len(x["fotos"])
            yield x
        time.sleep(0.8)
    for p in range(1, 15):
        lista = P.buscar("isla_de_mallorca", C.FIN_PRECIO_MAX, p, tipo="terrenos")
        if not lista:
            break
        for x in lista:
            x["titulo"] = x.get("barrio", "")
            yield x
        time.sleep(0.8)


def _huella(x):
    """Mismo terreno en fotocasa y pisos.com: mismo municipio, precio y m² (±1 %)."""
    m = re.sub(r"[^a-z]", "", (x["municipio"] or "").lower())
    return f"{m}|{x['precio']}|{round((x['m2'] or 0) / max(50, (x['m2'] or 0) * 0.01))}"


def evaluar(x):
    if not C.FIN_PRECIO_MIN <= x["precio"] <= C.FIN_PRECIO_MAX:
        return f"precio {x['precio']}"
    if x["ocupado"] or x["subasta"] or x["nuda"]:
        return "ocupado/subasta/nuda"
    if OTRA_ISLA.search(x["municipio"] or ""):
        return "otra isla"
    n = x.get("n_fotos") or len(x["fotos"])
    if not n:
        return "sin fotos"
    tipo, motivo = clasificar(x)
    if motivo:
        return motivo
    # un solar urbano se entiende con 1-2 fotos (se avisa igual, marcado); una finca rústica no
    if tipo == "rústico" and n < C.FIN_FOTOS_MIN:
        return f"solo {n} fotos"
    x["suelo"] = tipo
    return None


def completar(x):
    """pisos.com solo da un trozo del texto en el listado: se relee con la ficha y se vuelve a clasificar."""
    if x["fuente"] == "pisos.com":
        f = P.ficha(x["url"])
        x["descripcion"] = f.get("descripcion") or x["descripcion"]
        x["n_fotos"] = f.get("n_fotos") or x.get("n_fotos")
        m = evaluar(x)
        if m:
            return m
    if x["lat"] and x["lon"]:
        x["minutos"] = minutos_coche((x["lat"], x["lon"]), ORIGEN)
        time.sleep(1)
    if x.get("minutos") and x["minutos"] > C.FIN_MINUTOS_MAX:
        return f"a {x['minutos']:.0f} min del trabajo"
    if not x.get("minutos") and lejos(f"{x['municipio']} {x['barrio']}"):
        return f"lejos ({x['municipio']})"
    return None


def lejos(texto):
    t = (texto or "").lower()
    return next((m for m in C.FIN_LEJOS if re.search(rf"(?<![a-zà-ú']){re.escape(m)}\b", t)), None)


def texto(x):
    m2 = x["m2"] or 0
    itp = x["precio"] * C.FIN_ITP
    casa = C.FIN_CASA_M2 * C.FIN_CASA_EUR_M2
    total = x["precio"] + itp + C.FIN_GASTOS + casa
    sitio = x["barrio"] if x["fuente"] == "fotocasa" and x["barrio"] else ""
    lin = [
        f"🌳 <b>{'Solar urbano' if x['suelo'] == 'urbano' else 'Finca rústica (dice edificable)'} en {x['municipio']}</b>"
        + (f" · {sitio}" if sitio else ""),
        f"💶 <b>{eur(x['precio'])}</b>{'  📉 rebajado' if x.get('rebajado') else ''} · {m2 or '¿?'} m²"
        + (f" · {eur(x['precio'] / m2)}/m²" if m2 else ""),
    ]
    if x.get("minutos"):
        lin.append(f"🚗 {x['minutos']:.0f} min a tu trabajo" + ("" if x["minutos"] <= 30 else "  · fuera de tus 30 min"))
    else:
        lin.append("🚗 sin ubicación exacta: mira en el mapa a cuánto queda")
    lin.append(f"🏠 Con una casa industrializada de {C.FIN_CASA_M2} m² (≈{eur(casa)} con proyecto y licencia): "
               f"total ≈ <b>{eur(round(total, -3))}</b> (solar + ITP 8 % {eur(round(itp, -2))} + notaría)")
    if x["suelo"] == "rústico":
        lin.append("⚠️ En rústico casi nunca se puede: pide la <b>cédula urbanística</b> al ayuntamiento antes de nada "
                   "(parcela mínima, zona protegida, si ya se agotó la edificabilidad)")
    else:
        lin.append("ℹ️ Pregunta al ayuntamiento si tiene todos los servicios (agua, luz, alcantarillado) y la edificabilidad")
    if re.search(r"permut", x["descripcion"], re.I):
        lin.append("🔁 <b>Admite permuta</b> (cambio del suelo por obra)")
    n = x.get("n_fotos") or len(x["fotos"])
    lin.append(f"📸 {n} fotos{' ⚠️ pocas' if n < C.FIN_FOTOS_MIN else ''} · {x['fuente']}" + (" · particular" if x.get("particular") else ""))
    return "\n".join(lin)


def modo_fincas(estado, bot, prueba=False):
    hoy = dt.date.today().isoformat()
    vistos = estado.setdefault("fin_vistos", {})
    huellas = estado.setdefault("fin_huellas", {})
    marcar = bool(bot.subs) and not prueba
    enviados, ya, motivos = 0, set(), {}
    for x in candidatos():
        h = _huella(x)
        if x["id"] in vistos or h in huellas or h in ya:
            continue
        ya.add(h)
        motivo = evaluar(x)
        if not motivo:
            motivo = completar(x)
        if marcar:
            vistos[x["id"]] = hoy
        if motivo:
            clave = motivo.split(":")[0].split(" de ")[0]
            motivos[clave] = motivos.get(clave, 0) + 1
            print("descartado", x["fuente"], x["municipio"], x["precio"], x["m2"], "→", motivo)
            continue
        if marcar:
            huellas[h] = hoy
        txt = texto(x)
        print("FINCA\n" + txt + "\n" + x["url"] + "\n")
        enviados += 1
        if not prueba:
            bot.anuncio(txt, x["url"], x["fotos"][0] if x["fotos"] else None)
            time.sleep(0.5)
    limite = (dt.date.today() - dt.timedelta(days=120)).isoformat()
    for d in (vistos, huellas):
        for k in [k for k, v in d.items() if v < limite]:
            del d[k]
    print(f"fincas: {enviados} avisos · descartes: {motivos}")
    return enviados
