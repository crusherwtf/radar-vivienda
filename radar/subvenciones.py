"""Radar de subvenciones: ayudas públicas a las que puede optar una autónoma de Palma (apps, software, IA, web, 3D, vídeo, contenidos digitales, digitalización).

Fuente: API pública de la BDNS (Base de Datos Nacional de Subvenciones, infosubvenciones.es), sin clave.
  · Listado:  GET /bdnstrans/api/convocatorias/busqueda?page&pageSize&order=fechaRecepcion&direccion=desc&fechaDesde&fechaHasta
  · Detalle:  GET /bdnstrans/api/convocatorias?numConv=NNNNNN   (beneficiarios, sectores, regiones, plazos, presupuesto, bases)
El listado se filtra aquí (la API no filtra bien por región: muchas convocatorias no la traen etiquetada) en
cuatro pasos: geografía (listado) → detalle → beneficiarios, regiones y tema → plazo.

  python -m radar.main subvenciones             → novedades desde la última vez (GitHub, 2 veces al día)
  python -m radar.main subvenciones prueba      → sin Telegram ni guardar estado; SUBVENCIONES_DESDE=2026-09-01 para otra ventana

Funciona hasta SUB_HASTA (31-dic-2027). Sin suscriptores (o sin token) no marca nada como visto, así el primero que
escriba /start recibe todo lo que siga abierto desde SUB_DESDE.
"""
import datetime as dt
import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from . import config as C

API = "https://www.infosubvenciones.es/bdnstrans/api"
FICHA = "https://www.infosubvenciones.es/bdnstrans/GE/es/convocatorias/{}"


def vigente(hoy=None):
    return (hoy or dt.date.today()) <= dt.date.fromisoformat(C.SUB_HASTA)


def norm(s):
    """Minúsculas y sin tildes, para comparar."""
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _get(ruta, params=None, intentos=4):
    """JSON de la API con reintentos (5xx, 429, tiempos agotados). None si no responde."""
    url = API + ruta + ("?" + urllib.parse.urlencode(params) if params else "")
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "radar-subvenciones/1.0", "Accept": "application/json"})
            return json.load(urllib.request.urlopen(req, timeout=90))
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504):
                print(f"subvenciones: HTTP {e.code} en {ruta}")
                return None
        except Exception as e:  # noqa: BLE001  (tiempo agotado, corte de conexión, JSON a medias…)
            print(f"subvenciones: {type(e).__name__} en {ruta}")
        time.sleep(4 * (i + 1))
    return None


def _fecha(s):
    try:
        return dt.date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def _dmy(d):
    return d.strftime("%d/%m/%Y")


# ── 1. Listado ─────────────────────────────────────────────────────────────
def listar(desde, hasta):
    """Todas las convocatorias recibidas entre dos fechas (páginas de 500). (lista, completo)."""
    out, pag = [], 0
    while pag < C.SUB_MAX_PAGINAS:
        r = _get("/convocatorias/busqueda", {"page": pag, "pageSize": 500, "order": "fechaRecepcion", "direccion": "desc",
                                              "fechaDesde": _dmy(desde), "fechaHasta": _dmy(hasta)})
        if r is None:
            return out, False
        out += r.get("content") or []
        if r.get("last") or not r.get("content"):
            return out, True
        pag += 1
        time.sleep(C.SUB_PAUSA)
    return out, False


def geografia(x):
    """None si el órgano concedente vale (estatal, Govern balear, Palma, Consell de Mallorca…); si no, el motivo."""
    n1 = (x.get("nivel1") or "").upper()
    texto = norm(f"{x.get('nivel2') or ''} {x.get('nivel3') or ''}")
    if re.search(C.SUB_ORGANOS_FUERA, texto):
        return "Menorca/Ibiza/Formentera"
    if n1 in ("ESTADO", "ESTATAL"):
        return None
    if n1 == "AUTONOMICA":
        return None if re.search(r"balears|baleares", norm(x.get("nivel2"))) else "otra comunidad"
    # LOCAL u OTROS: solo Palma, el Consell o un ente de toda Mallorca
    return None if re.search(C.SUB_ORGANOS_MALLORCA, texto) else "entidad local fuera de Palma/Mallorca"


