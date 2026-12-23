"""Subastas de viviendas en Mallorca del Portal de Subastas del BOE (judiciales, notariales, Hacienda,
ATIB y ayuntamientos). La Seguridad Social NO publica ahí: va en seguridad_social.py, que se llama desde aquí. Van al bot de Mallorca, una vez por subasta
(y por lote), con lo que hay que mirar antes de pujar: depósito, ocupantes, cargas, si se puede visitar."""
import datetime as dt
import html as H
import re
import time
import urllib.parse
import urllib.request

from . import config as C
from .main import eur

BASE = "https://subastas.boe.es/"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
ORIGEN = {"J": "judicial", "N": "notarial", "A": "Hacienda (AEAT)", "R": "ATIB / ayuntamiento",
          "G": "administrativa"}
# Menorca, Ibiza y Formentera: fuera (el bot es de Mallorca)
OTRAS_ISLAS = re.compile(r"ma[oó]|mah[oó]n|ciutadella|alaior|es mercadal|ferreries|es migjorn|sant llu[ií]s|"
                         r"es castell|eivissa|ibiza|sant antoni|sant josep|santa eul[aà]lia|sant joan de labritja|"
                         r"formentera", re.I)
NO_VIVIENDA = re.compile(r"\b(local|aparcamiento|plaza de garaje|garaje|parking|trastero|solar|r[uú]stica|"
                         r"nave|almac[eé]n|oficina|terreno|parcela)\b", re.I)
# solares para edificar (radar de fincas, 5-nov-2026): urbanos, hasta C.FIN_PRECIO_MAX de valor de subasta
SOLAR = re.compile(r"\bsolar(es)?\b|\bsolars?\b|terreno urbano|parcela urbana|suelo urbano|parcel·la|"
                   r"urbana[:.,]? (solar|parcela|terreno)", re.I)
NO_SOLAR = re.compile(r"r[uú]stic|no urbanizable|urbanizable|industrial|aparcamiento|garaje|trastero|"
                      r"\bnave\b|zona verde|vial\b|cuota|\d+(,\d+)? ?% (de|del|indiviso)|proindiviso", re.I)
SI_VIVIENDA = re.compile(r"vivienda|piso|apartamento|casa|chalet|d[uú]plex|[aá]tico|estudio|habitable", re.I)


def _get(url):
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "es-ES"})
            return urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            time.sleep(3 * (i + 1))
    return None


def _txt(s):
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _tabla(h):
    return {_txt(th): _txt(td) for th, td in re.findall(r"<th[^>]*>(.*?)</th>\s*<td[^>]*>(.*?)</td>", h or "", re.S)}


def _eur(s):
    m = re.search(r"([\d.]+),(\d{2})\s*€", s or "")
    return float(m.group(1).replace(".", "") + "." + m.group(2)) if m else None


# Hacienda usa letras en el código (SUB-AT-2026-26R1586001067); con solo dígitos se cortaba y la subasta se perdía
ID_SUB = re.compile(r"idSub=(SUB-[A-Z]{2}-\d{4}-\w+)")


def listado(provincia="07"):
    """Ids de las subastas de inmuebles de la provincia (07 Baleares, 15 A Coruña) en curso o que abren pronto."""
    ids = []
    for estado in ("EJ", "PU"):
        q = urllib.parse.urlencode({"campo[2]": "SUBASTA.ESTADO.CODIGO", "dato[2]": estado,
                                    "campo[3]": "BIEN.TIPO", "dato[3]": "I",
                                    "campo[8]": "BIEN.COD_PROVINCIA", "dato[8]": provincia,
                                    "page_hits": "500", "accion": "Buscar"})
        h = _get(BASE + "subastas_ava.php?" + q)
        if h is None:
            return None
        ids += ID_SUB.findall(h)
        time.sleep(1)
    return list(dict.fromkeys(ids))  # cada subasta sale dos veces en el listado


