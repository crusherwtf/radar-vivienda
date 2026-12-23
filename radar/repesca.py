"""Repesca de pisos y casas normales (21-dic-2026): lo que el Apps Script no puede ver.

El Apps Script mira cada minuto solo la primera página de fotocasa y da por visto cada anuncio la primera vez. Se escapaban:
  1. pisos antiguos que bajan de precio y entran en el rango (salen en páginas de atrás);
  2. pisos publicados con pocas fotos a los que luego les ponen más;
  3. pisos.com, que solo se leía para bancos, ocupados y subastas.
Mismos criterios que el Apps Script (fcEvaluar_). Lo que él ya manda no se repite.
"""
import datetime as dt
import re
import time
import unicodedata

from . import config as C
from . import fotocasa as F
from . import pisoscom as P
from .bancos import OTRA_ISLA
from .main import BASURA, ESTADOS_BUENOS, OBRAS, TIPOS_PISO, ZONAS, cuota, eur, planta_en_texto

MUNICIPIOS = ["palma de mallorca", "marratxi", "santa maria del cami", "calvia", "puigpunyent", "bunyola", "esporles",
              "consell", "llucmajor", "santa eugenia", "valldemossa", "binissalem", "alaro", "algaida", "andratx",
              "sencelles", "lloseta", "inca", "soller"]   # igual que FC_CASAS del Apps Script
ALQUILADO = re.compile(r"inquilin|(actualmente|est[aá]|encuentra|vende) (ya )?(alquilad|arrendad)|^\W*alquilad|"
                       r"no se realizan visitas|cesi[oó]n de cr[eé]dito|proindiviso|posible ocupaci[oó]n", re.I)
NO_ES_CASA = re.compile(r"c[eé]dula (de habitabilidad )?comercial|como local|escriturado como|obra parada|en construcci[oó]n|"
                        r"proyecto (b[aá]sico )?(aprobado|incluido|visado)|licencias? (municipal|de obra)|inacabad", re.I)
POCAS = "pocas fotos"
POR_PAGINA = 30
FALLOS_AVISO = 6   # unas doce horas sin poder leer una fuente


def norm(s):
    s = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn").strip()


def _fotos(x):
    return max(len(x["fotos"]), x.get("n_fotos") or 0)


def en_rango(x):
    muni = norm(x["municipio"])
    return (C.PRECIO_MIN <= x["precio"] <= C.PRECIO_MAX
            and any(re.search(rf"(^|[^a-z]){re.escape(m)}($|[^a-z])", muni) for m in MUNICIPIOS)
            and not OTRA_ISLA.search(f"{x['municipio']} {x['barrio']}"))


def motivo(x, ficha):
    """Por qué no se avisa (None = se avisa). `ficha(url)` completa descripción, planta, ascensor y estado."""
    if x["id"] in C.EXCLUIDOS:
        return "descartado a mano"
    if not en_rango(x):
        return "precio o municipio"
    if x["nuda"] or x["alquilado"] or x["ocupado"] or x["subasta"]:
        return "alquilado, ocupado o subasta"     # ocupados y subastas van por radar/bancos.py
    if x["m2"] < C.M2_MIN or (x["hab"] and x["hab"] < C.HABITACIONES_MIN) or x["tipo"] in ("Study", "Loft", "Room", "Estudio"):
        return "tamaño"
    if any(k in norm(f"{x['barrio']} {x['distrito']}") for k in ZONAS.get("mallorca-propia", [])):
        return "zona a evitar"
    fotos = _fotos(x)
    x.update({k: v for k, v in ficha(x["url"]).items() if v is not None})
    d = x["descripcion"]
    if BASURA.search(d) or ALQUILADO.search(d) or NO_ES_CASA.search(d):
        return "texto sospechoso"
    if (x.get("estado") and x["fuente"] == "fotocasa" and x["estado"] not in ESTADOS_BUENOS) or OBRAS.search(d) \
            or "reformar" in norm(x.get("estado")):
        return "a reformar"
    if (x["tipo"] or "Flat") in TIPOS_PISO:
        if not x.get("planta_txt"):
            p = planta_en_texto(d)
            x["planta"], x["planta_txt"] = p, (f"{p}.ª planta (según la descripción)" if p is not None else "planta no consta")
        if re.search(r"sin ascensor", d, re.I):
            x["ascensor"] = False
        if (x["planta"] or 0) > 20:
            x["planta"] = None
        if (x["planta"] or 0) > C.PLANTA_MAX_SIN_ASCENSOR and not x.get("ascensor"):
            return "alto sin ascensor"
    x["n_fotos"] = max(fotos, _fotos(x))
    if x["n_fotos"] < C.FOTOS_POCAS:
        return POCAS
    return None


