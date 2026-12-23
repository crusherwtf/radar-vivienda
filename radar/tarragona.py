"""Pisos baratos en el Camp de Tarragona (≤50.000 €) para alquilar o para reformar y vender.
Fuentes: fotocasa (incluye habitaclia, que ya es la misma plataforma), pisos.com y milanuncios (solo lo que no viene
de fotocasa: sobre todo particulares). Idealista llega por correo al Apps Script (alertas «TARRAGONA …»).
yaencontre da 403; Solvia/Haya/Aliseda no se pueden leer y sus pisos ya salen en los portales.
Va por su propio bot (secreto TELEGRAM_TOKEN_TARRAGONA), cada 3 horas."""
import datetime as dt
import re
import time
import unicodedata

from . import config as C
from . import fotocasa as F
from . import milanuncios as M
from . import pisoscom as P
from .main import BASURA, ESTADOS_REFORMA, TIPOS_PISO, ZONAS, cuota, eur, planta_en_texto, renta_estimada, \
    renta_ref, venta_ref

# slug de fotocasa → slug de pisos.com
MUNICIPIOS = {
    "tarragona-capital": "tarragona_capital", "reus": "reus", "salou": "salou", "cambrils": "cambrils",
    "vila-seca": "vila_seca", "la-canonja": "la_canonja", "constanti": "constanti",
    "torredembarra": "torredembarra", "altafulla": "altafulla", "creixell": "creixell",
    "el-catllar": "el_catllar", "roda-de-bera": "roda_de_bera", "riudoms": "riudoms",
    "la-selva-del-camp": "la_selva_del_camp", "vilallonga-del-camp": "vilallonga_del_camp",
    "el-morell": "el_morell", "la-pobla-de-mafumet": "la_pobla_de_mafumet",
    "mont-roig-del-camp": "mont_roig_del_camp",
}
# trampas típicas de los pisos tan baratos (además de BASURA): sin llaves, sin visitas, solo con fondos propios…
TRAMPA = re.compile(r"posesi[oó]n|no visitable|no se puede visitar|sin visitas|no (est[aá] )?disponible para visit|"
                    r"posible ocupaci|fondos propios|sin financiaci|cr[eé]dito hipotecario|derechos de|"
                    r"proindiviso|pro indiviso|participaci[oó]n del|\d+ ?% (de la|del) (vivienda|inmueble|propiedad)|"
                    r"renta vitalicia|usufructo|okupad|ocupaci[oó]n ilegal|precinto|s[oó]tano|tapiad|"
                    r"vivienda o local|local o vivienda|\bbusco\b|inmueble alquilado|vivienda alquilada|"
                    r"actualmente alquilad|contrato de (alquiler|arrendamiento)|inquilin|local comercial|antiguo local|"
                    r"uso comercial|bajo comercial", re.I)
# milanuncios: el particular pone a veces un municipio que no es; si la descripción nombra uno de fuera, se descarta
FUERA = re.compile(r"\b(tortosa|amposta|valls|el vendrell|vendrell|calafell|cunit|ulldecona|la r[aà]pita|"
                   r"deltebre|m[oó]ra d|flix|gandesa|montblanc|alcover|falset|l'ametlla|ametlla de mar|"
                   r"l'hospitalet de l'infant|vandell[oò]s|bonastre|la bisbal|lleida|barcelona)\b", re.I)


def _norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\b(capital|de|del|la|el|l)\b|[^a-z]", "", s)


def _huella(x):
    """Mismo piso en fotocasa y pisos.com: mismo municipio, precio y m² (±2)."""
    return f"{_norm(x['municipio'])}|{x['precio']}|{round(x['m2'] / 3)}"


def candidatos():
    for fc, pc in MUNICIPIOS.items():
        for x in (F.buscar("comprar", fc, 1, maxPrice=C.TGN_PRECIO_MAX, sortType="publicationDate")[0] or []):
            x["fuente"], x["slug"] = "fotocasa", fc
            x.setdefault("n_fotos", len(x["fotos"]))
            yield x
        time.sleep(0.8)
        for x in P.buscar(pc, C.TGN_PRECIO_MAX) or []:
            # pisos.com rellena con pueblos de alrededor: solo los del propio municipio
            if _norm(fc) not in _norm(x["municipio"]):
                continue
            x["slug"] = fc
            yield x
        time.sleep(0.8)
        for x in M.buscar(fc.replace("-capital", ""), "tarragona", C.TGN_PRECIO_MAX) or []:
            if _norm(fc) not in _norm(x["municipio"]):
                continue
            x["slug"] = fc
            yield x
        time.sleep(0.8)