def detalle(id_sub):
    """Devuelve (datos generales, [lotes]); cada lote es un dict con los datos del bien."""
    gen = _tabla(_get(f"{BASE}detalleSubasta.php?idSub={id_sub}&ver=1"))
    h3 = _get(f"{BASE}detalleSubasta.php?idSub={id_sub}&ver=3") or ""
    # los lotes no siempre van 1, 2, 3…: los de recaudación llevan códigos largos (120140035001238)
    claves = list(dict.fromkeys(re.findall(r"idLote=(\d+)", h3)))
    lotes = []
    for n, k in enumerate(claves or [None], 1):
        h = h3 if k is None else _get(f"{BASE}detalleSubasta.php?idSub={id_sub}&ver=3&idLote={k}")
        d = _tabla(h)
        tipo = re.search(r"Bien \d+ - Inmueble \(([^)]+)\)", h or "")
        d["_tipo"] = H.unescape(tipo.group(1)) if tipo else ""
        d["_lote"], d["_lote_n"] = k, n
        lotes.append(d)
        if k:
            time.sleep(0.5)
    return gen, lotes


def es_vivienda(b):
    texto = f"{b['_tipo']} {b.get('Descripción', '')}"
    if "vivienda" in b["_tipo"].lower():
        return True
    return bool(SI_VIVIENDA.search(texto)) and not NO_VIVIENDA.search(b["_tipo"] + " " + b.get("Descripción", "")[:80])


def _lejos(texto):
    from .fincas import lejos
    return lejos(texto)


def es_solar(b):
    t = f"{b['_tipo']} {b.get('Descripción', '')[:400]}"
    return bool(SOLAR.search(t)) and not NO_SOLAR.search(t) and not es_vivienda(b)


def puja_inicial(gen, b):
    """Euros de la primera puja admitida: 0 si no hay mínima, None si el portal no lo dice."""
    s = b.get("Puja mínima") or gen.get("Puja mínima") or ""
    return 0 if re.search(r"sin puja m[ií]nima", s, re.I) else _eur(s)


def puja_vale(gen, b):
    """¿Se puede empezar a pujar por menos de C.COR_PUJA_MAX? Si no consta la puja mínima se mira el valor de subasta."""
    p = puja_inicial(gen, b)
    if p is None:
        p = _eur(b.get("Valor Subasta") or b.get("Valor subasta") or gen.get("Valor subasta"))
    return p is None or p < C.COR_PUJA_MAX


def texto(id_sub, gen, b):
    valor = _eur(b.get("Valor Subasta") or b.get("Valor subasta") or gen.get("Valor subasta"))
    tasa = _eur(b.get("Valor de tasación") or gen.get("Tasación"))
    deposito = _eur(b.get("Importe del depósito") or gen.get("Importe del depósito"))
    fin = (gen.get("Fecha de conclusión") or "").split(" CET")[0].split(" CEST")[0]
    origen = ORIGEN.get(id_sub.split("-")[1][0], "")
    localidad = (b.get("Localidad") or "").title()
    zona = any(m.replace("-", " ") in localidad.lower() for m in C.CASAS_MUNICIPIOS + ["palma"])
    m2 = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:m2|m²|metros cuadrados)", b.get("Descripción", ""), re.I)
    lin = [
        ("🌳 <b>Solar para edificar</b>\n" if b.get("_solar") else "🌊 <b>GALICIA · A Coruña</b>\n" if b.get("_coruna") else "")
        + f"⚖️ <b>Subasta {origen}</b> · {b['_tipo'] or 'Inmueble'} en <b>{localidad}</b>"
        + (f" (lote {b['_lote_n']})" if b["_lote"] else ""),
        f"📍 {b.get('Dirección', '')}" + ("" if zona or b.get("_coruna") else "  · fuera de tus 30 min"),
        f"💶 Valor de subasta <b>{eur(valor) if valor else 'no consta'}</b>"
        + (f" · tasación {eur(tasa)}" if tasa and tasa != valor else "")
        + (f" · depósito {eur(deposito)}" if deposito else ""),
    ]
    if b.get("_coruna"):
        p = puja_inicial(gen, b)
        lin.append("🔨 " + ("Sin puja mínima: puedes empezar por la cantidad que quieras" if p == 0 else
                            f"Primera puja desde <b>{eur(p)}</b>" if p else "Puja mínima: no consta, míralo en el portal"))
        if valor and id_sub.startswith("SUB-J"):
            lin.append(f"ℹ️ Es judicial: si la mejor puja no llega al 70 % del valor ({eur(valor * 0.7)}) puede que no se adjudique")
    if (_eur(gen.get("Cantidad reclamada")) or 0) > 0:
        lin.append(f"📄 Deuda reclamada: {gen['Cantidad reclamada']}")
    if m2:
        lin.append(f"📐 {m2.group(0)} (según la descripción registral)")
    if fin:
        lin.append(f"⏰ Termina el <b>{fin}</b>")
    riesgos = []
    if b.get("Vivienda habitual") == "Sí":
        riesgos.append("es vivienda habitual del deudor")
    pos = b.get("Situación posesoria") or ""
    if pos and not pos.lower().startswith("no consta") and "libre" not in pos.lower():
        riesgos.append(f"posesión: {pos[:80]}")
    if b.get("Visitable") != "Sí":
        riesgos.append("no se puede visitar" if b.get("Visitable") == "No" else "visitas: no consta")
    riesgos.append("revisa la certificación de cargas (las anteriores no se cancelan)")
    lin.append("⚠️ " + "; ".join(riesgos))
    if b.get("Referencia catastral"):
        rc = re.sub(r"[^0-9A-Z]", "", b["Referencia catastral"].upper())
        lin.append(f"🗺️ Catastro: {rc}")
    return "\n".join(lin)