# ── 2. Detalle ─────────────────────────────────────────────────────────────
def beneficiarios(d, titulo):
    """None si puede pedirla una autónoma; si no, el motivo. Devuelve también el texto corto para el mensaje."""
    tipos = [norm(b.get("descripcion")) for b in d.get("tiposBeneficiarios") or []]
    if tipos and not any(t.startswith(C.SUB_BENEF_OK[0]) for t in tipos) and not any(t.startswith(C.SUB_BENEF_OK[1]) for t in tipos):
        return "solo " + ", ".join(t.lower() for t in tipos)
    if (not tipos or all(t.startswith(C.SUB_BENEF_OK[1]) for t in tipos)) and re.search(C.SUB_SOLO_ENTIDADES, norm(titulo)):
        return "la BDNS no dice quién y el título apunta a entidades"
    return None


def beneficiarios_texto(d):
    t = [b.get("descripcion", "").capitalize() for b in d.get("tiposBeneficiarios") or []]
    t = [re.sub(r"^Pyme y personas físicas que desarrollan actividad económica$", "PYME y personas físicas con actividad económica (autónomos)", x) for x in t]
    return "; ".join(t) if t else "no consta"


def regiones_ok(d):
    """False si el detalle lista regiones y ninguna incluye Mallorca."""
    cods = []
    for r in d.get("regiones") or []:
        m = re.match(r"\s*([A-Z]{2,4}\d*)\b", r.get("descripcion") or "")
        if m:
            cods.append(m.group(1))
    return not cods or any(c in C.SUB_REGIONES_OK for c in cods)


def tema(titulo, d):
    """(puntos, etiquetas, motivo_de_descarte). Se puntúa el texto del título y los datos del detalle."""
    t_titulo = norm(titulo)
    sectores = d.get("sectores") or []
    if len(sectores) >= 6:  # «todos los sectores» (líneas ICO…): no dice nada del tema
        sectores = []
    extra = " ".join([norm(d.get("descripcionFinalidad")), " ".join(norm(s.get("descripcion")) for s in sectores),
                      " ".join(norm(s.get("descripcion")) for s in d.get("objetivos") or []),
                      " ".join(norm(s.get("descripcion")) for s in d.get("sectoresProductos") or [])])
    puntos, etiquetas, fuerte_titulo, nucleo_titulo = 0, [], False, False
    for etiqueta, rx, peso in C.SUB_CLAVES:
        en_titulo = re.search(rx, t_titulo)
        if en_titulo or re.search(rx, extra):
            puntos += peso
            etiquetas.append(etiqueta)
            if en_titulo and peso >= 2:
                fuerte_titulo = True
                nucleo_titulo = nucleo_titulo or etiqueta in C.SUB_NUCLEO
    if re.search(C.SUB_EXCLUIR_DURO, t_titulo + " " + extra):
        return puntos, etiquetas, "sector ajeno"
    if re.search(C.SUB_EXCLUIR, t_titulo) and not nucleo_titulo:
        return puntos, etiquetas, "sector ajeno"
    if puntos < C.SUB_UMBRAL and not fuerte_titulo:
        return puntos, etiquetas, "no encaja con lo tuyo"
    return puntos, etiquetas, None


def plazo(d, hoy):
    """(estado, inicio, fin): estado = 'vencido' | 'abierto' | 'futuro' | 'sin-fechas'."""
    ini, fin = _fecha(d.get("fechaInicioSolicitud")), _fecha(d.get("fechaFinSolicitud"))
    if fin and fin < hoy:
        return "vencido", ini, fin
    if ini and ini > hoy:
        return "futuro", ini, fin
    if ini or fin:
        return "abierto", ini, fin
    return "sin-fechas", None, None


def eur(v):
    try:
        return f"{float(v):,.0f} €".replace(",", ".")
    except (TypeError, ValueError):
        return None


