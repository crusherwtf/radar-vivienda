"""Pisos de BANCOS y pisos OCUPADOS en Mallorca hasta C.BAN_PRECIO_MAX (petición del usuario, 6-nov-2026). Bot Mallorca.

Opción A — ocupado: no se compra ocupado (sin hipoteca ni ayudas), se ofrece al vendedor unas ARRAS CONDICIONADAS a que
  lo entregue libre de ocupantes: el desalojo lo hace él por la vía judicial y en la notaría es una compraventa normal
  (hipoteca, aval ICO, ayuda del Govern, ITP reducido). Encaja sobre todo cuando vende un banco o servicer.
  Fuera: cesiones de remate / de crédito / de posición acreedora (no son comprar la casa) y los alquilados.
Opción S — subasta (30-nov-2026): pisos anunciados EN SUBASTA, de cualquier fuente, desde C.SUB_PISO_PRECIO_MIN.
Opción B — banco libre: piso de un banco/servicer (Solvia, Hipoges, Altamira…) sin ocupantes: se compra con hipoteca y
  a veces por debajo del mercado.
Fuentes: fotocasa (toda Mallorca ordenado por fecha, tope de 30 páginas), Solvia (su API; el piso de
  banco que no sale en fotocasa) y, SOLO para ocupados de particulares, pisos.com y milanuncios (9-nov-2026).
Un ocupado solo se avisa si su €/m² está al menos BAN_OCUPADO_DESCUENTO_MIN por debajo del mercado de la zona
  (si no hay referencia se avisa igual y el mensaje lo dice).
"""
import datetime as dt
import re
import time
import unicodedata

from . import config as C
from . import fotocasa as F
from . import milanuncios as M
from . import pisoscom as P
from . import solvia as S
from .fincas import ORIGEN
from .galicia import minutos_coche
from .main import cuota, eur, venta_ref

BANCO = re.compile(r"solvia|hipoges|altamira|servihabitat|\bhaya\b|aliseda|anticipa|diglo|sareb|building center|"
                   r"coral homes|divarian|bbva|bankinter|ibercaja|unicaja|kutxabank|cajamar|abanca|santander|"
                   r"caixabank|sabadell|\buci\b|intrum|axactor|tecnotramit|bcm|inmuebles de banco", re.I)
OCUPADO = re.compile(r"ocupad[oa] (ilegalmente|por persona|sin t[ií]tulo)|sin justo t[ií]tulo|okupad|"
                     r"(se encuentra|est[aá]) (actualmente )?ocupad|inmueble ocupado|vivienda ocupada|piso ocupado|"
                     r"estado ocupacional|posible ocupaci[oó]n|sin posesi[oó]n|no dispone de la posesi[oó]n", re.I)
NO_COMPRA = re.compile(r"cesi[oó]n de(l)? (remate|cr[eé]dito)|posici[oó]n acreedora|pr[eé]stamo hipotecario impagado|"
                       r"\bNPL\b|derechos de cr[eé]dito|nuda propiedad|usufructo", re.I)
# 30-nov-2026: los pisos EN SUBASTA ya no se descartan (el usuario se perdía los baratos): clase «S», desde SUB_PRECIO_MIN
SUBASTA = re.compile(r"subasta|subhasta", re.I)
ALQUILADO = re.compile(r"(inmueble|vivienda|piso) alquilad|con inquilino|arrendad[oa]|contrato de alquiler en vigor", re.I)
NO_VIVIENDA = re.compile(r"c[eé]dula (de habitabilidad )?comercial|escriturado como (local|despacho|oficina)|"
                         r"\blocal\b (comercial )?(transformado|convertido)|obra parada|en construcci[oó]n|"
                         r"plaza de garaje|trastero\b(?! y)|solar\b", re.I)
SON_BANYA = re.compile(r"son banya", re.I)
# pisos.com y milanuncios dan toda Baleares: fuera Ibiza, Formentera y Menorca
OTRA_ISLA = re.compile(r"eivissa|ibiza|sant antoni|san antonio|santa eul[aà]ria|santa eulalia|sant josep|san jos[eé]|"
                       r"sant joan de labritja|san juan bautista|formentera|menorca|ma[oó]\b|mah[oó]n|ciutadella|"
                       r"\bes (castell|mercadal|migjorn)|mercadal|alaior|ferreries|sant llu[ií]s|san lu[ií]s|"
                       r"es migjorn|fornells|cala (n )?bosch", re.I)
PARTICULARES = ("pisos.com", "milanuncios")   # de aquí solo interesan los ocupados (clase A)


