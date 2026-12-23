"""Obra nueva en TODA Mallorca (petición del usuario, 4-dic-2026). Bot Mallorca, un aviso por promoción.
  - Libre: solo si el piso más barato cuesta C.OBN_PRECIO_MAX € o menos (10-dic-2026), también sobre plano o en construcción.
  - Protegida o de precio limitado: siempre, cueste lo que cueste.
Fuentes: fotocasa (apartado de obra nueva) y el BOIB (promociones protegidas en venta). Idealista va por el Apps Script
con la búsqueda guardada «RADAR Mallorca OBRA NUEVA …».
No se aplica el límite de 30 min: a ese precio casi no hay obra nueva cerca de Palma. El aviso dice los minutos."""
import datetime as dt
import html as H
import re
import time

from . import config as C
from . import fotocasa as F
from . import subastas as S
from .fincas import ORIGEN
from .galicia import minutos_coche
from .main import cuota, eur

# espejo de PROTEGIDA en el Apps Script
PROTEGIDA = re.compile(r"\b[VH]\.?P\.?[OPLT]\b\.?|protecci[oó]n (oficial|p[uú]blica)|(viviendas?|pisos?) protegid|habitatges? protegi|"
                       r"(precio|preu) (limitado|tasado|limitat|taxat)", re.I)
NO_PROTEGIDA = re.compile(r"\b(no|sin|ni)\b[^.]{0,40}(protecci[oó]n (oficial|p[uú]blica)|\b[VH]\.?P\.?[OPL]\b)", re.I)


def protegida(t):
    return bool(PROTEGIDA.search(NO_PROTEGIDA.sub(" ", t or "")))


def promociones():
    """Anuncios de obra nueva agrupados por promoción: {clave: [anuncio, …]}. None si fotocasa no responde."""
    grupos = {}
    for p in range(1, 15):
        d = F._props(F._get(F.BASE + "/es/comprar/viviendas/mallorca/todas-las-zonas/obra-nueva/l" + (f"/{p}" if p > 1 else "")
                            + "?sortType=publicationDate"))
        if d is None and p == 1:
            return None
        rs = (((d or {}).get("initialSearch") or {}).get("result") or {}).get("realEstates") or []
        if not rs:
            break
        for r in rs:
            x = F.normalizar(r)
            x["promo"] = r.get("promotionTitle") or ""
            grupos.setdefault(f"p{r['promotionId']}" if r.get("promotionId") else x["id"], []).append(x)
        time.sleep(0.8)
    return grupos


# ── Sobre plano publicado como anuncio normal (10-dic-2026): no sale en el apartado de obra nueva de fotocasa ──
# «obra nueva» también es un trámite (declaración, licencia) o una coletilla de impuestos: esas frases se quitan antes.
NO_SOBRE_PLANO = re.compile(r"(declaraci[oó]n|licencia|proceso de registro mediante declaraci[oó]n) (de )?obra nueva|"
                            r"no se trata de (una )?obra nueva|(en caso de|si es|producto de|igic/iva y ajd en) obra nueva|"
                            r"edificio de obra nueva de 20(1|2[0-5])|obra nueva (concedida|de 20(1|2[0-5]))", re.I)
SOBRE_PLANO = re.compile(r"sobre (el )?planos?\b|pr[oó]xima (construcci[oó]n|promoci[oó]n)|se va(n)? a construir|"
                         r"(vivienda|piso|apartamento|[aá]tico|d[uú]plex|planta baja|promoci[oó]n|residencial|edificio)s?"
                         r"[^.]{0,40}(en construcci[oó]n|en fase de construcci[oó]n)|obra nueva|"
                         r"entrega[^.]{0,30}(prevista|estimada)[^.]{0,30}202[7-9]|\(entrega [a-z]+ 202[7-9]\)", re.I)
NO_ES_PISO = ("CountryHouse", "Study")


def sobre_plano(x):
    return (x["tipo"] not in NO_ES_PISO and 1 < x["precio"] <= C.OBN_PRECIO_MAX
            and bool(SOBRE_PLANO.search(NO_SOBRE_PLANO.sub(" ", x["descripcion"]))))