def evaluar(x, d, hoy):
    """Aplica los filtros del detalle. Devuelve (ficha|None, motivo)."""
    titulo = d.get("descripcion") or x.get("descripcion") or ""
    if not regiones_ok(d):
        return None, "región"
    m = beneficiarios(d, titulo)
    if m:
        return None, "beneficiario"
    puntos, etiquetas, m = tema(titulo, d)
    if m:
        return None, "tema"
    estado, ini, fin = plazo(d, hoy)
    if estado == "vencido":
        return None, "plazo"
    return {"num": x["numeroConvocatoria"], "titulo": titulo, "n1": x.get("nivel1"), "n2": x.get("nivel2"), "n3": x.get("nivel3"),
            "estado": estado, "ini": ini, "fin": fin, "presupuesto": d.get("presupuestoTotal"),
            "benef": beneficiarios_texto(d), "porque": etiquetas, "puntos": puntos, "bases": d.get("urlBasesReguladoras"),
            "sede": d.get("sedeElectronica"), "tipo": d.get("tipoConvocatoria"), "doc": d.get("documentos") or []}, None


# ── 3. Mensajes ────────────────────────────────────────────────────────────
NIVEL = {"ESTADO": "Estatal", "ESTATAL": "Estatal", "AUTONOMICA": "Autonómica (Illes Balears)", "LOCAL": "Local", "OTROS": "Otros"}


def _dias(fin, hoy):
    d = (fin - hoy).days
    return "termina hoy" if d == 0 else f"queda {d} día" if d == 1 else f"quedan {d} días"


def linea_plazo(f, hoy):
    if f["estado"] == "sin-fechas":
        return "⏰ Plazo: ver bases"
    if f["estado"] == "futuro":
        s = f"⏳ <b>Aún no abre</b>: solicitudes desde el <b>{_dmy(f['ini'])}</b>"
        return s + (f" hasta el {_dmy(f['fin'])}" if f["fin"] else "")
    if f["fin"]:
        return (f"⏰ Plazo abierto" + (f" desde el {_dmy(f['ini'])}" if f["ini"] else "") +
                f" hasta el <b>{_dmy(f['fin'])}</b> ({_dias(f['fin'], hoy)})")
    return f"⏰ Plazo abierto desde el {_dmy(f['ini'])} (sin fecha de fin: ver bases)"


def texto(f, hoy=None):
    hoy = hoy or dt.date.today()
    org = esc(f["n3"] or f["n2"] or "")
    niv = NIVEL.get((f["n1"] or "").upper(), f["n1"] or "")
    if (f["n1"] or "").upper() == "LOCAL" and f["n2"]:
        niv = f"Local ({esc(f['n2'].title())})"
    lin = [f"💶 <b>{esc(f['titulo'][:380])}</b>",
           f"🏛️ {org} · {esc(niv)}",
           linea_plazo(f, hoy)]
    p = eur(f["presupuesto"])
    if p and float(f["presupuesto"]) > 0:
        lin.append(f"💰 Presupuesto total: {p}")
    lin.append(f"👤 Beneficiarios: {esc(f['benef'][:200])}")
    lin.append("🎯 Por qué encaja: " + esc(", ".join(f["porque"][:6])))
    bases = re.search(r"https?://[^\s\"'<>]+", f.get("bases") or "")  # a veces viene con basura (file:///, varias URL)
    if bases:
        lin.append(f'📄 <a href="{esc(bases.group(0))}">Bases reguladoras</a>')
    lin.append(f"🔢 BDNS {f['num']}")
    return "\n".join(lin)


def texto_recordatorio(num, a, hoy):
    fin = _fecha(a["fin"])
    return (f"⏰ <b>Recordatorio: {_dias(fin, hoy)} para solicitar</b> (cierra el {_dmy(fin)})\n"
            f"💶 {esc(a['titulo'][:300])}\n🔢 BDNS {num}")