def _fotocasa():
    for p in range(1, 30):
        ruta = "/es/comprar/viviendas/mallorca/todas-las-zonas/l" + (f"/{p}" if p > 1 else "")
        d = F._props(F._get(F.BASE + ruta + f"?maxPrice={C.BAN_PRECIO_MAX}&sortType=publicationDate"))
        rs = (((d or {}).get("initialSearch") or {}).get("result") or {}).get("realEstates") or []
        if not rs:
            break
        for r in rs:
            x = F.normalizar(r)
            x["fuente"] = "fotocasa"
            yield x
        time.sleep(0.8)


def _pisoscom():
    for p in range(1, 5):
        rs = P.buscar("illes_balears", C.BAN_PRECIO_MAX, p)
        if not rs:
            if p == 1:
                raise RuntimeError("pisos.com no responde")
            break
        yield from rs
        time.sleep(0.8)


def _milanuncios():
    for ciudad in ("mallorca", "palma-de-mallorca"):
        rs = M.buscar(ciudad, "baleares", C.BAN_PRECIO_MAX)
        if rs is None:
            raise RuntimeError(f"milanuncios ({ciudad}) no responde")
        yield from rs
        time.sleep(0.8)


def _solvia():
    rs = S.buscar(C.BAN_PRECIO_MAX)
    if rs is None:
        raise RuntimeError("solvia no responde")
    yield from rs


def candidatos(cuentas=None):
    """Todas las fuentes, una detrás de otra; si una falla se anota y se sigue con las demás (nunca rompe el paso)."""
    for nombre, f in (("fotocasa", _fotocasa), ("solvia", _solvia), ("pisos.com", _pisoscom), ("milanuncios", _milanuncios)):
        n = 0
        try:
            for x in f():
                x.setdefault("fuente", nombre)
                if nombre in PARTICULARES and OTRA_ISLA.search(f"{x['municipio']} {x['barrio']}"):
                    continue
                n += 1
                yield x
        except Exception as e:  # noqa: BLE001
            print(f"⚠️ fuente {nombre} falló tras {n} anuncios: {type(e).__name__}: {e}")
        if cuentas is not None:
            cuentas[nombre] = n


def clasificar(x):
    """('A' | 'B', None) o (None, motivo)."""
    d = x["descripcion"]
    subasta = bool(x.get("subasta") or SUBASTA.search(d))
    if not (C.SUB_PISO_PRECIO_MIN if subasta else C.BAN_PRECIO_MIN) <= x["precio"] <= C.BAN_PRECIO_MAX:
        return None, "precio"
    if SON_BANYA.search(f"{x['barrio']} {d}"):
        return None, "son banya"
    if NO_COMPRA.search(d) or x["nuda"]:
        return None, "cesión/nuda"
    if x["alquilado"] or ALQUILADO.search(d[:400]):
        return None, "alquilado"
    if NO_VIVIENDA.search(d):
        return None, "no es vivienda"
    if x["m2"] and x["m2"] < C.BAN_M2_MIN:
        return None, "pequeño"
    sin_asc = re.search(r"sin ascensor|no (tiene|dispone de|hay) ascensor", d, re.I)
    con_asc = x["ascensor"] is True or (re.search(r"ascensor", d, re.I) and not sin_asc)
    if (x["planta"] or 0) >= 4 and (sin_asc or not con_asc):
        return None, "4.º o más sin ascensor"
    if subasta:
        return "S", None
    if x["ocupado"] or OCUPADO.search(d):
        return "A", None
    if x.get("fuente") in PARTICULARES:
        return None, "ni banco ni ocupado"   # un libre de particular/agencia no es de banco: no se puede financiar como B
    if BANCO.search(x["anunciante"] or "") or x.get("fuente") == "solvia":
        return "B", None
    return None, "ni banco ni ocupado"


def _huella(x):
    """El mismo piso ocupado lo anuncian a la vez el banco y 2-3 revendedores: municipio + m² + precio."""
    m = re.sub(r"[^a-z]", "", (x["municipio"] or "").lower())
    return f"{m}|{x['m2'] or 0}|{round(x['precio'], -3)}"


def _slug(x):
    """Slug de municipio de fotocasa: del propio enlace o, en las otras fuentes, del nombre del municipio."""
    m = re.search(r"/comprar/vivienda/([^/]+)/", x["url"])
    if m:
        return m.group(1)
    n = unicodedata.normalize("NFKD", (x["municipio"] or "").split(".")[-1]).encode("ascii", "ignore").decode().lower()
    n = re.sub(r"[^a-z0-9]+", "-", n).strip("-")
    return n or None


def _mercado(x, ref):
    """€/m² de mercado de la zona del piso (mediana del distrito o, si no hay, de la ciudad) o None."""
    if not ref:
        return None
    return (ref.get("distritos") or {}).get(x["distrito"]) or ref.get("ciudad")