# ── BOIB: ventas y subastas de viviendas de ayuntamientos, Consell e IBAVI que no pasan por el portal del BOE ──
BOIB = "https://www.caib.es/eboibfront/es"
VENTA = re.compile(r"subasta|enajenaci[oó]n|alienaci[oó]|subhasta|venta (de|del|mediante)|licitaci[oó]n para la venta|"
                   r"concurso para la (venta|adjudicaci[oó]n de (la|las) vivienda)", re.I)
INMUEBLE = re.compile(r"vivienda|piso|inmueble|apartamento|finca urbana|edificio|habitatge|immoble|casa|"
                      r"solar|parcela|parcel·la|terreno", re.I)


def boib(estado):
    """Anuncios nuevos de la sección V del BOIB que hablan de vender o subastar viviendas en Mallorca."""
    h = _get(BOIB)
    if not h:
        return []
    numeros = sorted({int(n) for n in re.findall(r"/eboibfront/es/\d{4}/(\d{5})/", h)})
    ultimo = estado.get("boib_ultimo") or (numeros[0] - 1 if numeros else 0)
    out = []
    for n in [x for x in numeros if x > ultimo]:
        anio = re.search(rf"/eboibfront/es/(\d{{4}})/{n}/", h).group(1)
        indice = _get(f"{BOIB}/{anio}/{n}/") or ""
        sec = re.search(rf'href="(/eboibfront/es/{anio}/{n}/seccion-v-[^"]+)"', indice)
        if sec:
            pag = _get("https://www.caib.es" + sec.group(1)) or ""
            for caja in pag.split('<div class="caja">')[1:]:
                org = _txt((re.search(r'class="organisme">(.*?)</h3>', caja, re.S) or [None, ""])[1])
                for res in re.findall(r"<li>\s*<p>(.*?)</p>(.*?)</ul>", caja, re.S):
                    titulo = _txt(res[0])
                    if not (VENTA.search(titulo) and INMUEBLE.search(titulo)) or OTRAS_ISLAS.search(org) or \
                            re.search(r"eivissa|ibiza|menorca|formentera", org, re.I):
                        continue
                    web = re.search(r'href="(https://www\.caib\.es/eboibfront/es/[^"]+?)"', res[1])
                    pdf = re.search(r"href='(/eboibfront/pdf/[^']+)'", res[1])
                    out.append({"org": org.title(), "titulo": titulo, "num": n,
                                "web": web.group(1) if web else None,
                                "pdf": "https://www.caib.es" + pdf.group(1) if pdf else None,
                                "url": (web.group(1) if web else "https://www.caib.es" + pdf.group(1) if pdf
                                        else f"{BOIB}/{anio}/{n}/")})
        time.sleep(1)
        estado["boib_ultimo"] = n
    return out


