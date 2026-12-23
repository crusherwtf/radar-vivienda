"""Subastas de viviendas de la Seguridad Social en Mallorca (16-dic-2026; A Coruña se quitó el mismo día: al usuario no le interesa). NO salen en el Portal de Subastas:
  1. Bienes embargados: buscador propio de la Tesorería (w6.seg-social.es/subastas). Pide entrar por la portada (cookie de
     sesión), así que sus enlaces no valen sueltos: el aviso enlaza a la portada y lleva dentro los datos de la ficha.
  2. Inmuebles propios de la Tesorería: anuncios en la sección V-B del boletín estatal.
Se puja en la Dirección Provincial: sobre cerrado (depósito del 25 %) o de viva voz en el acto (30 %)."""
import datetime as dt
import html as H
import http.cookiejar
import json
import re
import time
import unicodedata
import urllib.error
import urllib.request

from . import subastas as S
from .main import eur

WEB = "https://w6.seg-social.es/subastas/"
CTRL = WEB + "SubaSeControladorInter"
PROVINCIAS = [("Illes Balears", 7, 15)]   # nombre, provincia, comunidad (códigos de la web)
VOZ_MINIMA = 0.75   # las posturas de viva voz empiezan por encima del 75 % del tipo

SI = re.compile(r"vivienda|\bpiso\b|\bcasa\b|chalet|apartamento|d[uú]plex|[aá]tico|unifamiliar", re.I)
NO = re.compile(r"\blocal\b|garaje|aparcamiento|trastero|\bnave\b|almac[eé]n|oficina|solar\b|parcela|terreno|s[oó]tano", re.I)


def _plano(s):
    return unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode().lower()


MALLORCA = {_plano(m) for m in S.MUNIS_MALLORCA} | {"palma de mallorca"}


def _num(s):
    m = re.search(r"([\d.]+,\d{2})", s or "")
    return float(m.group(1).replace(".", "").replace(",", ".")) if m else 0.0


def filas(html):
    """[{id, via, localidad, tasacion, cargas, tipo, fecha}] de la tabla de resultados."""
    out = []
    for tr in re.findall(r"<tr[\s\S]*?</tr>", html or ""):
        m = re.search(r"EMB_ID=(\d+)[^>]*>([\s\S]*?)</a>", tr)
        c = [S._txt(x) for x in re.findall(r"<td[^>]*>([\s\S]*?)</td>", tr)]
        if not m or len(c) < 7:
            continue
        via, loc = re.match(r"(.*?)\s*(?:\(\s*(.*?)\s*\))?$", S._txt(m.group(2))).groups()
        out.append({"id": m.group(1), "via": via, "localidad": loc or "", "tasacion": _num(c[2]), "cargas": _num(c[3]),
                    "tipo": _num(c[5]), "fecha": c[6]})
    return out


def ficha(html):
    t = S._txt(re.sub(r"<(script|style)[\s\S]*?</\1>", " ", html or ""))
    m = re.search(r"Descripción General del Bien:\s*(.*?)\s*Descripción Detallada:\s*(.*?)\s*(?:Subasta Fecha:|Copyright|$)", t)
    return (m.group(1), m.group(2)) if m else ("", "")


def es_vivienda(general, detalle):
    if SI.search(general):
        return True
    return not NO.search(general) and bool(SI.search(detalle[:400]))


def parte(detalle):
    """Texto si NO se vende la propiedad entera (un porcentaje, media casa, usufructo…); None si es entera o no consta."""
    d = re.sub(r"\s+", " ", detalle)
    m = re.search(r"(?<![\d,.])(\d{1,2}(?:,\d+)?) ?% ?(?:\([^)]*\) ?)?(?:DEL?|EN)? ?(?:PLENO DOMINIO|LA PROPIEDAD|USUFRUCTO|NUDA)", d, re.I)
    if m:
        return f"se vende solo el {m.group(1)} % de la propiedad"
    m = re.search(r"mitad indivisa|nuda propiedad|(?:una )?(?:tercera|cuarta|quinta|sexta) parte indivisa", d, re.I)
    return f"parece que no se vende la propiedad entera («{m.group(0).lower()}»)" if m else None