def descuento(x, estado, refs):
    """(fracción por debajo del mercado | None, €/m² de mercado | None). None = no hay referencia o m²."""
    s = _slug(x)
    if s and s not in refs:
        try:
            refs[s] = venta_ref(estado, s)
        except Exception as e:  # noqa: BLE001
            print(f"⚠️ sin referencia de precio en {s}: {e}")
            refs[s] = None
    x["ref"] = refs.get(s)
    mercado = _mercado(x, x["ref"])
    if not mercado or not x["m2"]:
        return None, mercado
    return 1 - (x["precio"] / x["m2"]) / mercado, mercado


def texto(x, ref):
    m2 = x["m2"] or 0
    eur_m2 = x["precio"] / m2 if m2 else None
    vendedor = x["anunciante"] or "¿?"
    if x.get("fuente") in PARTICULARES:
        vendedor = ("particular" if x.get("particular") else "agencia o particular") + f" ({x['fuente']})"
    elif x.get("fuente") == "solvia" and x.get("origen"):
        vendedor = f"Solvia · propietario {x['origen'].title()}"
    es_banco = bool(BANCO.search(vendedor)) or x.get("fuente") == "solvia"
    mercado = _mercado(x, ref)
    sitio = " · ".join(s for s in (x["barrio"], x["municipio"]) if s)
    lin = []
    if x.get("otros"):
        lin.append(f"♻️ También lo anuncian: {', '.join(x['otros'])}")
    if x["clase"] == "S":
        lin.append(f"⚖️ <b>En SUBASTA · {sitio}</b>" + ("  🔐 ocupado" if x["ocupado"] or OCUPADO.search(x["descripcion"]) else ""))
    elif x["clase"] == "A":
        lin.append(f"🔐 <b>Ocupado · {sitio}</b>")
    else:
        lin.append(f"🏦 <b>Piso de banco libre · {sitio}</b>")
    lin.append(f"💶 <b>{eur(x['precio'])}</b>{'  📉 rebajado' if x.get('rebajado') else ''} · {m2 or '¿?'} m²"
               + (f" · {eur(eur_m2)}/m²" if eur_m2 else "") + (f" · {x['hab']} hab" if x["hab"] else "")
               + (f" · planta {x['planta']}" if x["planta"] is not None else ""))
    if mercado and eur_m2:
        zona = f"el distrito {x['distrito']}" if x["distrito"] and (ref.get("distritos") or {}).get(x["distrito"]) else x["municipio"]
        lin.append(f"📊 En {zona} se piden ~{eur(mercado)}/m² (mediana de anuncios; los barrios baratos van por debajo) "
                   f"→ este, un {(1 - eur_m2 / mercado) * 100:.0f} % menos")
    elif x["clase"] == "A":
        lin.append("📊 Sin referencia de precio: no he podido comparar con el mercado de la zona (mira tú si es buen precio)")
    if x.get("nota"):
        lin.append(f"⚠️ {x['nota']}")
    if x.get("minutos"):
        lin.append(f"🚗 {x['minutos']:.0f} min a tu trabajo" + ("" if x["minutos"] <= 30 else "  · fuera de tus 30 min"))
    lin.append(f"🏷️ Vende: {vendedor}" + (" (banco / servicer)" if es_banco else "" if x.get("fuente") in PARTICULARES and x.get("particular")
                                                else " (inversor o agencia: revende)" if x["clase"] == "A" else ""))
    if x["clase"] == "S":
        lin.append("⚠️ No es una compraventa normal: se puja en el Portal de Subastas del Boletín Oficial del Estado "
                   "(depósito del 5 %, sin hipoteca ni visita). El precio del anuncio suele ser orientativo: busca la "
                   "subasta por la dirección o la referencia catastral y mira cargas y ocupantes antes de pujar")
    elif x["clase"] == "A":
        oferta = round(x["precio"], -3)
        lin.append(f"✍️ <b>Opción A:</b> ofrécele {eur(oferta)} con <b>arras condicionadas a entrega LIBRE de ocupantes</b> "
                   f"en un plazo (p. ej. 12 meses); si no lo desaloja, te devuelve las arras. Así firmas con hipoteca y ayudas.")
        if not es_banco and not (x.get("fuente") in PARTICULARES and x.get("particular")):
            lin.append("⚠️ Lo anuncia un revendedor: lo normal es que quiera cobrar YA y al contado; pregunta si es suyo o del banco")
    else:
        c = cuota(x["precio"])
        lin.append(f"🏠 Con hipoteca al 100 % (aval ICO): cuota ≈ <b>{eur(c)}/mes</b> a {C.HIPOTECA_ANOS} años · "
                   f"ITP 2 % ≈ {eur(round(x['precio'] * 0.02, -2))}")
    lin.append(f"📸 {len(x['fotos'])} fotos" + (" ⚠️ pocas: pide más" if len(x["fotos"]) < 4 else ""))
    return "\n".join(lin)


