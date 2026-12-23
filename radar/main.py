"""Radar Vivienda.

  python -m radar.main local      → pisos y casas en Mallorca (cada 30 min)
  python -m radar.main nacional   → chollos de inversión en España (1 vez al día)
  python -m radar.main subastas   → subastas de viviendas en Mallorca (portal del BOE) al bot de Mallorca
  python -m radar.main tarragona  → pisos ≤50.000 € en el Camp de Tarragona (cada 3 h)
  python -m radar.main fincas     → solares y fincas edificables ≤100.000 € en Mallorca, y las que admiten permuta (sin tope), al bot de Mallorca
  python -m radar.main repesca    → pisos normales de pisos.com, bajadas de precio y anuncios que ya tienen fotos (cada 2 h)
  python -m radar.main subvenciones → ayudas públicas para una autónoma en Mallorca (BDNS, 2 veces al día hasta 31-12-2027)
  python -m radar.main prueba     → no envía nada, imprime lo que avisaría
"""
import datetime as dt
import json
import re
import statistics
import sys
import time
from pathlib import Path

from . import config as C
from . import fotocasa as F
from . import telegram as T

ESTADO = Path(__file__).resolve().parent.parent / "estado" / "estado.json"
_ZF = Path(__file__).resolve().parent / "zonas_marginales.json"
# por ciudad: "zonas" = nombres exactos de fotocasa a excluir, "claves" = fragmentos de barrios marginales
# (investigados con fuente: ERACIS, Catálogo de Barrios Vulnerables, renta INE, prensa). "mallorca-propia": lista simple.
ZONAS = json.loads(_ZF.read_text()) if _ZF.exists() else {}
BASURA = re.compile(
    r"nuda propiedad|ocupad|okupa|sin posesi[oó]n|subasta|cesi[oó]n de remate|no se puede visitar|"
    r"no (es )?hipotecable|no financiable|solo (para )?inversor|s[oó]lo (para )?inversor|\bvpo\b|"
    r"protecci[oó]n oficial|alquilad[oa] con|con inquilino|renta antigua|usufructo|"
    r"local (comercial|convertible)|cambio de uso|no es vivienda|caseta de aperos|no edificable",
    re.I)
ESTADOS_REFORMA = {"A reformar", "Para reformar"}
ESTADOS_BUENOS = {"Bien", "Muy bien", "Reformado", "Casi nuevo", "Nuevo", "Obra nueva", "En buen estado"}
OBRAS = re.compile(r"(a|para|necesita|requiere|precisa)\s+(una\s+)?(reforma|reformar|actualizar|renovar|rehabilitar)|"
                   r"reforma integral|para actualizar|a actualizar|a rehabilitar|en ruina|estado ruinoso|"
                   r"necesita (algunas )?(mejoras|obras)|para entrar a vivir tras|lienzo en blanco|a tu gusto", re.I)
TIPOS_PISO = {"Flat", "Penthouse", "Duplex", "GroundFloor", "Apartment", "Triplex"}


def cargar():
    if ESTADO.exists():
        return json.loads(ESTADO.read_text())
    return {"vistos": {}, "subs": [], "tg_offset": 0, "rentas": {}}


def guardar(e):
    # olvida anuncios vistos hace más de 120 días para que el fichero no crezca sin fin
    limite = (dt.date.today() - dt.timedelta(days=120)).isoformat()
    e["vistos"] = {k: v for k, v in e["vistos"].items() if v >= limite}
    ESTADO.parent.mkdir(exist_ok=True)
    ESTADO.write_text(json.dumps(e, ensure_ascii=False, indent=0, sort_keys=True))


def cuota(capital, tin=C.HIPOTECA_TIN, anos=C.HIPOTECA_ANOS):
    i = tin / 100 / 12
    return capital * i / (1 - (1 + i) ** (-anos * 12))


def eur(n):
    return f"{n:,.0f} €".replace(",", ".")