def anuncios_sobre_plano():
    """{clave: [anuncio, …]} de los anuncios normales de fotocasa que venden algo por construir. Un grupo por vendedor y zona."""
    grupos, repetidos = {}, set()
    for p in range(1, 45):
        d = F._props(F._get(F.BASE + "/es/comprar/viviendas/mallorca/todas-las-zonas/l" + (f"/{p}" if p > 1 else "")
                            + f"?maxPrice={C.OBN_PRECIO_MAX}&sortType=publicationDate"))
        rs = (((d or {}).get("initialSearch") or {}).get("result") or {}).get("realEstates") or []
        if not rs:
            break
        for r in rs:
            x = F.normalizar(r)
            x["promo"], x["plano"] = "", True
            huella = (x["municipio"], x["precio"], x["m2"])   # el mismo piso publicado por dos vendedores
            if not r.get("isNewConstruction") and sobre_plano(x) and huella not in repetidos:
                repetidos.add(huella)
                clave = f"s{x['anunciante']}|{x['municipio']}|{x['barrio']}" if x["anunciante"] else x["id"]
                grupos.setdefault(clave, []).append(x)
        time.sleep(0.8)
    return grupos


def elegir(g):
    """(anuncio más barato, es_protegida) si la promoción interesa; (None, False) si no."""
    con_precio = sorted((x for x in g if x["precio"] > 1), key=lambda x: x["precio"])
    prot = any(protegida(x["descripcion"]) for x in g)
    if prot:
        return (con_precio or g)[0], True
    if con_precio and con_precio[0]["precio"] <= C.OBN_PRECIO_MAX:
        return con_precio[0], False
    return None, False


def texto(x, g, prot):
    m2, n = x["m2"] or 0, len(g)
    sitio = " · ".join(s for s in (x["barrio"], x["municipio"]) if s)
    titular = "🏛️ <b>Obra nueva PROTEGIDA</b>" if prot else "🏗️ <b>Sobre plano u obra nueva</b>" if x.get("plano") else "🏗️ <b>Obra nueva</b>"
    lin = [titular + f" · {H.escape(sitio)}"
           + (f"\n{H.escape(x['promo'])}" if x["promo"] else ""),
           (f"💶 Desde <b>{eur(x['precio'])}</b> · cuota ≈ <b>{eur(cuota(x['precio']))}/mes</b>" if x["precio"] > 1
            else "💶 Precio a consultar")]
    lin.append(f"📐 {m2 or '¿?'} m² · {x['hab'] or '¿?'} hab" + (f" · {n} viviendas anunciadas" if n > 1 else ""))
    if x.get("minutos"):
        lin.append(f"🚗 {x['minutos']:.0f} min a tu trabajo" + ("" if x["minutos"] <= 30 else "  · fuera de tus 30 min"))
    if prot:
        m = PROTEGIDA.search(x["descripcion"])
        if m:
            lin.append("📝 «…" + H.escape(re.sub(r"\s+", " ", x["descripcion"][max(0, m.start() - 70): m.end() + 110])) + "…»")
        lin.append("ℹ️ Puede haber también viviendas libres en la promoción: pregunta cuáles son protegidas, su precio y los requisitos")
    elif x.get("plano"):
        m = SOBRE_PLANO.search(NO_SOBRE_PLANO.sub(" ", x["descripcion"]))
        if m:
            t = NO_SOBRE_PLANO.sub(" ", x["descripcion"])
            lin.append("📝 «…" + H.escape(re.sub(r"\s+", " ", t[max(0, m.start() - 60): m.end() + 90])) + "…»")
        lin.append("ℹ️ Anuncio normal que habla de obra nueva: pregunta si está terminado y para cuándo la entrega")
    lin.append("🧾 Suma IVA y gastos: la obra nueva no paga ITP")
    return "\n".join(lin)


# ── Boletín de las Illes Balears: promociones protegidas EN VENTA ─────────────────────────────────
VIV = re.compile(r"(viviendas?|habitatges?)[^.]{0,60}(protegid|protegit|protecci[oó]|precio limitado|preu limitat)", re.I)
VENTA = re.compile(r"\bventa\b|compraventa|\bvenda\b|compravenda|adjudicaci[oó]n? de[^.]{0,40}(viviend|habitatg)|sorteo|sorteig", re.I)
FUERA = re.compile(r"alquiler|arrendamiento|lloguer|arrendament|menorca|eivissa|ibiza|formentera|obras? de|contrato de obra|ejecuci[oó]n de las obras", re.I)