def modo_bancos(estado, bot, prueba=False):
    hoy = dt.date.today().isoformat()
    vistos = estado.setdefault("ban_vistos", {})
    huellas = estado.setdefault("ban_huellas", {})
    marcar = bool(bot.subs) and not prueba
    enviados, motivos, refs, fuentes, avisos = 0, {}, {}, {}, {"A": 0, "B": 0, "S": 0}
    grupos = {}
    for x in candidatos(fuentes):
        grupos.setdefault(_huella(x), []).append(x)
    lista = []
    for h, g in grupos.items():
        g.sort(key=lambda y: not (BANCO.search(y["anunciante"] or "") or y.get("fuente") == "solvia"))  # el banco primero
        norm = lambda a: (a or "").strip().lower()  # noqa: E731
        otros = {norm(y["anunciante"]): y["anunciante"].strip() for y in g[1:] if norm(y["anunciante"]) not in ("", norm(g[0]["anunciante"]))}
        g[0]["otros"] = list(otros.values())
        lista.append((h, g[0], [y["id"] for y in g]))

    def descartar(motivo):
        k = motivo.split(" ")[0]
        motivos[k] = motivos.get(k, 0) + 1

    for h, x, ids in lista:
        # 30-nov-2026: la primera pasada con subastas vuelve a mirar las que antes se descartaron (ya estaban «vistas»)
        repaso = not estado.get("ban_subastas_repasadas") and bool(SUBASTA.search(x["descripcion"]) or x.get("subasta"))
        if (any(i in vistos for i in ids) and not repaso) or h in huellas:
            continue
        clase, motivo = clasificar(x)
        dto = None
        if x["fuente"] == "pisos.com" and (motivo == "ni banco ni ocupado" or (motivo == "precio" and C.SUB_PISO_PRECIO_MIN <= x["precio"] < C.BAN_PRECIO_MIN)):
            # el listado de pisos.com solo trae un trozo de la descripción: si el precio ya es de ganga se abre la ficha
            dto, _ = descuento(x, estado, refs)
            if dto is None or dto >= C.BAN_OCUPADO_DESCUENTO_MIN:
                x.update(P.ficha(x["url"]) or {})
                time.sleep(0.8)
                clase, motivo = clasificar(x)
        if clase == "A":
            # ocupado: solo si es buen precio (≥25 % por debajo de la zona); sin referencia se avisa igual.
            # Se mira ANTES de marcar como visto: si hoy no vale pero mañana lo rebajan, vuelve a evaluarse.
            dto, _ = descuento(x, estado, refs)
            if dto is not None and dto < C.BAN_OCUPADO_DESCUENTO_MIN:
                descartar("poco descuento")
                continue
        if not motivo:
            if x["lat"] and x["lon"]:
                x["minutos"] = minutos_coche((x["lat"], x["lon"]), ORIGEN)
                time.sleep(1)
            if x.get("minutos") and x["minutos"] > C.BAN_MINUTOS_MAX:
                motivo = f"a {x['minutos']:.0f} min"
        if marcar:
            for i in ids:
                vistos[i] = hoy
        if motivo:
            descartar(motivo)
            continue
        if marcar:
            huellas[h] = hoy
        x["clase"] = clase
        if clase == "B":
            descuento(x, estado, refs)   # solo para el «se piden ~X €/m²» del mensaje
        txt = texto(x, x.get("ref"))
        print({"A": "OCUPADO", "B": "BANCO", "S": "SUBASTA"}[clase] + f" [{x['fuente']}]\n" + txt + "\n" + x["url"] + "\n")
        enviados += 1
        avisos[clase] += 1
        if not prueba:
            bot.anuncio(txt, x["url"], x["fotos"][0] if x["fotos"] else None)
            time.sleep(0.5)
    if marcar:
        estado["ban_subastas_repasadas"] = hoy
    limite = (dt.date.today() - dt.timedelta(days=120)).isoformat()
    for d in (vistos, huellas):
        for k in [k for k, v in d.items() if v < limite]:
            del d[k]
    print(f"bancos/ocupados: {enviados} avisos (A ocupados {avisos['A']}, B banco {avisos['B']}, S subastas {avisos['S']}) · "
          f"candidatos por fuente: {fuentes} · descartes: {motivos}")
    return enviados