def boib_texto(a):
    """Texto del anuncio: versión HTML; si no la hay, el PDF (con texto o, si es escaneado, por OCR)."""
    if a.get("web"):
        h = _get(a["web"]) or ""
        t = _txt(re.sub(r"<script.*?</script>|<style.*?</style>", " ", h, flags=re.S))
        m = re.search(r"Versión PDF\s+Texto\s+(.*?)\s+Esta versión HTML se muestra", t)
        if m and len(m.group(1)) > 200:
            return m.group(1)
    if not a.get("pdf"):
        return ""
    try:
        req = urllib.request.Request(a["pdf"], headers={"User-Agent": UA})
        datos = urllib.request.urlopen(req, timeout=60).read()
    except Exception:  # noqa: BLE001
        return ""
    texto = ""
    try:
        import io
        from pypdf import PdfReader
        texto = " ".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(datos)).pages)
    except Exception:  # noqa: BLE001
        pass
    if len(texto.strip()) < 300:  # escaneado
        from .licitaciones import ocr_pdf
        texto = ocr_pdf(datos, max_paginas=15) or texto
    return re.sub(r"\s+", " ", texto).strip()


MESES = r"(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre)"
FECHA = rf"(\d{{1,2}} de {MESES} de \d{{4}})"
MUNIS_MALLORCA = ["Palma", "Marratxí", "Santa Maria del Camí", "Calvià", "Puigpunyent", "Bunyola", "Esporles",
                  "Consell", "Llucmajor", "Santa Eugènia", "Valldemossa", "Binissalem", "Alaró", "Algaida",
                  "Andratx", "Sencelles", "Lloseta", "Inca", "Sóller", "Manacor", "Felanitx", "Campos", "Santanyí",
                  "Porreres", "Montuïri", "Petra", "Sineu", "Muro", "Sa Pobla", "Alcúdia", "Pollença", "Artà",
                  "Capdepera", "Son Servera", "Sant Llorenç", "Ses Salines", "Llubí", "Santa Margalida",
                  "Vilafranca", "Ariany", "Maria de la Salut", "Sant Joan", "Costitx", "Campanet", "Búger",
                  "Selva", "Mancor", "Escorca", "Deià", "Fornalutx", "Estellencs", "Banyalbufar", "Lloret"]


def _importe_txt(m):
    return m.group(1).strip() + (" €" if "€" not in m.group(1) else "") if m else None


def boib_lotes(texto):
    """Divide el anuncio en lotes (o un único bien) y saca de cada uno lo que importa para pujar."""
    comunes = {
        "fecha": re.search(rf"(?:subasta|acto)[^.]{{0,120}}?d[ií]a {FECHA}(?:[^.]{{0,20}}?a las ([\d:.]+))?", texto, re.I),
        "plazo": re.search(rf"(?:ofertas|proposiciones|sobres?)[^.]{{0,160}}?(?:hasta|antes de)[^.]{{0,40}}?d[ií]a {FECHA}", texto, re.I),
        "tel": re.search(r"tel[eé]fono\s*:?\s*(\d[\d .]{7,12}\d)", texto, re.I),
    }
    garantia_comun = re.search(r"(?:garant[ií]a|fianza|dep[oó]sito)[^€]{0,160}?\(?([\d.]+,\d{2}|[\d.]{4,})\s*€", texto, re.I)
    trozos = re.split(r"(?=\bLote\s*(?:n[ºo°.]*\s*)?\d+\s*[:.\-–])", texto)
    lotes = [t for t in trozos if re.match(r"Lote", t)] or [texto]
    out = []
    for t in lotes:
        bien = re.search(r"(?:enajenar|subastar|vender|venta de)\s+(?:el|los)?\s*siguientes?\s+(?:inmuebles?|bienes?)\s*:\s*(.{20,400}?\.)", t, re.I)
        desc = (bien.group(1) if bien else t[:400]).strip()
        desc = re.split(r"\s(?:El )?(?:tipo de licitaci[oó]n|precio de salida|la garant[ií]a|las proposiciones)", desc, 1, flags=re.I)[0]
        precio = re.search(r"(?:tipo de licitaci[oó]n|precio (?:de salida|base|m[ií]nimo|de licitaci[oó]n)|valor de tasaci[oó]n)"
                           r"[^0-9€]{0,60}([\d.]+(?:,\d{2})?\s*(?:€|euros))", t, re.I)
        garantia = re.search(r"(?:garant[ií]a|fianza|dep[oó]sito)[^€]{0,160}?\(?([\d.]+,\d{2}|[\d.]{4,})\s*€", t, re.I)
        sup = re.search(r"superficie[^\d]{0,60}([\d.]+(?:,\d+)?)\s*(?:m2|m²|metros)", t, re.I)
        rc = re.search(r"\b(\d{7}[A-Z]{2}\d{4}[A-Z]\d{4}[A-Z]{2})\b", t)
        muni = next((m for m in MUNIS_MALLORCA if re.search(rf"\b{m}\b", desc, re.I)), None)
        direc = re.search(r"(?:sit[oa]|situad[oa]|ubicad[oa])\s+en\s+(?:la\s+)?(.{5,90}?)(?:\.|,? (?:de|del t[eé]rmino)|\()", desc, re.I)
        if len(lotes) > 1 and garantia and garantia.start() > len(t) * 0.6:
            garantia = None  # la del final del último lote suele ser la regla común («5 %»), no su importe
        out.append({"desc": desc, "precio": _importe_txt(precio), "garantia": _importe_txt(garantia) or
                    (None if len(lotes) > 1 else _importe_txt(garantia_comun)),
                    "sup": sup.group(1) if sup else None, "rc": rc.group(1) if rc else None,
                    "muni": muni, "dir": direc.group(1).strip() if direc else None, **comunes})
    return out