# ── 4. Modo ────────────────────────────────────────────────────────────────
def modo_subvenciones(estado, bot, prueba=False, hoy=None):
    hoy = hoy or dt.date.today()
    if not vigente(hoy):
        print(f"subvenciones: el radar terminó el {C.SUB_HASTA}; no hago nada")
        return
    if not prueba and not bot.token:
        print("subvenciones: falta TELEGRAM_TOKEN_SUBVENCIONES; no hago nada")
        return
    marcar = bool(bot.subs) and not prueba
    if not prueba and not bot.subs:
        print("subvenciones: nadie ha escrito /start todavía; no marco nada como visto")
    sub = estado.setdefault("subvenciones", {})
    vistas = sub.setdefault("vistas", {})       # num → fecha en que se evaluó (descartada o avisada)
    avisadas = sub.setdefault("avisadas", {})   # num → {titulo, fin, rec, f}
    base = _fecha(os.environ.get("SUBVENCIONES_DESDE")) or _fecha(C.SUB_DESDE)
    desde = base
    if sub.get("ultima") and not os.environ.get("SUBVENCIONES_DESDE"):
        desde = max(base, _fecha(sub["ultima"]) - dt.timedelta(days=C.SUB_SOLAPE_DIAS))
    cont = {"listadas": 0, "geografia": 0, "ya_vistas": 0, "detalle": 0, "sin_detalle": 0, "region": 0, "beneficiario": 0,
            "tema": 0, "plazo": 0}
    lista, completo = listar(desde, hoy)
    cont["listadas"] = len(lista)
    if not completo:
        print("subvenciones: el listado no se pudo leer entero; sigo con lo que hay y no avanzo la fecha")
    candidatas = []
    for x in lista:
        num = x["numeroConvocatoria"]
        if geografia(x):
            cont["geografia"] += 1
        elif num in vistas:
            cont["ya_vistas"] += 1
        else:
            candidatas.append(x)
    fichas, evaluadas = [], []
    for x in candidatas:
        d = _get("/convocatorias", {"numConv": x["numeroConvocatoria"]})
        time.sleep(C.SUB_PAUSA)
        if not d:
            cont["sin_detalle"] += 1   # no se marca: se reintenta en la próxima pasada
            continue
        cont["detalle"] += 1
        f, motivo = evaluar(x, d, hoy)
        evaluadas.append(x["numeroConvocatoria"])
        if f:
            fichas.append(f)
        else:
            cont[{"región": "region"}.get(motivo, motivo)] += 1
    fichas.sort(key=lambda f: (f["estado"] != "abierto", f["fin"] or dt.date.max))
    enviados = 0
    for f in fichas:
        t = texto(f, hoy)
        print("SUBVENCIÓN\n" + t + "\n" + FICHA.format(f["num"]) + "\n")
        if marcar:
            bot.anuncio(t, FICHA.format(f["num"]), None, "Ver en la BDNS")
            time.sleep(0.6)
        enviados += 1
        if marcar:
            avisadas[f["num"]] = {"titulo": f["titulo"][:300], "fin": f["fin"].isoformat() if f["fin"] else "", "rec": False,
                                  "f": hoy.isoformat()}
    if marcar:
        for num in evaluadas:
            vistas[num] = hoy.isoformat()
    # recordatorios: avisadas con el plazo a punto de acabar
    recordados = 0
    for num, a in list(avisadas.items()):
        fin = _fecha(a.get("fin"))
        if not fin or a.get("rec") or not (0 <= (fin - hoy).days <= C.SUB_AVISO_DIAS):
            continue
        t = texto_recordatorio(num, a, hoy)
        print("RECORDATORIO\n" + t + "\n")
        recordados += 1
        if marcar:
            bot.anuncio(t, FICHA.format(num), None, "Ver en la BDNS")
            a["rec"] = True
            time.sleep(0.6)
    if marcar:
        if completo:
            sub["ultima"] = hoy.isoformat()
        # limpieza: lo evaluado hace más de 120 días y los plazos ya cerrados hace más de un mes
        lim = (hoy - dt.timedelta(days=120)).isoformat()
        for k in [k for k, v in vistas.items() if v < lim]:
            del vistas[k]
        for k in [k for k, a in avisadas.items() if (_fecha(a.get("fin")) or _fecha(a.get("f")) or hoy) < hoy - dt.timedelta(days=30)]:
            del avisadas[k]
    print(f"subvenciones: desde {desde}: {cont['listadas']} listadas · fuera por geografía {cont['geografia']} · ya vistas "
          f"{cont['ya_vistas']} · con detalle {cont['detalle']} (sin detalle {cont['sin_detalle']}) · descartadas: región "
          f"{cont['region']}, beneficiario {cont['beneficiario']}, tema {cont['tema']}, plazo {cont['plazo']} · "
          f"{enviados} avisos, {recordados} recordatorios")
    return fichas