def gemelo(x, otros):
    """El mismo piso anunciado en fotocasa (precio y superficie casi iguales)."""
    return any(abs(x["precio"] - y["precio"]) <= 1500 and abs(x["m2"] - y["m2"]) <= 4 for y in otros)


def texto(x, por_que):
    piso = (x["tipo"] or "Flat") in TIPOS_PISO
    lin = [f"🏠 <b>{'Piso' if piso else 'Casa'} en {x['barrio'] or x['municipio']}</b> ({x['municipio']})",
           f"💶 <b>{eur(x['precio'])}</b>" + ("  📉 rebajado" if x["rebajado"] else ""),
           f"📐 {x['m2']} m² · {x['hab'] or '¿?'} hab · {eur(x['precio'] / x['m2'])}/m²",
           (f"🏢 {x.get('planta_txt') or 'planta no consta'}, {'con' if x.get('ascensor') else 'sin'} ascensor · " if piso else "🏡 ")
           + f"estado: {x.get('estado') or 'no consta'}",
           f"🏦 Cuota BBVA 100 % ({C.HIPOTECA_TIN:.2f} %, {C.HIPOTECA_ANOS} años): <b>{eur(cuota(x['precio']))}/mes</b>",
           f"🔎 {por_que} · 📸 {x['n_fotos']} fotos" + (" ⚠️ <b>pocas fotos</b>: pide más antes de ir" if x["n_fotos"] < C.FOTOS_MIN else "")]
    return "\n".join(lin)


def leer_fotocasa():
    """Todas las páginas del rango, lo más nuevo primero. None si no responde."""
    out, ids = [], set()
    for p in range(1, 21):
        lista, _ = F.buscar("comprar", "mallorca", p, minPrice=C.PRECIO_MIN, maxPrice=C.PRECIO_MAX,
                            minSurface=C.M2_MIN, sortType="publicationDate")
        if lista is None:
            return None      # a medias no vale: se confundiría lo que falta con lo que ha cambiado
        if not lista:
            break
        for i, x in enumerate(lista):
            if x["id"] not in ids:
                ids.add(x["id"])
                out.append(x | {"fuente": "fotocasa", "puesto": (p - 1) * POR_PAGINA + i})
        time.sleep(0.8)
    return out or None


def leer_pisoscom(a_fondo):
    out = {}
    for slug, paginas in (("illes_balears", 8 if a_fondo else 3), ("palma_de_mallorca", 4 if a_fondo else 2)):
        for p in range(1, paginas + 1):
            rs = P.buscar(slug, C.PRECIO_MAX, p)
            if not rs:
                if p == 1:
                    return None
                break
            out.update((x["id"], x) for x in rs)
            time.sleep(0.8)
    return list(out.values())