def zona_mala(x, vref):
    z = ZONAS.get(x["slug"]) or {}
    # milanuncios no da el barrio: se busca en la descripción
    texto = _norm(f"{x['barrio']} {x['distrito']}" + (x["descripcion"] if x["fuente"] == "milanuncios" else ""))
    for kw in z.get("claves", []) + z.get("zonas", []) + C.TGN_ZONAS_EVITAR.get(x["slug"], []):
        if _norm(kw) and _norm(kw) in texto:
            return kw
    if vref and vref["distritos"].get(x["distrito"]) and vref["distritos"][x["distrito"]] < 0.6 * vref["ciudad"]:
        return f"distrito barato ({vref['distritos'][x['distrito']]} vs {vref['ciudad']} €/m²)"
    return None


def evaluar(x, vref):
    if x["id"] in C.EXCLUIDOS:
        return "descartado a mano"
    if not (C.TGN_PRECIO_MIN <= x["precio"] <= C.TGN_PRECIO_MAX):
        return "precio"
    if x["ocupado"] or x["subasta"] or x["nuda"] or x["alquilado"] or x["sin_visitas"]:
        return "ocupado/subasta/nuda/alquilado"
    if (x["tipo"] or "Flat") not in TIPOS_PISO | {"Study", "Loft"}:
        return f"tipo {x['tipo']}"
    if x["m2"] and x["m2"] < C.TGN_M2_MIN:
        return "pequeño"
    if BASURA.search(x["descripcion"]) or TRAMPA.search(x["descripcion"]):
        return "texto sospechoso"
    if x["fuente"] == "milanuncios" and FUERA.search(x["descripcion"]):
        return f"otro municipio ({FUERA.search(x['descripcion']).group(0)})"
    z = zona_mala(x, vref)
    if z:
        return f"zona ({z})"
    return None


def completar(x):
    if x["fuente"] != "milanuncios":  # milanuncios ya trae la descripción entera en el listado
        det = (F.ficha if x["fuente"] == "fotocasa" else P.ficha)(x["url"])
        x.update({k: v for k, v in det.items() if v is not None})
    if not x.get("planta_txt"):
        p = planta_en_texto(x["descripcion"])
        x["planta"], x["planta_txt"] = (p, f"{p}.ª planta (según la descripción)") if p is not None else (None, None)
    if re.search(r"sin ascensor", x["descripcion"], re.I):
        x["ascensor"] = False
    if BASURA.search(x["descripcion"]) or TRAMPA.search(x["descripcion"]):
        return "texto sospechoso (ficha)"
    if any(w in (x.get("planta_txt") or "").lower() for w in ("sótano", "semisótano")):
        return "sótano"
    if (x.get("planta") or 0) > C.PLANTA_MAX_SIN_ASCENSOR and not x.get("ascensor"):
        return f"{x['planta']}.ª sin ascensor"
    if (x.get("n_fotos") or 0) < C.TGN_FOTOS_MIN:
        return f"solo {x.get('n_fotos') or 0} fotos"
    return None


def cuentas(x, ref, vref):
    """Alquiler (rentabilidad sobre coste total) y reformar-y-vender (margen con la mediana de venta del barrio)."""
    est = (x.get("estado") or "").lower()
    reforma_m2 = C.REFORMA_EUR_M2 if ("reformar" in est or not est) else C.TGN_REFORMA_LIGERA_M2
    m2 = x["m2"] or 60
    reforma = m2 * reforma_m2
    compra = x["precio"] * (1 + C.TGN_ITP_GASTOS)
    out = {"reforma": reforma, "compra": compra}
    renta, fuente = renta_estimada(ref, x) if ref and x["m2"] else (None, None)
    if renta:
        out.update(renta=renta, fuente=fuente, rentab=renta * 12 / (compra + reforma) * 100)
    if vref and x["m2"]:
        eur_m2 = vref["distritos"].get(x["distrito"]) or vref["ciudad"]
        # pisos viejos y grandes no se venden al €/m² medio: se topa la superficie y se rebaja si no hay ascensor
        factor = C.TGN_DESCUENTO_VENTA * (0.85 if (x.get("planta") or 0) >= 2 and not x.get("ascensor") else 1)
        venta = eur_m2 * min(m2, C.TGN_M2_VENTA_MAX) * factor
        coste = compra + reforma + venta * C.TGN_GASTOS_VENTA
        out.update(venta=venta, eur_m2=eur_m2, margen=venta - coste, coste_total=coste)
    return out