# ── Alquiler de referencia (€/m²/mes) por municipio y distrito ────────────
def renta_ref(estado, municipio):
    hoy = dt.date.today().isoformat()
    r = estado["rentas"].get(municipio)
    if r and r.get("fecha") == hoy:
        return r
    muestras = {}
    todas = []
    pares = []
    for pag in (1, 2, 3):
        lista, _ = F.buscar("alquiler", municipio, pag, sortType="publicationDate")
        if not lista:
            break
        for x in lista:
            if x["m2"] and 30 <= x["m2"] <= 200 and 200 <= x["precio"] <= 6000:
                v = x["precio"] / x["m2"]
                todas.append(v)
                muestras.setdefault(x["distrito"] or "?", []).append(v)
                pares.append([x["m2"], x["precio"], x["distrito"] or "?"])
        time.sleep(1.5)
    if len(todas) < 8:
        return r  # sin datos suficientes: usa lo último que hubiera
    def p35(v):
        v = sorted(v)
        return v[int(len(v) * 0.35)]
    r = {"fecha": hoy, "ciudad": round(p35(todas), 2), "n": len(todas),
         "distritos": {d: round(p35(v), 2) for d, v in muestras.items() if len(v) >= 6},
         "pares": pares}
    estado["rentas"][municipio] = r
    return r


def venta_ref(estado, municipio):
    """Mediana de €/m² en venta (ciudad y por distrito) con anuncios sin filtro de precio. Se renueva cada 7 días."""
    r = estado.setdefault("ventas", {}).get(municipio)
    if r and (dt.date.today() - dt.date.fromisoformat(r["fecha"])).days < 7:
        return r
    todas, por = [], {}
    for pag in (1, 2, 3):
        lista, _ = F.buscar("comprar", municipio, pag, minSurface=40)
        if not lista:
            break
        for x in lista:
            if x["m2"] and 40 <= x["m2"] <= 200 and x["precio"] > 20_000 and not (x["subasta"] or x["ocupado"] or x["nuda"]):
                v = x["precio"] / x["m2"]
                todas.append(v)
                por.setdefault(x["distrito"] or "?", []).append(v)
        time.sleep(1.0)
    if len(todas) < 15:
        return r
    r = {"fecha": dt.date.today().isoformat(), "ciudad": round(statistics.median(todas)),
         "distritos": {d: round(statistics.median(v)) for d, v in por.items() if len(v) >= 4}}
    estado["ventas"][municipio] = r
    return r


def zona_marginal(x, ciudad, vref):
    """Devuelve el motivo si el anuncio está en zona marginal (lista investigada o precio anómalo), o None."""
    z = ZONAS.get(ciudad) or {}
    for nombre in z.get("zonas", []):
        if nombre in (x["barrio"], x["distrito"]):
            return f"zona marginal ({nombre})"
    texto = f"{x['barrio']} {x['distrito']} {x['municipio']}".lower()
    for kw in z.get("claves", []):
        if kw in texto:
            return f"zona marginal ({kw})"
    if vref:
        med = vref["ciudad"]
        d = vref["distritos"].get(x["distrito"])
        if d and d < 0.65 * med:
            return f"distrito muy por debajo de la media ({d} vs {med} €/m²)"
        if x["m2"] and x["precio"] / x["m2"] < 0.50 * med:
            return f"precio anómalo ({round(x['precio'] / x['m2'])} vs {med} €/m²)"
    return None


def renta_estimada(ref, anuncio):
    """Alquiler prudente: percentil 35 de pisos de tamaño parecido (±25 %); si no hay bastantes,
    €/m² prudente del distrito o la ciudad con la superficie limitada a 90 m²."""
    if not ref:
        return None, None
    m2 = anuncio["m2"]
    pares = [p for p in ref.get("pares", []) if 0.75 * m2 <= p[0] <= 1.25 * m2]
    barrio = sorted(p[1] for p in pares if len(p) > 2 and p[2] == anuncio["distrito"])
    if len(barrio) >= 5:
        return barrio[int(len(barrio) * 0.35)], f"{len(barrio)} pisos parecidos del mismo distrito"
    if anuncio["distrito"] in ref["distritos"]:
        # el distrito tiene datos pero pocos de este tamaño: €/m² del distrito, más fiable que la ciudad
        return ref["distritos"][anuncio["distrito"]] * min(m2, 90), "€/m² del distrito"
    parecidos = sorted(p[1] for p in pares)
    if len(parecidos) >= 6:
        # sin datos del barrio: se rebaja un 10 % por prudencia
        return parecidos[int(len(parecidos) * 0.30)] * 0.9, f"{len(parecidos)} pisos parecidos de la ciudad (−10 % por no tener datos del barrio)"
    eur_m2 = ref["distritos"].get(anuncio["distrito"]) or ref["ciudad"]
    fuente = "€/m² del distrito" if anuncio["distrito"] in ref["distritos"] else "€/m² de la ciudad"
    return eur_m2 * min(m2, 90), fuente