# ── Repartos de vivienda protegida del instituto balear (IBAVI) (4-dic-2026; ampliado 9-dic-2026) ──
# Interesan COMPRA y ALQUILER CON OPCIÓN A COMPRA en Palma, Calvià y Andratx.
# 9-dic: solo avisa de lo que le sirve (esos municipios y no alquiler a secas): convocatorias nuevas Y cada lista
# nueva que salga dentro de ellas (provisional, alegaciones, definitiva, adjudicatarios, recursos).
REPARTOS_URL = "https://www.caib.es/sites/informaciohabitatge/es/llistes_despera_proces_dadjudicacia/"
IBAVI = re.compile(r"ibavi|institut[o]? bale?ar (de la vivienda|de l.habitatge)", re.I)
REPARTO = re.compile(r"adjudica[^.]{0,200}(viviend|habitatg)|(viviend|habitatg)[^.]{0,200}adjudica", re.I)
OBRAS = re.compile(r"\bobras?\b|\bobres\b|contrato|contracte|licitaci|servicios? de|serveis? de|menorca|eivissa|ibiza|formentera", re.I)
MUNICIPIOS_IBAVI = re.compile(r"palma|calvi[àa]|andratx", re.I)
AVISO_REPARTO = ("ℹ️ Mira en las bases hasta qué fecha de inscripción admite y si el plazo de alegaciones sigue abierto. "
                 "Las listas van por DNI (Cmd+F)")


def es_reparto(org, titulo):
    return bool(IBAVI.search(f"{org} {titulo}") and REPARTO.search(titulo) and not OBRAS.search(titulo))


def regimen(texto):
    """'opción a compra', 'compra', 'alquiler' o None si el texto no lo dice."""
    if re.search(r"opci[oó]n? (a|de) compra", texto, re.I):
        return "alquiler con opción a compra"
    if re.search(r"compraventa|compravenda|\bventa\b|\bvenda\b|en propiedad", texto, re.I):
        return "compra"
    if re.search(r"arrendamiento|arrendament|alquiler|lloguer", texto, re.I):
        return "alquiler"
    return None


def interesa(texto):
    """Palma, Calvià o Andratx y que no sea alquiler a secas (si no se sabe el régimen, se avisa por si acaso)."""
    return bool(MUNICIPIOS_IBAVI.search(texto)) and regimen(texto) != "alquiler"


def _celda(c):
    """Lo que hay en una casilla: el texto, o el enlace del PDF si es un icono."""
    enlace = re.search(r'href="([^"]+)"', c)
    return ("PDF " + H.unescape(enlace.group(1))) if enlace else re.sub(r"\s+", " ", H.unescape(S._txt(c))).strip()


def repartos_web():
    """{nombre: {"url": enlace del trámite, "fases": {columna: contenido}}} de la tabla «procesos de adjudicación en curso»."""
    out, cabecera = {}, []
    for fila in re.findall(r"<tr[\s\S]*?</tr>", S._get(REPARTOS_URL) or ""):
        celdas = re.findall(r"<t[dh][^>]*>([\s\S]*?)</t[dh]>", fila)
        if celdas and S._txt(celdas[0]) == "Convocatoria":
            cabecera = [S._txt(c) for c in celdas]
            continue
        enlace = celdas and re.search(r'href="([^"]*/tramite/\d+[^"]*)"', celdas[0])
        if enlace:
            nombre = re.sub(r"\s+", " ", H.unescape(S._txt(celdas[0]))).strip()
            fases = {}
            for i, c in enumerate(celdas[1:], 1):
                v = _celda(c)
                if v:
                    fases[cabecera[i] if i < len(cabecera) else f"columna {i}"] = v
            out[nombre] = {"url": H.unescape(enlace.group(1)).replace(" ", "%20"), "fases": fases}
    return out


def texto_tramite(url):
    """Título y objeto de la ficha del trámite (dice el municipio y si es alquiler, opción a compra o venta)."""
    t = S._txt(re.sub(r"<(script|style)[\s\S]*?</\1>", " ", S._get(url) or ""))
    i = t.find("Convocatoria")
    return t[i:i + 350] if i >= 0 else t[:350]   # más largo coge «Palma» de la dirección de las oficinas


def avisar_repartos(estado, bot, prueba, marcar):
    actuales = repartos_web()
    if not actuales:
        print("repartos: no he podido leer la tabla de la web del instituto balear")
        return 0
    vistos = estado.get("ibavi_repartos")
    fases_antes = estado.get("ibavi_fases")
    enviados = 0
    for n, d in actuales.items():
        nuevo = vistos is not None and n not in vistos                  # la primera vez solo se apuntan
        antes = (fases_antes or {}).get(n)
        cambios = [c for c, v in d["fases"].items() if antes is not None and antes.get(c) != v]
        if not nuevo and not cambios:
            continue
        ficha = texto_tramite(d["url"])
        if not interesa(f"{n} {ficha}"):
            print(f"repartos: «{n}» no interesa ({regimen(ficha) or 'régimen no consta'}), no se avisa")
            continue
        reg = regimen(ficha) or "régimen no consta en la ficha"
        if nuevo:
            txt = f"🎟️ <b>Nuevo reparto de vivienda protegida</b>\n{H.escape(n)} · {reg}\n{AVISO_REPARTO}"
            url, boton = d["url"], "Ver convocatoria"
        else:
            txt = (f"🔔 <b>Novedad en el reparto {H.escape(n)}</b> ({reg})\nHa salido: " +
                   ", ".join(f"«{H.escape(c)}»" + ("" if d["fases"][c].startswith("PDF") else f" ({H.escape(d['fases'][c])})") for c in cambios) +
                   "\nℹ️ Búscate en la lista (Cmd+F) y mira si hay plazo para alegar")
            url, boton = REPARTOS_URL, "Ver listas"
        print(txt + "\n" + url + "\n")
        enviados += 1
        if not prueba:
            bot.anuncio(txt, url, boton=boton)
    if marcar:
        estado["ibavi_repartos"] = sorted(set(vistos or []) | set(actuales))
        estado["ibavi_fases"] = {n: dict(d["fases"]) for n, d in actuales.items()}
    print(f"repartos: {len(actuales)} en la web, {enviados} avisos")
    return enviados