def repasar(fc, pc, estado, hoy, ficha_fc=F.ficha, ficha_pc=P.ficha):
    """Parte sin envíos: devuelve [(anuncio, por qué se avisa)] y apunta en el estado lo ya mirado."""
    e = estado.setdefault("repesca", {})
    vistos, espera = e.setdefault("vistos", {}), e.setdefault("espera", {})
    primera_fc = not e.get("fc_desde")
    avisos, motivos = [], {}

    def mirar(x, ficha):
        m = motivo(x, ficha)
        k = m or "encaja"
        motivos[k] = motivos.get(k, 0) + 1
        if m == POCAS:
            espera[x["id"]] = hoy        # no se da por visto: se vuelve a mirar por si le ponen fotos
        else:
            vistos[x["id"]] = hoy
        return m

    for x in fc or []:
        if x["id"] in vistos:
            vistos[x["id"]] = hoy
            continue
        esperaba = x["id"] in espera
        if mirar(x, ficha_fc) or primera_fc:
            continue                     # la primera vez solo se toma nota: eso ya lo repasó el Apps Script
        if x["n_fotos"] < C.FOTOS_MIN:   # el Apps Script exige cinco: estos solo salen de aquí
            avisos.append((x, "visto en fotocasa"))
        elif esperaba:
            avisos.append((x, "ya tiene fotos suficientes"))
        elif x["puesto"] >= POR_PAGINA:  # la primera página ya la avisa el Apps Script
            avisos.append((x, "anuncio de hace tiempo que ahora entra en tu precio"))
        espera.pop(x["id"], None)
    if fc:
        e.setdefault("fc_desde", hoy)

    # sin fotocasa no se sabe qué está repetido: pisos.com espera a la siguiente pasada
    con_fotos = [y for y in fc or [] if y["id"] not in espera]
    for x in (pc or []) if fc else []:
        x.setdefault("fuente", "pisos.com")
        huella = f"{x['precio']}|{x['m2']}|{norm(x['barrio'])}"
        if x["id"] in vistos or not en_rango(x):
            continue
        if gemelo(x, con_fotos) or huella in vistos:
            vistos[x["id"]] = hoy
            continue
        if not mirar(x, ficha_pc):
            vistos[huella] = hoy
            espera.pop(x["id"], None)
            avisos.append((x, "visto en pisos.com"))
    limite = (dt.date.fromisoformat(hoy) - dt.timedelta(days=120)).isoformat()
    for d in (vistos, espera):
        for k in [k for k, v in d.items() if v < limite]:
            del d[k]
    return avisos, motivos


def vigilar(estado, bot, prueba, fuentes):
    """Si una fuente lleva medio día sin responder, se dice una vez (antes un fallo así pasaba desapercibido)."""
    f = estado["repesca"].setdefault("fallos", {})
    for nombre, lista in fuentes.items():
        n = f[nombre] = 0 if lista else f.get(nombre, 0) + 1
        if not lista:
            print(f"⚠️ repesca: {nombre} no responde ({n} seguidas)")
        if n == FALLOS_AVISO and not prueba:
            bot.texto_todos(f"⚠️ Llevo unas doce horas sin poder leer <b>{nombre}</b>. Si no te llegan pisos, puede ser por esto.")


def modo_repesca(estado, bot, prueba=False):
    if not bot.subs and not prueba:
        print("repesca: sin suscriptores")
        return
    hoy = dt.date.today().isoformat()
    # a fondo una vez al día: los que esperan fotos o bajan de precio se van quedando en páginas de atrás
    a_fondo = estado.get("repesca", {}).get("pc_a_fondo") != hoy
    fc, pc = leer_fotocasa(), leer_pisoscom(a_fondo)
    avisos, motivos = repasar(fc, pc, estado, hoy)
    if fc and pc:
        estado["repesca"]["pc_a_fondo"] = hoy
    vigilar(estado, bot, prueba, {"fotocasa": fc, "pisos.com": pc})
    for x, por_que in avisos:
        t = texto(x, por_que)
        print("REPESCA\n" + t + "\n" + x["url"] + "\n")
        if not prueba:
            bot.anuncio(t, x["url"], x["fotos"][0] if x["fotos"] else None)
            time.sleep(0.5)
    print(f"repesca: {len(avisos)} avisos · fotocasa {len(fc or [])} · pisos.com {len(pc or [])} · {motivos}")