# ── Filtro de vivienda propia ─────────────────────────────────────────────
def descarte_basico(x):
    if x["id"] in C.EXCLUIDOS:
        return "descartado a mano"
    if x["ocupado"] or x["subasta"] or x["nuda"] or x["alquilado"] or x["sin_visitas"]:
        return "ocupado/subasta/nuda/alquilado"
    if BASURA.search(x["descripcion"]):
        return "texto sospechoso"
    if len(x["fotos"]) < C.FOTOS_MIN:
        return f"solo {len(x['fotos'])} fotos"
    return None


ORD = {"primer": 1, "segund": 2, "tercer": 3, "cuart": 4, "quint": 5, "sext": 6, "s[eé]ptim": 7, "octav": 8}


def planta_en_texto(t):
    m = re.search(r"\b(\d{1,2})\s*[ºª°]?\s*planta\b|\b(\d{1,2})\s*[ºª°]\s*piso\b", t, re.I) or re.search(r"(?:planta|piso)\s*(\d{1,2})\s*[ºª°]", t, re.I)
    if m:
        return int(next(g for g in m.groups() if g))
    for raiz, n in ORD.items():
        if re.search(rf"\b{raiz}[oa]?\s+(?:planta|piso)\b|\b(?:planta|piso)\s+{raiz}[oa]?\b|\b{raiz}[oa]?\s+sin ascensor", t, re.I):
            return n
    if re.search(r"planta baja|\bbajo\b", t, re.I):
        return 0
    return None


def evaluar_propia(x, es_casa):
    motivo = descarte_basico(x)
    if motivo:
        return None, motivo
    # zonas a evitar en la vivienda propia (lista aparte, clave "mallorca-propia")
    texto = f"{x['barrio']} {x['distrito']}".lower()
    evitar = next((kw for kw in ZONAS.get("mallorca-propia", []) if kw in texto), None)
    if evitar:
        return None, f"zona a evitar ({evitar})"
    if not (C.PRECIO_MIN <= x["precio"] <= C.PRECIO_MAX):
        return None, "precio"
    if x["m2"] < C.M2_MIN or x["hab"] < C.HABITACIONES_MIN:
        return None, "tamaño"
    tipo = x["tipo"] or "Flat"
    if tipo in ("Study", "Loft", "Room"):
        return None, "estudio"
    if es_casa == (tipo in TIPOS_PISO):
        return None, "otra categoría"
    # completa con la ficha: ascensor, planta y estado reales
    det = F.ficha(x["url"])
    time.sleep(0.3)
    x.update({k: v for k, v in det.items() if v is not None})
    estado = det.get("estado") or ""
    barato = x["precio"] <= C.PRECIO_MAX_REFORMAR
    if not barato:
        # solo pisos/casas en condiciones: estado declarado y bueno, y nada de obras en el texto
        if estado not in ESTADOS_BUENOS:
            return None, f"estado '{estado or 'no consta'}'"
        if OBRAS.search(x["descripcion"]):
            return None, "la descripción habla de reforma"
    if not es_casa:
        if not det.get("planta_txt"):
            p = planta_en_texto(x["descripcion"])
            if p is not None:
                x["planta"], x["planta_txt"] = p, f"{p}.ª planta (según la descripción)"
            else:
                x["planta"], x["planta_txt"] = None, "planta no consta"
        if re.search(r"sin ascensor", x["descripcion"], re.I):
            x["ascensor"] = False
        planta = x.get("planta") or 0
        if planta > C.PLANTA_MAX_SIN_ASCENSOR and not x.get("ascensor"):
            return None, f"{planta}.ª sin ascensor"
    return x, None