def texto(x, c):
    planta = x.get("planta_txt") or ("planta baja" if x.get("planta") == 0 else "planta no consta")
    lin = [
        f"🏷️ <b>Piso en {x['barrio'] or x['municipio']}</b> ({x['municipio']})",
        f"💶 <b>{eur(x['precio'])}</b>{'  📉 rebajado' if x.get('rebajado') else ''} · "
        f"{x['m2'] or '¿?'} m² · {x['hab']} hab" + (f" · {eur(x['precio'] / x['m2'])}/m²" if x["m2"] else ""),
        f"🏢 {planta}, {'con ascensor' if x.get('ascensor') else 'sin ascensor'} · estado: {x.get('estado') or 'no consta'}",
    ]
    if c.get("renta"):
        lin.append(f"🔑 <b>Alquilar</b>: ~{eur(round(c['renta'], -1))}/mes ({c['fuente']}) → "
                   f"<b>{c['rentab']:.1f} %</b> bruto sobre {eur(c['compra'] + c['reforma'])} "
                   f"(compra + ITP/notaría + {eur(c['reforma'])} de reforma)")
    if c.get("venta"):
        signo = "🟢" if c["margen"] > 15_000 else "🟡" if c["margen"] > 0 else "🔴"
        lin.append(f"🔨 <b>Reformar y vender</b>: ~{eur(round(c['venta'], -3))} ({eur(c['eur_m2'])}/m² de la zona, a la baja) "
                   f"→ {signo} <b>{'+' if c['margen'] >= 0 else ''}{eur(round(c['margen'], -3))}</b> de margen antes de IRPF")
    lin.append(f"🏦 Hipoteca 80 % a 30 años ≈ {eur(cuota(x['precio'] * 0.8, 3.0, 30))}/mes")
    if (x.get("estado") or "") in ESTADOS_REFORMA:
        lin.append("⚠️ a reformar: mira fotos de baño, cocina, ventanas e instalación eléctrica")
    lin.append(f"📸 {x.get('n_fotos') or len(x['fotos'])} fotos · {x['fuente']}")
    return "\n".join(lin)


def modo_tarragona(estado, bot, prueba=False):
    hoy = dt.date.today().isoformat()
    vistos = estado.setdefault("tgn_vistos", {})
    huellas = estado.setdefault("tgn_huellas", {})
    # sin nadie suscrito no se marca nada como visto: el primero que escriba al bot recibe todo lo que hay
    marcar = bool(bot.subs) and not prueba
    refs, vrefs, enviados, ya = {}, {}, 0, set()
    for x in candidatos():
        if x["id"] in vistos or _huella(x) in huellas or _huella(x) in ya:
            continue
        ya.add(_huella(x))
        slug = x["slug"]
        if slug not in vrefs:
            vrefs[slug] = venta_ref(estado, slug)
        motivo = evaluar(x, vrefs[slug])
        if not motivo:
            motivo = completar(x)
            time.sleep(0.5)
        if marcar:
            vistos[x["id"]] = hoy
        if motivo:
            print("descartado", x["fuente"], x["municipio"], x["barrio"], x["precio"], "→", motivo)
            continue
        if marcar:
            huellas[_huella(x)] = hoy
        if slug not in refs:
            refs[slug] = renta_ref(estado, slug)
        txt = texto(x, cuentas(x, refs[slug], vrefs[slug]))
        print("TARRAGONA\n" + txt + "\n" + x["url"] + "\n")
        enviados += 1
        if not prueba:
            bot.anuncio(txt, x["url"], x["fotos"][0] if x["fotos"] else None)
            time.sleep(0.5)
    # limpieza: lo visto hace más de 120 días
    limite = (dt.date.today() - dt.timedelta(days=120)).isoformat()
    for d in (vistos, huellas):
        for k in [k for k, v in d.items() if v < limite]:
            del d[k]
    print(f"tarragona: {enviados} avisos")