def interesa(x):
    return _plano(x["localidad"]) in MALLORCA


def pasada(x):
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", x["fecha"])
    return bool(m) and dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))) < dt.date.today()


def texto(x, provincia, general, detalle, veces=1):
    rc = re.search(r"CATA\S*\s*TRAL\D{0,12}([0-9A-Z]{14}\d{4}[A-Z]{2})", detalle, re.I)
    m2 = re.search(r"(\d+(?:,\d+)?) ?(?:M2|METROS CUADRADOS)", detalle, re.I)
    lin = [f"🏦 <b>Subasta de la Seguridad Social</b> · <b>{H.escape(x['localidad'].title())}</b>",
           f"📍 {H.escape(x['via'])}\n🏠 {H.escape(general[:140])}",
           f"💶 Precio de salida <b>{eur(x['tipo'])}</b> · tasación {eur(x['tasacion'])}",
           f"🔨 De viva voz desde ≈{eur(x['tipo'] * VOZ_MINIMA)} (75 %) · depósito {eur(x['tipo'] * 0.25)} en sobre o {eur(x['tipo'] * 0.3)} en el acto"]
    p = parte(detalle)
    if p:
        lin.append(f"🚨 <b>OJO: {p}</b>. Compartirías la casa con otros dueños")
    if veces > 1:
        lin.append(f"🧩 El mismo inmueble sale {veces} veces: puede que cada una sea una parte. Si fuera así, entre todas: "
                   f"salida <b>{eur(x['tipo'] * veces)}</b>" + (f" + cargas {eur(x['cargas'] * veces)}" if x["cargas"] else "")
                   + ". Ganar solo una te deja con media casa")
    if x["cargas"]:
        lin.append(f"⚠️ Cargas que seguirían: <b>{eur(x['cargas'])}</b>, aparte de lo que pujes")
    if m2:
        lin.append(f"📐 Primera superficie que cita la ficha: {m2.group(0).lower()}")
    lin.append(f"⏰ Subasta <b>presencial</b> el <b>{x['fecha']}</b>; los sobres, hasta el día hábil anterior")
    if rc:
        lin.append(f"🗺️ Catastro: {rc.group(1)}")
    lin.append(f"👉 En la web: Finca Urbana → Continuar → {provincia}. Mira ahí cargas, ocupantes y a dónde llevar el sobre")
    return "\n".join(lin)


def embargados():
    """[(provincia, fila, general, detalle)]; lanza una excepción si la web no responde como se espera."""
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def get(q=""):
        time.sleep(0.5)
        return op.open(CTRL + q, timeout=40).read().decode("latin-1")
    get()
    if "selección de localidades" not in S._txt(get("?opcion=10&EMB_TIPOBIEN=0102&ok=Continuar")):
        raise RuntimeError("la web de la Seguridad Social ha cambiado")
    out = []
    for nombre, prov, com in PROVINCIAS:
        h, vistos = get(f"?opcion=8&provincia={prov}&autonoma={com}&tipoOperacion=1"), 0
        fs = filas(h)
        total = re.search(r"de un total de (\d+)", S._txt(h))
        if total and int(total.group(1)) > len(fs):
            print(f"⚠️ Seguridad Social, {nombre}: leo {len(fs)} de {total.group(1)}")
        for x in fs:
            general, detalle = ficha(get(f"?opcion=13&EMB_ID={x['id']}&opcion2=1&tipoOperacion=1"))
            vistos += 1
            out.append((nombre, x, general, detalle))
        print(f"Seguridad Social, {nombre}: {vistos} fincas urbanas")
    return out


def _lista(x):
    return x if isinstance(x, list) else [] if x is None else [x]