def texto_propia(x, ref):
    fuera = x["precio"] > C.PRECIO_OBJETIVO
    planta = x.get("planta_txt") or ("planta baja" if x.get("planta") == 0 else f"{x['planta']}.ª planta" if x.get("planta") else "planta no consta")
    asc = "con ascensor" if x.get("ascensor") else "sin ascensor"
    q = cuota(x["precio"])
    renta, fuente = renta_estimada(ref, x)
    lin = [
        f"🏠 <b>{'Piso' if (x['tipo'] or 'Flat') in TIPOS_PISO else 'Casa'} en {x['barrio'] or x['municipio']}</b> ({x['municipio']})",
        f"💶 <b>{eur(x['precio'])}</b>{'  ⚠️ por encima de 225k' if fuera else ''}{'  📉 rebajado' if x['rebajado'] else ''}",
        f"📐 {x['m2']} m² · {x['hab']} hab · {x['banos']} baño{'s' if x['banos'] != 1 else ''} · {eur(x['precio']/x['m2'])}/m²",
        (f"🏢 {planta}, {asc} · " if (x['tipo'] or 'Flat') in TIPOS_PISO else "🏡 ") + f"estado: {x.get('estado') or 'no consta'}" + (f" · energía {x['energia']}" if x.get('energia') else ""),
        f"🏦 Cuota BBVA 100 % ({C.HIPOTECA_TIN:.2f} %, {C.HIPOTECA_ANOS} años): <b>{eur(q)}/mes</b>",
    ]
    if renta:
        lin.append(f"🔑 Alquiler estimado: {eur(round(renta, -1))}/mes (prudente: {fuente}) → "
                   f"{renta*12/x['precio']*100:.1f} % bruto")
    extra = []
    if x["terraza"]:
        extra.append("terraza/balcón")
    if x["garaje"]:
        extra.append("garaje")
    if x["particular"]:
        extra.append("particular, sin agencia")
    if extra:
        lin.append("✨ " + ", ".join(extra))
    lin.append(f"📸 {len(x['fotos'])} fotos · {x['anunciante'] or 'anunciante'}")
    return "\n".join(lin)


def modo_local(estado, prueba=False):
    bot = T.Bot("mallorca")
    subs = [] if prueba else bot.actualizar_suscriptores(estado)
    if not C.LOCAL_FOTOCASA and not prueba:
        print("fotocasa Mallorca: lo hace el Apps Script cada minuto; aquí solo suscriptores")
        return
    primera = not estado.get("inicializado")
    hoy = dt.date.today().isoformat()
    candidatos = []
    busquedas = [(m, False) for m in C.PISOS_MUNICIPIOS] + [(m, True) for m in C.CASAS_MUNICIPIOS]
    revisados = set()
    for muni, es_casa in busquedas:
        lista = []
        for pag in ((1, 2) if muni == "palma-de-mallorca" else (1,)):
            l, _ = F.buscar("comprar", muni, pag, minPrice=C.PRECIO_MIN, maxPrice=C.PRECIO_MAX,
                            minSurface=C.M2_MIN, sortType="publicationDate")
            lista += l or []
            time.sleep(0.3)
        for x in lista:
            clave = f"fc:{x['id']}"
            if clave in estado["vistos"] or (clave, es_casa) in revisados:
                continue
            revisados.add((clave, es_casa))
            ok, motivo = evaluar_propia(x, es_casa)
            if ok:
                candidatos.append((ok, muni))
                estado["vistos"][clave] = hoy
            elif motivo != "otra categoría":
                estado["vistos"][clave] = hoy  # descartado: no lo vuelvas a mirar
    candidatos.sort(key=lambda t: t[0]["precio"])
    if primera and candidatos and not prueba:
        bot.texto_todos(f"📋 <b>Lo que hay ahora mismo</b> que encaja contigo: {len(candidatos)} anuncios. "
                        "A partir de aquí solo te avisaré de los nuevos.")
    enviados = 0
    for x, muni in candidatos:
        ref = renta_ref(estado, muni) if muni == "palma-de-mallorca" else estado["rentas"].get(muni)
        txt = texto_propia(x, ref)
        print("AVISO\n" + txt + "\n" + x["url"] + "\n")
        if not prueba:
            bot.anuncio(txt, x["url"], x["fotos"][0] if x["fotos"] else None)
            enviados += 1
            time.sleep(0.5)
        if primera and enviados >= 10:
            break
    estado["inicializado"] = True
    print(f"local: {len(candidatos)} avisos, {len(revisados)} anuncios nuevos revisados, {len(subs)} suscriptores")