def boib_es_vivienda(lote):
    d = lote["desc"][:160]
    if re.search(r"vivienda|piso|apartamento|casa|chalet|d[uú]plex|[aá]tico|estudio|habitatge", d, re.I):
        return True
    return not NO_VIVIENDA.search(d)


def boib_es_solar(lote):
    d = lote["desc"][:400]
    return bool(SOLAR.search(d)) and not NO_SOLAR.search(d)


def boib_aviso(a, lote):
    zona = lote["muni"] and any(m.replace("-", " ") in lote["muni"].lower() for m in C.CASAS_MUNICIPIOS + ["palma"])
    lin = (["🌳 <b>Solar para edificar</b>"] if lote.get("_solar") else []) + [
        f"🏛️ <b>Subasta · {a['org'][:70]}</b> (BOIB)", f"🏠 {H.escape(lote['desc'][:300])}"]
    if lote["dir"] or lote["muni"]:
        lin.append(f"📍 {H.escape(lote['dir'] or '')}{' · ' if lote['dir'] and lote['muni'] else ''}{lote['muni'] or ''}"
                   + ("" if zona or not lote["muni"] else "  · fuera de tus 30 min"))
    if lote["sup"]:
        lin.append(f"📐 {lote['sup']} m²")
    lin.append(f"💶 Precio de salida <b>{lote['precio'] or 'no consta (mira el anuncio)'}</b>"
               + (f" · fianza {lote['garantia']}" if lote["garantia"] else ""))
    if lote["plazo"]:
        lin.append(f"📨 Ofertas hasta el <b>{lote['plazo'].group(1)}</b>")
    if lote["fecha"]:
        lin.append(f"⏰ Subasta el <b>{lote['fecha'].group(1)}</b>" + (f" a las {lote['fecha'].group(2).rstrip('.')}" if lote["fecha"].group(2) else ""))
    if lote["tel"]:
        lin.append(f"📞 Visitas e información: {lote['tel'].group(1).strip()}")
    if lote["rc"]:
        lin.append(f"🗺️ Catastro: {lote['rc']}")
    return "\n".join(lin)


def subastas_coruna(estado, bot, prueba=False):
    """Viviendas en subasta en la provincia de A Coruña con primera puja por debajo de C.COR_PUJA_MAX (3-dic-2026)."""
    vistos = estado.setdefault("subastas_coruna_vistas", {})
    ids = listado("15")
    if ids is None:
        print("subastas A Coruña: el portal del BOE no responde")
        return
    enviados = 0
    for id_sub in ids:
        if id_sub in vistos:
            continue
        gen, lotes = detalle(id_sub)
        time.sleep(1)
        if not gen:  # fallo del portal: se reintenta en la siguiente pasada
            continue
        for b in lotes:
            if not es_vivienda(b) or not puja_vale(gen, b):
                print("A Coruña descartada", id_sub, b["_lote_n"], b.get("Localidad"), b["_tipo"], gen.get("Puja mínima"))
                continue
            b["_coruna"] = True
            txt = texto(id_sub, gen, b)
            url = f"{BASE}detalleSubasta.php?idSub={id_sub}" + (f"&ver=3&idLote={b['_lote']}" if b["_lote"] else "")
            print("SUBASTA A CORUÑA\n" + txt + "\n" + url + "\n")
            enviados += 1
            if not prueba:
                bot.anuncio(txt, url)
                time.sleep(0.5)
        if not prueba and bot.subs:
            vistos[id_sub] = dt.date.today().isoformat()
    limite = (dt.date.today() - dt.timedelta(days=180)).isoformat()
    for k in [k for k, v in vistos.items() if v < limite]:
        del vistos[k]
    print(f"subastas A Coruña: {len(ids)} en la provincia, {enviados} avisos")