def anuncios_boe(sumario):
    """[(titulo, url)] de subastas de la Tesorería en Illes Balears dentro de un sumario del boletín estatal."""
    out = []
    for dia in _lista(((sumario.get("data") or {}).get("sumario") or {}).get("diario")):
        for sec in _lista(dia.get("seccion")):
            for dep in _lista(sec.get("departamento")):
                for e in _lista(dep.get("epigrafe")) + [dep]:
                    for it in _lista(e.get("item")):
                        t = it.get("titulo") or ""
                        if re.search(r"Tesorer[ií]a General de la Seguridad Social", t) and re.search(r"subasta", t, re.I) \
                                and re.search(r"Balears|Baleares", t):
                            out.append((t, it.get("url_html") or f"https://www.boe.es/diario_boe/txt.php?id={it.get('identificador')}"))
    return out


def propios(estado):
    """Inmuebles de la propia Tesorería anunciados en el boletín estatal desde la última pasada (como mucho, 15 días atrás)."""
    hoy = dt.date.today()
    desde = max(dt.date.fromisoformat(estado.get("ss_boe") or (hoy - dt.timedelta(days=15)).isoformat()), hoy - dt.timedelta(days=15))
    out, d = [], desde + dt.timedelta(days=1)
    while d <= hoy:
        req = urllib.request.Request(f"https://www.boe.es/datosabiertos/api/boe/sumario/{d:%Y%m%d}", headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                for t, url in anuncios_boe(json.load(r)):
                    cuerpo = S._txt(S._get(url))
                    cuerpo = cuerpo[cuerpo.find("TEXTO") + 5:] if "TEXTO" in cuerpo else cuerpo
                    if SI.search(cuerpo[:1500]):
                        out.append((t, url, cuerpo[:700]))
                    else:
                        print("Seguridad Social, boletín: no es vivienda:", t[:120])
            estado["ss_boe"] = d.isoformat()
        except urllib.error.HTTPError as e:
            if e.code != 404:   # 404 = ese día no hay boletín (o aún no ha salido: hoy se vuelve a mirar)
                raise
        d += dt.timedelta(days=1)
    return out


def modo(estado, bot, prueba=False):
    vistos, enviados = estado.setdefault("ss_vistas", {}), 0
    marcar = bool(bot.subs) and not prueba
    grupos = {}
    for nombre, x, general, detalle in embargados():
        if pasada(x) or not interesa(x) or not es_vivienda(general, detalle):
            print("Seguridad Social descartada:", nombre, x["via"], x["localidad"], x["tipo"], "|", general[:50])
            continue
        grupos.setdefault(f"{nombre}|{x['localidad']}|{x['tipo']}|{x['tasacion']}|{x['fecha']}", []).append((nombre, x, general, detalle))
    for clave, g in grupos.items():
        if clave in vistos:
            continue
        nombre, x, general, detalle = g[0]
        txt = texto(x, nombre, general, detalle, len(g))
        print("SEGURIDAD SOCIAL\n" + txt + "\n")
        enviados += 1
        if not prueba:
            bot.anuncio(txt, WEB, boton="Abrir la web oficial")
            time.sleep(0.5)
        if marcar:
            vistos[clave] = dt.date.today().isoformat()
    ultimo = estado.get("ss_boe")
    for t, url, cuerpo in propios(estado):
        txt = f"🏦 <b>La Seguridad Social vende una vivienda suya</b>\n{H.escape(t[:300])}\n📝 {H.escape(cuerpo)}…"
        print(txt + "\n" + url + "\n")
        enviados += 1
        if not prueba:
            bot.anuncio(txt, url, boton="Ver el anuncio")
    if not marcar:
        estado["ss_boe"] = ultimo
    limite = (dt.date.today() - dt.timedelta(days=300)).isoformat()
    for k in [k for k, v in vistos.items() if v < limite]:
        del vistos[k]
    print(f"Seguridad Social: {enviados} avisos")
    return enviados