# ── Inversión en toda España ─────────────────────────────────────────────
def modo_nacional(estado, prueba=False):
    bot = T.Bot("inversion")
    if not prueba:
        bot.actualizar_suscriptores(estado)
    hoy = dt.date.today().isoformat()
    oportunidades = []
    for ciudad in C.CIUDADES_INVERSION:
        ref = renta_ref(estado, ciudad)
        if not ref:
            print("sin referencia de alquiler:", ciudad)
            continue
        vref = venta_ref(estado, ciudad)
        for pag in (1, 2):
            lista, _ = F.buscar("comprar", ciudad, pag, maxPrice=C.INV_PRECIO_MAX,
                                minSurface=C.INV_M2_MIN, sortType="publicationDate")
            time.sleep(1.5)
            for x in lista or []:
                clave = f"inv:{x['id']}"
                if clave in estado["vistos"]:
                    continue
                estado["vistos"][clave] = hoy
                if descarte_basico(x) or not (C.INV_M2_MIN <= x["m2"] <= C.INV_M2_MAX) or x["precio"] < 25_000:
                    continue
                if x["hab"] < 1 or len(x["fotos"]) < C.INV_FOTOS_MIN:
                    continue
                marg = zona_marginal(x, ciudad, vref)
                if marg:
                    print("descartado", ciudad, x["barrio"], marg)
                    continue
                renta, fuente = renta_estimada(ref, x)
                if not renta:
                    continue
                # primer corte rápido con el precio sin reforma
                if renta * 12 / (x["precio"] * 1.10 + x["m2"] * C.REFORMA_EUR_M2) * 100 >= C.INV_RENTAB_MIN or \
                        renta * 12 / x["precio"] * 100 >= C.INV_RENTAB_MIN + 2:
                    oportunidades.append([0, 0, renta, fuente, ref, x, ciudad])
    # ficha completa de los preseleccionados y cálculo con reforma, gastos y planta
    finales = []
    for o in sorted(oportunidades, key=lambda t: -t[2] * 12 / t[5]["precio"])[:120]:
        renta, x = o[2], o[5]
        x.update({k: v for k, v in F.ficha(x["url"]).items() if v is not None})
        time.sleep(1)
        estado_txt = (x.get("estado") or "").lower()
        planta_txt = (x.get("planta_txt") or "").lower()
        if any(w in planta_txt for w in ("sótano", "semi")):
            continue
        if (x.get("planta") or 0) > C.PLANTA_MAX_SIN_ASCENSOR and not x.get("ascensor"):
            continue
        extra = x["m2"] * (C.REFORMA_EUR_M2 if "reformar" in estado_txt else C.COLCHON_EUR_M2 if not estado_txt else 0)
        coste = x["precio"] * 1.10 + extra
        bruta = renta * 12 / x["precio"] * 100
        ajustada = renta * 12 / coste * 100
        neta = (renta * 12 * 0.92 - x["precio"] * C.GASTOS_ANUALES_PCT / 100) / coste * 100
        if ajustada < C.INV_RENTAB_MIN:
            continue
        if ajustada > C.INV_RENTAB_MAX_CREIBLE and (not x.get("estado") or x["hab"] < 2):
            continue
        o[0], o[1] = ajustada, neta
        o.append({"bruta": bruta, "coste": coste, "extra": extra})
        finales.append(o)
    oportunidades = finales
    oportunidades.sort(key=lambda t: -t[0])
    finales = oportunidades[:C.INV_MAX_AVISOS_DIA]
    if not finales:
        print("nacional: sin oportunidades hoy")
        return
    cab = (f"📈 <b>Chollos de inversión de hoy</b> ({len(oportunidades)} por encima del "
           f"{C.INV_RENTAB_MIN:.0f} % contando reforma y gastos; te paso los {len(finales)} mejores)")
    if not prueba:
        bot.texto_todos(cab)
    for ajustada, neta, renta, fuente, ref, x, ciudad, cal in finales:
        alertas = []
        if ajustada >= 13:
            alertas.append("rentabilidad muy alta: suele esconder barrio conflictivo, mal estado o cargas — revisa fotos y zona")
        if (x.get("estado") or "") in ESTADOS_REFORMA:
            alertas.append("hay que reformar: resta unos 400–600 €/m²")
        txt = "\n".join([
            f"📈 <b>{x['municipio']} · {x['barrio']}</b>",
            f"💶 <b>{eur(x['precio'])}</b> · {x['m2']} m² · {x['hab']} hab · {eur(x['precio']/x['m2'])}/m²",
            f"🔑 Alquiler estimado {eur(round(renta, -1))}/mes (prudente: {fuente}; {ref['n']} alquileres en la ciudad)",
            f"📊 Rentabilidad <b>{ajustada:.1f} %</b> sobre el coste total ({eur(cal['coste'])} con ITP, gastos"
            + (f" y {eur(cal['extra'])} de reforma" if cal['extra'] else "") + f") · ~{neta:.1f} % neta · {cal['bruta']:.1f} % sobre el precio",
            f"🏢 {x.get('planta_txt') or 'planta no consta'} · {'ascensor' if x.get('ascensor') else 'sin ascensor'} · {x.get('estado') or 'estado no consta'}",
            f"🏦 Al 70 % de hipoteca: entrada+gastos ≈ {eur(x['precio']*0.40)} · cuota ≈ {eur(cuota(x['precio']*0.7, 3.0, 30))}/mes",
        ] + [f"⚠️ {a}" for a in alertas] + [f"📸 {len(x['fotos'])} fotos"])
        print("INVERSIÓN\n" + txt + "\n" + x["url"] + "\n")
        if not prueba:
            bot.anuncio(txt, x["url"], x["fotos"][0] if x["fotos"] else None)
            time.sleep(0.5)