def modo_subastas(estado, bot, prueba=False):
    try:
        subastas_coruna(estado, bot, prueba)
    except Exception as e:  # noqa: BLE001 — un fallo en Galicia no puede dejar sin avisos a Mallorca
        print(f"⚠️ subastas A Coruña: {type(e).__name__}: {e}")
    try:
        from . import seguridad_social
        seguridad_social.modo(estado, bot, prueba)
    except Exception as e:  # noqa: BLE001
        print(f"⚠️ subastas de la Seguridad Social: {type(e).__name__}: {e}")
    vistos = estado.setdefault("subastas_vistas", {})
    ids = listado()
    if ids is None:
        print("subastas: el portal del BOE no responde")
        return
    hoy = dt.date.today().isoformat()
    enviados = 0
    sol_vistos = estado.setdefault("subastas_solares_vistas", {})
    for id_sub in ids:
        if id_sub in vistos and id_sub in sol_vistos:
            continue
        gen, lotes = detalle(id_sub)
        time.sleep(1)
        for b in lotes:
            loc = b.get("Localidad") or ""
            valor = _eur(b.get("Valor Subasta") or b.get("Valor subasta") or gen.get("Valor subasta"))
            if OTRAS_ISLAS.search(loc):
                continue
            if es_vivienda(b):
                if id_sub in vistos:
                    continue
            elif es_solar(b) and (valor is None or valor <= C.FIN_PRECIO_MAX) and not _lejos(loc):
                if id_sub in sol_vistos:
                    continue
                b["_solar"] = True
            else:
                print("descartada", id_sub, b.get("_lote"), loc, b["_tipo"], valor, (b.get("Descripción") or "")[:60])
                continue
            txt = texto(id_sub, gen, b)
            url = f"{BASE}detalleSubasta.php?idSub={id_sub}" + (f"&ver=3&idLote={b['_lote']}" if b["_lote"] else "")
            print("SUBASTA\n" + txt + "\n" + url + "\n")
            enviados += 1
            if not prueba:
                bot.anuncio(txt, url)
                time.sleep(0.5)
        if not prueba and bot.subs:
            vistos[id_sub] = sol_vistos[id_sub] = hoy
    ultimo = estado.get("boib_ultimo")
    for a in boib(estado):
        texto_boib = boib_texto(a)
        lotes = boib_lotes(texto_boib) if texto_boib else []
        if not lotes:  # ni HTML ni PDF legible: aviso con el título para que no se pierda
            txt = f"🏛️ <b>BOIB · {a['org']}</b>\n{a['titulo']}\n⚠️ No he podido leer el anuncio: ábrelo"
            print("BOIB\n" + txt + "\n" + a["url"] + "\n")
            enviados += 1
            if not prueba:
                bot.anuncio(txt, a["url"])
            continue
        for lote in lotes:
            if boib_es_solar(lote):
                if _lejos(f"{lote['muni'] or ''} {lote['dir'] or ''}"):
                    print("BOIB solar a más de 45 min:", lote["muni"])
                    continue
                lote["_solar"] = True
            elif not boib_es_vivienda(lote) or re.search(r"\b(solar|parcela|terreno|parcel·la)\b", lote["desc"][:120], re.I):
                print("BOIB descartado (no es vivienda ni solar):", lote["desc"][:90])
                continue
            txt = boib_aviso(a, lote)
            print("BOIB\n" + txt + "\n" + a["url"] + "\n")
            enviados += 1
            if not prueba:
                bot.anuncio(txt, a["url"])
                time.sleep(0.5)
    if prueba or not bot.subs:
        estado["boib_ultimo"] = ultimo  # en pruebas no se avanza
    limite = (dt.date.today() - dt.timedelta(days=180)).isoformat()
    for k in [k for k, v in vistos.items() if v < limite]:
        del vistos[k]
    print(f"subastas: {len(ids)} en Baleares, {enviados} avisos")