def boib(estado):
    h = S._get(S.BOIB)
    numeros = sorted({int(n) for n in re.findall(r"/eboibfront/es/\d{4}/(\d{5})/", h or "")})
    ultimo = estado.get("obn_boib") or (numeros[0] - 1 if numeros else 0)
    out = []
    for n in [x for x in numeros if x > ultimo]:
        anio = re.search(rf"/eboibfront/es/(\d{{4}})/{n}/", h).group(1)
        indice = S._get(f"{S.BOIB}/{anio}/{n}/") or ""
        for sec in dict.fromkeys(re.findall(rf'href="(/eboibfront/es/{anio}/{n}/seccion-[^"]+)"', indice)):
            for caja in (S._get("https://www.caib.es" + sec) or "").split('<div class="caja">')[1:]:
                org = S._txt((re.search(r'class="organisme">(.*?)</h3>', caja, re.S) or [None, ""])[1])
                for p, resto in re.findall(r"<li>\s*<p>(.*?)</p>(.*?)</ul>", caja, re.S):
                    t = S._txt(p)
                    reparto = es_reparto(org, t)
                    if reparto or (VIV.search(t) and VENTA.search(t) and not FUERA.search(f"{org} {t}")):
                        u = re.search(r'href="(https://www\.caib\.es/eboibfront/es/[^"]+?)"', resto)
                        out.append((org, t, u.group(1) if u else f"{S.BOIB}/{anio}/{n}/", reparto))
            time.sleep(0.4)
        estado["obn_boib"] = n
    return out


def modo_obra_nueva(estado, bot, prueba=False):
    vistos = estado.setdefault("obn_vistos", {})   # promoción → precio más bajo avisado
    marcar = bool(bot.subs) and not prueba
    grupos, enviados = promociones(), 0
    if grupos is None:
        print("obra nueva: fotocasa no responde")
        grupos = {}
    grupos.update(anuncios_sobre_plano())
    for clave, g in grupos.items():
        x, prot = elegir(g)
        if not x or (clave in vistos and not 1 < x["precio"] < vistos[clave] * 0.97):  # se repite solo si baja de precio
            continue
        if x["lat"] and x["lon"]:
            x["minutos"] = minutos_coche((x["lat"], x["lon"]), ORIGEN)
            time.sleep(1)
        txt = texto(x, g, prot) + ("\n📉 Ha bajado de precio" if clave in vistos else "")
        print("OBRA NUEVA\n" + txt + "\n" + x["url"] + "\n")
        enviados += 1
        if not prueba:
            bot.anuncio(txt, x["url"], x["fotos"][0] if x["fotos"] else None)
            time.sleep(0.5)
        if marcar:
            vistos[clave] = x["precio"]
    ultimo = estado.get("obn_boib")
    for org, t, url, reparto in boib(estado):
        if reparto and not interesa(t):   # 9-dic: repartos solo de Palma, Calvià o Andratx y no de alquiler a secas
            print(f"boletín: reparto que no interesa: {t[:120]}")
            continue
        titular = "🎟️ <b>Reparto de vivienda protegida en el boletín balear</b>" if reparto else "🏛️ <b>Vivienda protegida en el boletín balear</b>"
        txt = f"{titular}\n{H.escape(org.title())}\n{H.escape(t[:600])}" + (f"\n{AVISO_REPARTO}" if reparto else "")
        print(txt + "\n" + url + "\n")
        enviados += 1
        if not prueba:
            bot.anuncio(txt, url, boton="Ver en el boletín")
    if not marcar:
        estado["obn_boib"] = ultimo
    enviados += avisar_repartos(estado, bot, prueba, marcar)
    print(f"obra nueva: {len(grupos)} promociones, {enviados} avisos")
    return enviados