def main():
    modo = sys.argv[1] if len(sys.argv) > 1 else "local"
    prueba = "prueba" in sys.argv
    estado = cargar()
    if modo.startswith("nacional"):
        modo_nacional(estado, prueba)
    elif modo == "licitaciones":
        from .licitaciones import modo_licitaciones
        bot = T.Bot("licitaciones")
        if not prueba:
            bot.actualizar_suscriptores(estado)
        modo_licitaciones(estado, bot, prueba)
    elif modo == "licitaciones-historico":
        from .licitaciones import modo_historico
        bot = T.Bot("licitaciones")
        if not prueba:
            bot.actualizar_suscriptores(estado)
        modo_historico(estado, bot, sys.argv[2], prueba)
    elif modo == "subvenciones":
        from . import subvenciones as S
        if S.vigente():
            bot = T.Bot("subvenciones")
            try:
                if not prueba and bot.token:
                    bot.actualizar_suscriptores(estado)
                S.modo_subvenciones(estado, bot, prueba)
            except Exception as e:  # noqa: BLE001  (un fallo de la BDNS no debe romper el guardado del estado)
                print("subvenciones: error", type(e).__name__, e)
        else:
            print("subvenciones: el radar terminó el 31-12-2027; no hago nada")
    elif modo == "subastas":
        from .subastas import modo_subastas
        bot = T.Bot("mallorca")
        if not prueba:
            bot.actualizar_suscriptores(estado)
        modo_subastas(estado, bot, prueba)
    elif modo == "tarragona":
        from .tarragona import modo_tarragona
        bot = T.Bot("tarragona")
        if not prueba:
            bot.actualizar_suscriptores(estado)
        modo_tarragona(estado, bot, prueba)
    elif modo == "fincas":
        from .fincas import modo_fincas
        bot = T.Bot("mallorca")
        if not prueba:
            bot.actualizar_suscriptores(estado)
        modo_fincas(estado, bot, prueba)
        from .permutas import modo_permutas
        hoy = dt.date.today().isoformat()   # tarda unos 8 min: una vez al día para no gastar minutos de GitHub
        if prueba or estado.get("per_ultima") != hoy:
            modo_permutas(estado, bot, prueba)
            estado["per_ultima"] = hoy
    elif modo == "obranueva":
        from .obra_nueva import modo_obra_nueva
        bot = T.Bot("mallorca")
        if not prueba:
            bot.actualizar_suscriptores(estado)
        modo_obra_nueva(estado, bot, prueba)
    elif modo == "bancos":
        from .bancos import modo_bancos
        bot = T.Bot("mallorca")
        if not prueba:
            bot.actualizar_suscriptores(estado)
        modo_bancos(estado, bot, prueba)
    elif modo == "repesca":
        from .repesca import modo_repesca
        bot = T.Bot("mallorca")
        if not prueba:
            bot.actualizar_suscriptores(estado)
        modo_repesca(estado, bot, prueba)
    elif modo == "galicia":
        from .galicia import modo_galicia
        modo_galicia(estado, T.Bot("inversion"), prueba)
    else:
        modo_local(estado, prueba)
    if not prueba:
        guardar(estado)


if __name__ == "__main__":
    main()
