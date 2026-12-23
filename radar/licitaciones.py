"""Radar de licitaciones: contratos públicos de Mallorca y del Govern balear que se pueden hacer con IA
(webs, apps, software, IA, diseño, vídeo, comunicación, traducción, formación, estudios…).

Fuente: datos abiertos de la Plataforma de Contratación del Sector Público (sindicación 643), donde publican
los ayuntamientos de Mallorca, el Consell, el Govern (CAIB) y sus entes. Se avisa de las que están en plazo
(estado PUB con fecha límite futura) y de los anuncios previos (PRE).

  python -m radar.main licitaciones                  → novedades desde la última vez (GitHub, cada 3 h)
  python -m radar.main licitaciones-historico DIR    → carga los .zip mensuales de DIR y avisa de las que siguen en plazo
"""
import datetime as dt
import glob
import io
import re
import ssl
import time
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

FEED = "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/licitacionesPerfilesContratanteCompleto3.atom"
# Plataformas autonómicas agregadas (Catalunya, Madrid, Andalucía, Euskadi, Galicia…), sin contratos menores
FEED_AGREGADAS = "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_1044/PlataformasAgregadasSinMenores.atom"
FEEDS = {"estado": FEED, "agregadas": FEED_AGREGADAS}
NS = {
    "a": "http://www.w3.org/2005/Atom",
    "cbc": "urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2",
    "ext": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2",
    "cbcx": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonBasicComponents-2",
}

# ── Qué cuenta como «se puede hacer con IA» ────────────────────────────────
# Prefijos CPV (códigos oficiales del tipo de contrato)
CPV_SI = (
    "72",        # servicios TI: desarrollo de software, webs, apps, consultoría, datos, mantenimiento informático
    "48",        # paquetes de software y sistemas de información
    "7934",      # publicidad y marketing
    "79416",     # relaciones públicas
    "79822500",  # diseño gráfico
    "79530", "79540",  # traducción e interpretación
    "79310", "79311", "79320", "79330",  # estudios de mercado, encuestas, sondeos, estadística
    "7941",      # consultoría empresarial y de gestión (planes, estrategias)
    "79342",     # marketing
    "92111", "92112", "92221", "92225",  # producción de vídeo, cine, radio
    "80500", "80530", "80420",  # formación, e-learning
    "79131",     # documentación
    "79995",     # gestión de bibliotecas/archivos (digitalización)
    "79999100",  # escaneo de documentos
)
CLAVES_SI = re.compile(
    r"p[aá]gina web|sitio web|\bweb\b|portal|\bapps?\b|aplicaci[oó]n (m[oó]vil|inform[aá]tica|web)|software|"
    r"inteligencia artificial|\bIA\b|chatbot|asistente virtual|digitaliz|transformaci[oó]n digital|"
    r"sede electr[oó]nica|administraci[oó]n electr[oó]nica|redes sociales|community manager|comunicaci[oó]n|"
    r"dise[ñn]o gr[aá]fico|identidad (corporativa|visual)|audiovisual|v[ií]deo|campa[ñn]a|publicidad|marketing|"
    r"promoci[oó]n tur[ií]stica|traducci[oó]n|formaci[oó]n|curso|encuesta|estudio de (mercado|viabilidad|satisfacci)|plan (estrat[eé]gico|director)|"
    r"an[aá]lisis de datos|big data|cuadro de mando|business intelligence|gesti[oó]n documental|plataforma (digital|online|web|tecnol)|"
    r"realidad (virtual|aumentada)|gemelo digital|smart city|ciudad inteligente|sistema de informaci[oó]n|"
    r"desarrollo (de|del) (un|una|la|el)? ?(sistema|herramienta|aplicaci)|contenidos? digital|newsletter|"
    r"atenci[oó]n (a la )?ciudadan|cita previa|transcripci[oó]n|subtitulad|accesibilidad|"
    r"aplicaci[óo]|programari|comunicaci[óo]|disseny gr[àa]fic|traducci[óo]|formaci[óo]|digitalitzaci[óo]|"
    r"continguts|campanya|publicitat|enquesta|estudi de|pla estrat[èe]gic|plataforma (digital|en l[íi]nia)|v[íi]deo",
    re.I)
# Lo fuerte: si aparece, interesa aunque el CPV sea raro o sea un suministro
CLAVES_FUERTES = re.compile(
    r"p[aá]gina web|sitio web|\bweb\b|\bapps?\b|aplicaci[oó]n m[oó]vil|inteligencia artificial|\bIA\b|chatbot|"
    r"asistente virtual|redes sociales|community manager|creaci[oó]n de contenidos|desarrollo de (software|aplicaci)|"
    r"p[àa]gina web|lloc web|aplicaci[óo] m[òo]bil|intel[·.]?lig[èe]ncia artificial|xarxes socials|creaci[óo] de continguts",
    re.I)
# CPV de cosas que no son lo nuestro (arquitectura/ingeniería, obras, sanidad, telecomunicaciones, hardware…)
CPV_NO = ("71", "45", "85", "50", "64", "30", "32", "33", "34", "35", "38", "39", "42", "43", "44", "09", "15",
          "55", "60", "65", "66", "70", "75", "77", "90", "98")
# Cosas que no queremos aunque encajen en lo anterior (equipos físicos, obras, limpieza…)
CLAVES_NO = re.compile(
    r"\bobras?\b|limpieza|vigilancia|seguridad privada|ascensor|climatizaci|alumbrado|asfalt|veh[ií]culo|"
    r"combustible|alimentaci|comedor|catering|uniforme|vestuario|mobiliario|ordenadores port[aá]tiles|"
    r"suministro de (equipos|material|ordenadores|licencias)|fotocopiadora|impresoras|telefon[ií]a m[oó]vil|"
    r"desfibrilador|ambulancia|recogida de residuos|jardiner|socorrismo|transporte escolar|"
    r"servicio de ayuda a domicilio|limpieza viaria|mantenimiento de (edificios|instalaciones|zonas verdes)|"
    r"telefon[ií]a|telecomunicaciones|comunicaciones (m[oó]viles|fijas|de voz)|fibra [oó]ptica|\binternet\b|"
    r"cabina|almacenamiento|servidores|hardware|megafon[ií]a|anteproyecto|proyecto b[aá]sico|redacci[oó]n (del? )?proyecto|"
    r"direcci[oó]n (facultativa|de obra)|auditor[ií]a (de cuentas|financiera|externa acreditada)|gen[eé]tic|"
    r"m[eé]dic|hospital|cl[ií]nic|farmac|seguros?\b|p[oó]liza|housing|coubicaci|neteja|vigil[àa]ncia|\bobres?\b|"
    r"impressi[óo]|ensobra|imprenta|docents|docentes|impartici",
    re.I)


# ── Resto de España: solo lo que se puede hacer a distancia y sin ENS medio/alto (sin tope de importe) ─────
CPV_REMOTO = (
    "79530",              # traducción
    "79550", "79551", "79552", "79553",  # transcripción, mecanografía, tratamiento de textos, autoedición
    "79341", "79342", "79340000",        # publicidad y marketing (creatividad, campañas)
    "79416",              # relaciones públicas
    "79822500", "79821",  # diseño gráfico, tipografía/maquetación
    "72413", "72212224", "72420", "72421",  # diseño y desarrollo web
    "79310", "79311", "79315", "79320", "79330",  # estudios de mercado, encuestas, estadística
    "80420",              # e-learning
    "92111", "92112",     # producción de vídeo (se excluye si es grabación presencial)
)
CLAVES_REMOTO = re.compile(
    r"traducci[oó]n|traducci[óo]|subtitul|transcripci|redacci[oó]n de (contenidos|textos|art[ií]culos)|"
    r"correcci[oó]n (de textos|ling[üu][ií]stica|ortotipogr)|dise[ñn]o gr[aá]fico|maquetaci|ilustraci|infograf|"
    r"dise[ñn]o web|p[aá]gina web|sitio web|portal web|web municipal|campa[ñn]a (publicitaria|de publicidad|de comunicaci|"
    r"de sensibilizaci|de difusi|de promoci|institucional)|creatividad|community manager|gesti[oó]n de (las )?redes sociales|"
    r"contenidos? (digitales|para redes|multimedia)|v[ií]deos? (animad|explicativ|promocional|corporativ)|motion|animaci[oó]n|"
    r"podcast|newsletter|bolet[ií]n (digital|electr)|gu[ií]a (did[aá]ctica|tur[ií]stica|digital)|material(es)? did[aá]ctic|"
    r"e-?learning|teleformaci|formaci[oó]n (online|en l[ií]nea|virtual|a distancia)|curso[s]? (online|en l[ií]nea|virtual)|"
    r"estudio de (mercado|satisfacci|opini|viabilidad)|encuesta|plan (de comunicaci|de marketing|estrat[eé]gico de turismo)|"
    r"chatbot|asistente virtual|inteligencia artificial|identidad (corporativa|visual)|logotipo|marca (tur[ií]stica|ciudad)|"
    # trabajo de datos que se hace con programas (Tarragona, 10-dic-2026: depurar 600.000 terceros)
    r"depuraci[oó]n? de (los |les |las )?(datos|dades)|calidad de (los )?datos|qualitat de (les )?dades|"
    r"duplicad|duplicats|normalitzaci[oó] de dades|normalizaci[oó]n de datos",
    re.I)
NO_REMOTO = re.compile(
    r"presencial|in situ|cobertura (de|period)|grabaci[oó]n (de|y retransmisi)|retransmisi|streaming|plenos|"
    r"reportaje fotogr|fot[oó]grafo|dinamizaci|monitor|actividades|taller|campamento|impartici[oó]n presencial|"
    r"interpretaci[oó]n|int[eé]rprete|lengua de signos|se[ñn]al[eé]tica|impress?i[oó]n?|imprenta|buzoneo|carteler|"
    r"suministro|mobiliario|stand|feria|exposici|montaje|evento|mantenimiento|soporte t[eé]cnico|alojamiento|hosting|"
    r"licencias|plataforma de gesti|sistema de gesti|erp|n[oó]mina|historia cl[ií]nica|centralita|call ?center|"
    r"atenci[oó]n telef|inserci[oó]n de (anuncios|publicidad)|compra de medios|espacios publicitarios|patrocinio|"
    r"aeropuerto|taquill|\bacto\b|fotogr[aá]fic|trabajo de campo|infraestructura y equipamientos|sistema din[aá]mico|"
    r"iluminaci|navide[ñn]a de|animaci[oó]n (navide|infantil|sociocultural|de calle)|instal[·.]?laci|instalaci[oó]n|retirada|"
    r"banderol|jur[ií]dic|assetjament|acoso|riesgos laborales|riscos laborals|gravaci|ubicacions|"
    r"entidad colaboradora|entitat col[·.]?laboradora|bonos? (al |de |)consumo|bono-consumo|bons? (al |de )consum|"
    # sin tope de importe se cuelan contratos grandes que no son de lo nuestro (28-oct-2026)
    r"recogida (de datos|y tratamiento)|sondeo|plan de medios|agencia de medios|servicio integral de medios|"
    r"soportes publicitarios|espacios? (en medios|publicitario|radiof)|adquisici[oó]n de espacio|acomodaci|control de accesos|"
    r"atenci[oó]n al p[uú]blico|venta de productos|ciberseguridad|educaci[oó]n ambiental|gesti[oó]n sanitaria|"
    r"secretar[ií]a t[eé]cnica|oficina (t[eé]cnic|destino)|log[ií]stic|captaci[oó]n de familias|emergencias|"
    r"producci[oó]n estad[ií]stica|comercializaci|organizaci[oó]n y celebraci|coordinaci[oó]n? [iy] programaci|"
    r"programas comunitarios|gesti[oó]n integral|recogida, codificaci|apoyo t[eé]cnico|conmemorativ|en navidad",
    re.I)


def encaja_remoto(x):
    """None si es un servicio a distancia de lo nuestro; si no, el motivo."""
    if x["tipo"] not in ("2", "", "7", "8"):
        return "no es servicio"
    t = x["titulo"]
    if NO_REMOTO.search(t):
        return "presencial o con sistemas"
    if re.search(r"formaci[oó]n|curso", t, re.I) and not re.search(r"online|en l[ií]nea|virtual|distancia|e-?learning|teleformaci", t, re.I):
        return "formación presencial"
    if not (any(c.startswith(CPV_REMOTO) for c in x["cpvs"]) or CLAVES_REMOTO.search(t)):
        return "no es de lo nuestro"
    return None


ENS_MEDIO = re.compile(r"(esquema nacional de seguridad|\bENS\b)[^.]{0,250}?(categor[ií]a\s+)?(MEDIA|ALTA|MITJANA)\b|"
                       r"categor[ií]a\s+(MEDIA|ALTA|MITJANA)[^.]{0,120}(esquema nacional de seguridad|\bENS\b)", re.I | re.S)
ENS_ALGUNO = re.compile(r"esquema nacional de seguridad|esquema nacional de seguretat|\bENS\b", re.I)


# ── Requisitos que no cumple una autónoma nueva ──────────
IMPORTE = r"(\d{1,3}(?:[.\s]\d{3})+(?:,\d{1,2})?|\d{4,7}(?:,\d{1,2})?)\s*(?:€|euros|eur)"
# «Volum anual de negocis d'1,5 el pressupost base» (Sant Boi, 11-dic-2026): sin cifra, en veces del presupuesto
VOLUMEN_VECES = re.compile(r"volum(?:en|e)?(?: anual)? de neg(?:ocios|ocis)\s*(?:d[e'’]\s*|de\s+|igual o superior a\s+|m[ií]nim[oa]? de\s+)?"
                           r"(\d+(?:[,.]\d+)?)\s*(?:vegades|veces)?\s*(?:el|del|al)\s+(?:pressupost|presupuesto|valor)", re.I)
VOLUMEN = re.compile(r"volum(?:en|e)?(?: anual)? de neg(?:ocios|ocis)[^.]{0,400}?" + IMPORTE, re.I | re.S)
SEGURO_ALT = re.compile(r"seguro de (?:responsabilidad civil|indemnizaci[oó]n)|asseguran[çc]a de responsabilitat|"
                        r"87\.1\.?\s*b|87\.3\.?\s*b|riesgos profesionales", re.I)
ABREVIADO = re.compile(r"159\.6|abreviad|abreujat|sumario|supersimplificad|super simplificad", re.I)
TRABAJOS = re.compile(r"relaci[oó]n? de (?:los )?principales (?:servicios|trabajos)|relaci[oó] dels principals (?:serveis|treballs)", re.I)
NUEVAS_EXENTAS = re.compile(r"antig[üu]edad inferior a cinco a[ñn]os|antiguitat inferior a cinc anys|"
                            r"nueva creaci[oó]n|nova creaci[oó]", re.I)
ISO = re.compile(r"(?:ISO|UNE)[- ]?(?:EN[- ]?)?(?:ISO[- ]?)?(17100|9001|27001)", re.I)
EXP_EQUIPO = re.compile(r"experiencia (?:m[ií]nima )?(?:de |superior a |acreditada de )?(\d+|dos|tres|cuatro|cinco) a[ñn]os", re.I)


def _importe(txt):
    try:
        return float(txt.replace(" ", "").replace(".", "").replace(",", "."))
    except ValueError:
        return 0.0


EXENTO = re.compile(
    r"159\.6[^.]{0,80}?exim\w*[^.]{0,60}?(?:de la )?acreditaci[oó]n de (?:la )?solv|"
    r"exim\w* a (?:los|las) licitador\w* de la acreditaci[oó]n de (?:la )?solv|"
    r"no (?:es|se) (?:fa |hace )?necess?ari[ao] (?:la seva |su )?acreditaci|"
    r"no s.exigeix (?:la )?(?:acreditaci[óo] de (?:la )?)?solv[eè]ncia|no se exige (?:la )?(?:acreditaci[oó]n de (?:la )?)?solvencia|"
    r"solvencia de los licitadores:? no aplica|solv[eè]ncia[^.]{0,40}: ?no (?:aplica|procede|se exige)|"
    r"procedimiento abierto simplificado abreviado|obert simplificat abreujat|"
    r"previsto en el art[ií]culo 159\.6|art\. ?159\.6 lcsp", re.I)
PERSONAL = re.compile(
    r"titulaci[oó]n m[ií]nima|titulaci[óo] m[ií]nima|experiencia m[ií]nima|experi[eè]ncia m[ií]nima|"
    r"experiencia exigida|experi[eè]ncia exigida|experiencia acreditada de|"
    r"(?:haya|hayan|hagi|hagin) par ?(?:ti)?cipat?d?o?[^.]{0,160}m[ií]nim|"
    r"m[ií]nim[oa]? de (?:dos|tres|cuatro|cinco|dues|quatre|cinc|\d+) (?:trabajos|proyectos|treballs|projectes) de|"
    r"adscri\w+[^.]{0,120}(?:persona|perfil|t[eé]cnic|docent|formador|traductor|dise[ñn]ador|responsable|coordinador|profesional)"
    r"[^.]{0,250}(?:experiencia|experi[eè]ncia|titulaci|llicenciat|licenciad|grado en|grau en)", re.I)


# Gestionar fondos de una subvención como entidad colaboradora (bonos al consumo y similares)
GESTION_FONDOS = re.compile(
    # Se busca en el TEXTO ENTERO del pliego: aquí solo frases inequívocas. La lista de sectores ajenos
    # (logística, ciberseguridad, gestión integral…) va en NO_REMOTO, que mira solo el título (16-nov-2026:
    # copiada aquí por error el 28-oct, tumbaba pliegos válidos que solo mencionaban esas palabras)
    r"entidad colaboradora|entitat col[·.]?laboradora|bonos? (al |de |)consumo|bono-consumo|bons? (al |de )consum",
    re.I)
# Personal que tiene que estar físicamente allí (venta, atención, captación); no cuentan las reuniones
PRESENCIAL = re.compile(
    r"(?:venta|atenci[oó]n|servicio|personal|asistencia) presencial|"
    r"acudir a (?:los|las) (?:establecimientos|comercios|instalaciones|dependencias|oficinas)|"
    r"(?:m[ií]nimo|al menos) (?:ser[aá] )?de \d+ personas|destinar \d+ personas|"
    r"(?:\d+|dos|tres|cuatro|cinco) personas (?:durante|en las instalaciones|en las dependencias)|"
    r"(?:presencia|presencialmente) en (?:las|los) (?:instalaciones|dependencias|oficinas|centros)",
    re.I)


def requisitos(texto, procedimiento="", ambito=""):
    """(puede, motivo). Modo estricto para una autónoma sin facturación, sin contratos previos, sin títulos
    específicos ni personal: solo pasa si NO hay que acreditar solvencia y NO exigen personal cualificado."""
    g = GESTION_FONDOS.search(texto)
    if g:
        return False, "hay que gestionar fondos públicos como entidad colaboradora: «" + g.group(0)[:60] + "»"
    p = PRESENCIAL.search(texto) if ambito == "espana" else None  # en Mallorca lo presencial sí se puede
    if p:
        return False, "piden personal presencial: «" + p.group(0)[:60] + "»"
    if ENS_MEDIO.search(texto):
        return False, "piden ENS medio o alto"
    m = ISO.search(texto)
    if m and re.search(r"(?:estar en posesi[oó]n|disponer|acreditar|certificaci[oó]n)[^.]{0,120}" + re.escape(m.group(0)), texto, re.I):
        return False, f"piden la certificación ISO {m.group(1)}"
    # Una cifra de facturación concreta manda sobre el texto de plantilla del 159.6 (Teatros de Cádiz, 30-oct-2026:
    # el PCAP copiaba «se eximirá… de la solvencia» y el Anexo I pedía 44.476 € y era «159.1 a 5»)
    vols = [_importe(v.group(1)) for v in VOLUMEN.finditer(texto)]
    if vols and max(vols) >= 1000:
        return False, f"piden haber facturado al menos {max(vols):,.0f} € al año".replace(",", ".")
    vv = VOLUMEN_VECES.search(texto)
    if vv:
        return False, f"piden haber facturado al año {vv.group(1)} veces el presupuesto"
    if procedimiento == "6":  # contrato menor: no hay solvencia que acreditar (art. 118 LCSP)
        pass
    elif (not EXENTO.search(texto) or (procedimiento and procedimiento != "9")
            or re.search(r"simplificado \(?art(?:[ií]culo|\.)? ?159\.1 a 5", texto, re.I)):
        return False, "hay que acreditar solvencia (facturación o trabajos previos)"
    p = PERSONAL.search(texto)
    if p:
        return False, "exigen personal con titulación o experiencia: «" + p.group(0)[:60] + "…»"
    pts = [int(m.group(2)) for m in re.finditer(r"(equipo humano|experiencia|experi[eè]ncia|equip hum[àa]|titulaci)[^.]{0,80}?"
                                                  r"(?:m[aá]xim[oa]|hasta|fins a)\s*(\d{1,2})\s*punt", texto, re.I)]
    if pts and max(pts) >= 10:
        return False, f"puntúan la experiencia o los títulos del equipo ({max(pts)} puntos)"
    nota = ("contrato menor" if procedimiento == "6" else "procedimiento abreviado") + \
        ": no piden facturación, trabajos previos ni personal cualificado"
    if ENS_ALGUNO.search(texto):
        nota += " (mencionan el ENS: parece básico)"
    return True, nota


def ocr_pdf(datos, max_paginas=60):
    """Lee un PDF escaneado con OCR (pdftoppm + tesseract en castellano y catalán). '' si no hay herramientas."""
    import os, shutil, subprocess, tempfile
    if not (shutil.which("pdftoppm") and shutil.which("tesseract")):
        return ""
    with tempfile.TemporaryDirectory() as d:
        pdf = os.path.join(d, "p.pdf")
        open(pdf, "wb").write(datos)
        try:
            subprocess.run(["pdftoppm", "-r", "150", "-gray", "-l", str(max_paginas), "-png", pdf, os.path.join(d, "pg")],
                           check=True, capture_output=True, timeout=300)
        except Exception:  # noqa: BLE001
            return ""
        textos = []
        for img in sorted(f for f in os.listdir(d) if f.endswith(".png")):
            try:
                r = subprocess.run(["tesseract", os.path.join(d, img), "-", "-l", "spa+cat", "--psm", "6"],
                                   capture_output=True, text=True, timeout=120)
                textos.append(r.stdout)
            except Exception:  # noqa: BLE001
                continue
        return " ".join(textos)


def docs_de_pagina(url):
    """Busca enlaces a pliegos en la ficha de la licitación (Navarra, La Rioja, Catalunya…)."""
    import html as _html
    import urllib.parse
    if not url:
        return []
    if "contractaciopublica.cat" in url:
        return docs_cataluna(url)
    datos = _get(url, intentos=1)
    if not datos:
        return []
    pagina = datos.decode("utf-8", "ignore")
    out = []
    for href in re.findall(r"""href=["']([^"']+)["']""", pagina):
        h = _html.unescape(href)
        if re.search(r"\.pdf\b|GeneraDocumento|GetDocument|descarga|download|fichero|documento\?", h, re.I):
            u = urllib.parse.urljoin(url, h)
            if u not in [d[1] for d in out]:
                out.append(("doc", u))
    return out[:6]


def revisar_pliegos(x, cache):
    """Abre los pliegos (con OCR si están escaneados) y decide si puede presentarse una autónoma nueva.
    Devuelve {'puede': bool|None, 'nota': str}."""
    if x["id"] in cache and isinstance(cache[x["id"]], dict):
        return cache[x["id"]]
    try:
        from pypdf import PdfReader
        import io
    except ImportError:
        return {"puede": None, "nota": "pliegos sin revisar"}
    textos, ocr = [], False
    docs = x["docs"] or docs_de_pagina(x["url"])  # plataformas autonómicas: los pliegos están en su web
    for _, u in docs[:6]:
        datos = _get(u, intentos=1, espera=30)
        if not datos or len(datos) > 40_000_000 or not datos.startswith(b"%PDF"):
            continue
        try:
            r = PdfReader(io.BytesIO(datos))
            n = min(len(r.pages), 90)
            t = " ".join((pg.extract_text() or "") for pg in r.pages[:90])
        except Exception:  # noqa: BLE001
            n, t = 1, ""
        if len(re.sub(r"\s+", "", t)) < 300 * max(n, 1):  # escaneado: se lee con OCR
            t2 = ocr_pdf(datos)
            if len(t2) > len(t):
                t, ocr = t2, True
        textos.append(t)
    texto = re.sub(r"\s+", " ", " ".join(textos))
    if len(texto) < 1500:
        # 16-nov-2026: la Plataforma bloquea a veces la descarga automática. Si por tipo e importe puede ser un
        # 159.6 (simplificado, servicios < 60.000 €), se avisa igual para revisarlo a mano; si no, fuera.
        try:
            valor = float(x.get("valor_estimado") or x.get("importe") or 0)
        except ValueError:
            valor = 0
        if x.get("procedimiento") == "9" and 0 < valor < 60_000:
            res = {"puede": None, "nota": "no he podido leer los pliegos (la Plataforma bloquea la descarga): "
                                          "revisa a mano si es «abreviado» (art. 159.6) y no piden solvencia"}
        else:
            res = {"puede": False, "nota": "pliegos no descargables o ilegibles"}
    else:
        puede, nota = requisitos(texto, x.get("procedimiento", ""), x.get("ambito", ""))
        res = {"puede": puede, "nota": nota + (" (leído con OCR)" if ocr else "")}
    cache[x["id"]] = res
    return res


# ── Dónde: Mallorca y el Govern / organismos autonómicos ─────────────────
FUERA_MALLORCA = re.compile(
    r"eivissa|ibiza|formentera|menorca|ma[oó]|mah[oó]n|ciutadella|alaior|es mercadal|ferreries|es migjorn|"
    r"sant llu[ií]s|es castell|sant antoni de portmany|santa eul[aà]ria|sant josep de sa talaia|sant joan de labritja",
    re.I)

PROCEDIMIENTO = {"1": "abierto", "2": "restringido", "3": "negociado sin publicidad", "4": "negociado con publicidad",
                 "5": "diálogo competitivo", "6": "contrato menor", "7": "derivado de acuerdo marco",
                 "8": "concurso de proyectos", "9": "abierto simplificado", "10": "asociación para la innovación",
                 "13": "licitación con negociación", "100": "normas internas", "999": "otros"}
TIPO = {"1": "suministro", "2": "servicios", "3": "obras", "21": "gestión de servicios públicos",
        "22": "concesión de servicios", "31": "concesión de obras", "7": "administrativo especial", "8": "privado",
        "50": "patrimonial", "40": "colaboración público-privada", "999": "otros"}


def _ssl():
    try:
        return ssl.create_default_context()
    except Exception:  # noqa: BLE001
        return None


TOPE_DESCARGA = 8 * 60  # s en total por archivo: el 17-dic-2026 el zip del mes tardó 57 min y GitHub cortó la ronda


def _leer(resp, fin, reloj=time.monotonic):
    """Lee por trozos; None si se pasa de `fin` (el timeout de urlopen solo vigila cada trozo, no el total)."""
    trozos = []
    while True:
        t = resp.read(1 << 20) if not hasattr(resp, "read1") else resp.read1(1 << 20)
        if not t:
            return b"".join(trozos)
        trozos.append(t)
        if reloj() > fin:
            return None


def _get(url, intentos=3, espera=120):
    """La plataforma usa una cadena de certificados que algunos sistemas no reconocen: si falla la verificación,
    se reintenta sin verificar (son datos abiertos públicos, solo lectura). Si va tan lenta que se agota
    TOPE_DESCARGA, se deja para la ronda siguiente (la marca no avanza, no se pierde nada)."""
    fin = time.monotonic() + TOPE_DESCARGA
    for i in range(intentos):
        for ctx in (_ssl(), ssl._create_unverified_context()):  # noqa: S323
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "radar-licitaciones/1.0"})
                datos = _leer(urllib.request.urlopen(req, timeout=espera, context=ctx), fin)
                if datos is None:
                    print(f"licitaciones: descarga demasiado lenta, se deja para la próxima ronda: {url[-60:]}")
                return datos
            except ssl.SSLError:
                continue
            except urllib.error.URLError as e:
                if isinstance(getattr(e, "reason", None), ssl.SSLError):
                    continue
                break
            except Exception:  # noqa: BLE001
                break
        time.sleep(5 * (i + 1))
    return None


def _t(el, path):
    x = el.find(path, NS)
    return (x.text or "").strip() if x is not None and x.text else ""


def parsear(xml_bytes):
    """Devuelve (entradas, enlace_siguiente). Cada entrada es un dict con lo necesario para filtrar y avisar."""
    raiz = ET.fromstring(xml_bytes)
    sig = next((l.get("href") for l in raiz.findall("a:link", NS) if l.get("rel") == "next"), None)
    out = []
    for e in raiz.findall("a:entry", NS):
        cfs = e.find("ext:ContractFolderStatus", NS)
        if cfs is None:
            continue
        parte = cfs.find("ext:LocatedContractingParty", NS)
        organo = _t(parte, "cac:Party/cac:PartyName/cbc:Name") if parte is not None else ""
        ciudad = _t(parte, "cac:Party/cac:PostalAddress/cbc:CityName") if parte is not None else ""
        cp = _t(parte, "cac:Party/cac:PostalAddress/cbc:PostalZone") if parte is not None else ""
        padres = [n.text or "" for n in parte.iter("{%s}Name" % NS["cbc"])] if parte is not None else []
        proy = cfs.find("cac:ProcurementProject", NS)
        cpvs = [c.text.strip() for c in proy.iter("{%s}ItemClassificationCode" % NS["cbc"]) if c.text] if proy is not None else []
        lugar = _t(proy, "cac:RealizedLocation/cbc:CountrySubentityCode") if proy is not None else ""
        lugar_ciudad = _t(proy, "cac:RealizedLocation/cac:Address/cbc:CityName") if proy is not None else ""
        proc = cfs.find("cac:TenderingProcess", NS)
        fin = _t(proc, "cac:TenderSubmissionDeadlinePeriod/cbc:EndDate") if proc is not None else ""
        fin_h = _t(proc, "cac:TenderSubmissionDeadlinePeriod/cbc:EndTime") if proc is not None else ""
        if not fin and proc is not None:
            fin = _t(proc, "cac:ParticipationRequestReceptionPeriod/cbc:EndDate")
            fin_h = _t(proc, "cac:ParticipationRequestReceptionPeriod/cbc:EndTime")
        docs = []
        for tag in ("cac:LegalDocumentReference", "cac:TechnicalDocumentReference", "cac:AdditionalDocumentReference"):
            for d in cfs.findall(tag, NS):
                u = _t(d, "cac:Attachment/cac:ExternalReference/cbc:URI")
                if u:
                    docs.append((_t(d, "cbc:ID"), u))
        link = next((l.get("href") for l in e.findall("a:link", NS)), "")
        out.append({
            "id": _t(e, "a:id").rsplit("/", 1)[-1],
            "titulo": _t(e, "a:title"),
            "actualizado": _t(e, "a:updated"),
            "url": link,
            "expediente": _t(cfs, "cbc:ContractFolderID"),
            "estado": _t(cfs, "cbcx:ContractFolderStatusCode"),
            "organo": organo, "ciudad": ciudad, "cp": cp, "padres": padres,
            "tipo": _t(proy, "cbc:TypeCode") if proy is not None else "",
            "importe": _t(proy, "cac:BudgetAmount/cbc:TaxExclusiveAmount") if proy is not None else "",
            "importe_total": _t(proy, "cac:BudgetAmount/cbc:TotalAmount") if proy is not None else "",
            "valor_estimado": _t(proy, "cac:BudgetAmount/cbc:EstimatedOverallContractAmount") if proy is not None else "",
            "cpvs": cpvs, "lugar": lugar, "lugar_ciudad": lugar_ciudad,
            "procedimiento": _t(proc, "cbc:ProcedureCode") if proc is not None else "",
            "fin": fin, "fin_h": fin_h, "docs": docs[:6],
            "duracion": _t(proy, "cac:PlannedPeriod/cbc:DurationMeasure") if proy is not None else "",
        })
    return out, sig


def es_mallorca(x):
    """Órgano de Baleares (CP 07…, o la jerarquía dice Illes Balears) y no de Ibiza, Menorca o Formentera."""
    balear = x["cp"].startswith("07") or any("Balear" in p for p in x["padres"]) or x["lugar"].startswith("ES53")
    if not balear:
        return False
    if x["lugar"] in ("ES531", "ES533"):  # NUTS de Eivissa-Formentera y Menorca
        return False
    return not FUERA_MALLORCA.search(f"{x['organo']} {x['ciudad']} {x['lugar_ciudad']}")


def encaja(x):
    """None si interesa; si no, el motivo."""
    if x["tipo"] == "3":
        return "obras"
    texto = x["titulo"]
    fuerte = bool(CLAVES_FUERTES.search(texto))
    if CLAVES_NO.search(texto) and not fuerte:
        return "no es de lo nuestro"
    if x["tipo"] == "1" and not fuerte:
        return "suministro"
    if x["cpvs"] and all(c.startswith(CPV_NO) for c in x["cpvs"]) and not fuerte:
        return "no es de lo nuestro (CPV)"
    por_cpv = any(c.startswith(CPV_SI) for c in x["cpvs"])
    if not (por_cpv or fuerte or CLAVES_SI.search(texto)):
        return "no es de lo nuestro"
    return None


def en_plazo(x, ahora=None):
    ahora = ahora or dt.datetime.now()
    if x["estado"] == "PRE":  # anuncio previo: solo si es reciente
        return x["actualizado"][:10] >= (ahora - dt.timedelta(days=60)).date().isoformat()
    if x["estado"] != "PUB" or not x["fin"]:
        return False
    try:
        fin = dt.datetime.fromisoformat(x["fin"][:10] + "T" + (x["fin_h"] or "23:59:00")[:8])
    except ValueError:
        return False
    return fin > ahora


def eur(v):
    try:
        return f"{float(v):,.0f} €".replace(",", ".")
    except ValueError:
        return "no consta"


def texto(x):
    dias = ""
    if x["fin"]:
        try:
            d = (dt.date.fromisoformat(x["fin"][:10]) - dt.date.today()).days
            dias = f" (quedan {d} día{'s' if d != 1 else ''})" if d >= 0 else ""
        except ValueError:
            pass
    fin = dt.date.fromisoformat(x["fin"][:10]).strftime("%d/%m/%Y") if x["fin"] else "no consta"
    lineas = [
        ("📣 <b>Anuncio previo</b> (aún no se puede presentar oferta; prepárate)\n" if x["estado"] == "PRE" else "")
        + ("🌍 <b>España · se puede hacer a distancia</b>\n" if x.get("ambito") == "espana" else "")
        + f"🏛️ <b>{esc(x['organo'])}</b>" + (f" ({esc(x['ciudad'])})" if x.get("ambito") == "espana" and x["ciudad"] else ""),
        f"📝 {esc(x['titulo'][:400])}",
        f"💶 <b>{eur(x['importe'])}</b> sin IVA"
        + (f" · valor estimado {eur(x['valor_estimado'])}" if x["valor_estimado"] and x["valor_estimado"] != x["importe"] else ""),
        f"⏰ Plazo para presentar oferta: <b>{fin}{(' ' + x['fin_h'][:5]) if x['fin_h'] else ''}</b>{dias}" if x["estado"] != "PRE"
        else f"⏰ Fecha orientativa: {fin}",
        f"📋 {TIPO.get(x['tipo'], 'contrato')} · procedimiento {PROCEDIMIENTO.get(x['procedimiento'], 'no consta')}"
        + (f" · duración {x['duracion']} días" if x["duracion"] else "")
        + f" · exp. {esc(x['expediente'])}",
    ]
    if x.get("req"):
        lineas.append(("✅ Podéis presentaros: " if x["req"]["puede"] else "❔ ") + esc(x["req"]["nota"]))
    if x["docs"]:
        lineas.append("📎 Pliegos: " + " · ".join(f'<a href="{d[1]}">{esc(d[0][:40] or "documento")}</a>' for d in x["docs"]))
    return "\n".join(lineas)


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _avisar(estado, bot, cand, prueba, cabecera=None):
    if not prueba and (not bot.token or not bot.subs):
        print("licitaciones: falta el bot o nadie le ha escrito todavía; no marco nada como avisado")
        return None
    vistas = estado.setdefault("licitaciones", {}).setdefault("avisadas", {})
    nuevas = [x for x in cand.values() if x["id"] not in vistas]
    nuevas.sort(key=lambda x: (x["estado"] != "PUB", x["fin"] or "9999"))
    if cabecera and nuevas and not prueba:
        bot.texto_todos(cabecera.format(n=len(nuevas)))
    for x in nuevas:
        t = texto(x)
        print("LICITACIÓN\n" + t + "\n" + x["url"] + "\n")
        if not prueba:
            bot.anuncio(t, x["url"], None)
            time.sleep(0.6)
        vistas[x["id"]] = dt.date.today().isoformat()
    # olvida las avisadas hace más de un año
    limite = (dt.date.today() - dt.timedelta(days=400)).isoformat()
    for k in [k for k, v in vistas.items() if v < limite]:
        del vistas[k]
    return len(nuevas)


def filtrar(entradas, ultimas):
    """Guarda la versión más reciente de cada licitación de Mallorca (encaje o no: una versión nueva puede
    decir que ya está adjudicada o anulada). Luego `seleccionar` se queda con las que interesan."""
    for x in entradas:
        if es_mallorca(x):
            x["ambito"] = "mallorca"
        elif encaja_remoto(x) is None:
            x["ambito"] = "espana"
        else:
            # puede ser una versión nueva (adjudicada, anulada) de una que ya teníamos
            if x["id"] in ultimas and x["actualizado"] > ultimas[x["id"]]["actualizado"]:
                del ultimas[x["id"]]
            continue
        previa = ultimas.get(x["id"])
        if previa is None or x["actualizado"] > previa["actualizado"]:
            ultimas[x["id"]] = x
    return ultimas


MINUTOS_PLIEGOS = 20  # el trabajo de GitHub se corta a los 60


def seleccionar(ultimas, estado=None, reloj=time.monotonic):
    """Si se agota el tiempo de leer pliegos, deja `pendiente` en el estado: la marca no avanza y la pasada
    siguiente sigue donde estaba (los pliegos ya leídos quedan guardados en `requisitos`)."""
    out, fin = {}, reloj() + MINUTOS_PLIEGOS * 60
    lic = (estado or {}).setdefault("licitaciones", {}) if estado is not None else {}
    cache = lic.setdefault("requisitos", {})
    vistas = lic.get("avisadas", {})
    lic.pop("pendiente", None)
    for k, x in ultimas.items():
        if not en_plazo(x) or k in vistas:
            continue
        if x["ambito"] == "mallorca" and encaja(x) is not None:
            continue
        if x["ambito"] == "espana" and x["estado"] != "PUB":  # resto de España: solo las que ya se pueden presentar
            continue
        if x["estado"] == "PUB":
            if x["id"] not in cache and reloj() > fin:
                lic["pendiente"] = lic.get("pendiente", 0) + 1
                continue
            t0 = time.monotonic()
            r = revisar_pliegos(x, cache)
            if time.monotonic() - t0 > 20:
                print(f"pliegos lentos: {time.monotonic() - t0:.0f} s | {x['titulo'][:60]}")
            if r["puede"] is False:
                print("descartada:", r["nota"], "|", x["titulo"][:80])
                continue
            x["req"] = r
        out[k] = x
    return out


MAX_PAGINAS = 12
DIAS_AL_ZIP = 4


def leer_fuente(nombre, url, hasta, obtener=None):
    """(entradas, marca, páginas) de un feed, desde lo más nuevo hasta la última fecha vista.

    Garantía: la marca nunca salta por encima de algo sin leer. El 10-dic-2026 la Plataforma volvió tras 10 días
    parada, se leyó el tope de 12 páginas y el resto se dio por visto: ahora lo que falte sale del zip mensual y,
    si tampoco se puede, la marca se queda donde estaba y se reintenta en la siguiente pasada."""
    obtener = obtener or _get
    tope = _cuando(hasta)
    out, n_pag, completo = [], 0, False
    while url and n_pag < MAX_PAGINAS:
        datos = obtener(url)
        if not datos:
            print("licitaciones: no responde", url)
            break
        entradas, url = parsear(datos)
        entradas = [x for x in entradas if _cuando(x["actualizado"])]
        n_pag += 1
        # una página puede traer solo bajas (sin licitaciones): se sigue con la siguiente
        out.extend(entradas)
        if entradas and min(_cuando(x["actualizado"]) for x in entradas) <= tope:
            completo = True
            break
        if entradas and min(_cuando(x["actualizado"]) for x in entradas) - tope > dt.timedelta(days=DIAS_AL_ZIP):
            break  # atraso de varios días: el zip del mes baja menos que tantas páginas de 8-15 MB
    else:
        completo = not url
    nueva = max((x["actualizado"] for x in out), key=_cuando, default=None)
    if completo and not fuente_parada(nueva):
        return out, nueva, n_pag
    de_zip = [x for x in leer_zip_mensual(nombre, obtener=obtener, desde=tope) if _cuando(x["actualizado"])]
    if de_zip:
        zip_hasta = max((x["actualizado"] for x in de_zip), key=_cuando)
        print(f"licitaciones: {nombre}, zip mensual con {len(de_zip)} entradas hasta {zip_hasta}")
        hueco = not completo and out and min(_cuando(x["actualizado"]) for x in out) > _cuando(zip_hasta)
        out.extend(de_zip)
        if hueco or nueva is None or _cuando(zip_hasta) > _cuando(nueva):
            nueva = zip_hasta
        completo = True
    return out, (nueva if completo else hasta), n_pag


def modo_licitaciones(estado, bot, prueba=False):
    """Recorre cada feed desde la última fecha vista hacia atrás (cada página son unas horas de publicaciones)."""
    lic = estado.setdefault("licitaciones", {})
    ultimas_vistas = lic.setdefault("ultimas", {})
    if lic.get("ultima") and "estado" not in ultimas_vistas:
        ultimas_vistas["estado"] = lic.pop("ultima")
    cand, nuevas_marcas, paginas = {}, {}, 0
    for nombre, url in FEEDS.items():
        hasta = ultimas_vistas.get(nombre) or (dt.datetime.now() - dt.timedelta(days=1)).isoformat()
        entradas, marca, n_pag = leer_fuente(nombre, url, hasta)
        paginas += n_pag
        filtrar([x for x in entradas if _cuando(x["actualizado"]) > _cuando(hasta)], cand)
        if marca:
            nuevas_marcas[nombre] = marca
    # Cataluña se lee directamente: lo suyo que llegue por el feed agregado se descarta para no avisar dos veces
    cand = {k: x for k, x in cand.items() if "contractaciopublica.cat" not in x["url"]}
    hasta = ultimas_vistas.get("cataluna") or (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).isoformat()
    cat = leer_cataluna(hasta)
    if cat is None:
        print("licitaciones: no responde", CATALUNA)
    elif cat:
        filtrar(cat, cand)
        nuevas_marcas["cataluna"] = max(x["actualizado"] for x in cat)
        print(f"licitaciones: Cataluña directa, {len(cat)} anuncios nuevos")
    # Euskadi y Galicia directas (el feed agregado las traía y lleva días parado); lo suyo del agregado se descarta
    cand = {k: x for k, x in cand.items() if not re.search(r"contratacion\.euskadi\.eus|contratosdegalicia\.gal", x["url"])}
    for nombre, leer in (("euskadi", lambda h: leer_euskadi(h)), ("galicia", lambda h: leer_galicia())):
        hasta = ultimas_vistas.get(nombre) or (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).isoformat()
        try:
            nuevas = leer(hasta)
        except Exception as e:  # noqa: BLE001  una fuente rota no debe tumbar las demás
            print("licitaciones:", nombre, "falla:", e)
            continue
        if nuevas is None:
            print("licitaciones: no responde", nombre)
            continue
        recientes = [x for x in nuevas if x["actualizado"] and x["actualizado"] >= hasta[:10]]
        filtrar(recientes, cand)
        if nuevas:
            nuevas_marcas[nombre] = max(x["actualizado"] for x in nuevas if x["actualizado"])
        print(f"licitaciones: {nombre} directa, {len(recientes)} anuncios recientes")
    print(f"licitaciones: {sum(en_plazo(x) for x in cand.values())} en plazo por revisar")
    cand = seleccionar(cand, estado)
    n = _avisar(estado, bot, cand, prueba)
    quedan = lic.pop("pendiente", 0)
    if quedan:
        print(f"licitaciones: {quedan} con los pliegos sin leer por falta de tiempo; siguen en la próxima pasada")
    elif not prueba and n is not None:
        ultimas_vistas.update(nuevas_marcas)
    avisar_fuente_parada(estado, bot, nuevas_marcas, prueba)
    print(f"licitaciones: {paginas} páginas leídas, {len(cand)} en plazo que encajan, {n} avisos nuevos")


# ── Fuente parada: la Plataforma a veces deja de actualizar el atom (p. ej. 30-nov-2026 → semanas) ──
HORAS_PARADA = 30
ZIPS = {
    "estado": "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/"
              "licitacionesPerfilesContratanteCompleto3_{ym}.zip",
    "agregadas": "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_1044/"
                 "PlataformasAgregadasSinMenores_{ym}.zip",
}
NOMBRE_FUENTE = {"estado": "perfiles del Estado y ayuntamientos", "agregadas": "plataformas autonómicas agregadas"}


def _cuando(iso):
    try:
        d = dt.datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def fuente_parada(mas_nueva, ahora=None):
    """True si la entrada más reciente de la fuente tiene más de HORAS_PARADA (o no se pudo leer nada)."""
    d = _cuando(mas_nueva)
    ahora = ahora or dt.datetime.now(dt.timezone.utc)
    return d is None or ahora - d > dt.timedelta(hours=HORAS_PARADA)


def leer_zip_mensual(nombre, hoy=None, obtener=None, desde=None):
    """Entradas del zip del mes en curso (y de los anteriores, si hace falta para llegar a `desde`)."""
    hoy = hoy or dt.date.today()
    obtener = obtener or _get
    meses = [hoy]
    if hoy.day <= 3:
        meses.append(hoy.replace(day=1) - dt.timedelta(days=1))
    while desde and len(meses) < 4 and meses[-1].replace(day=1) > desde.date():
        meses.append(meses[-1].replace(day=1) - dt.timedelta(days=1))
    out = []
    for m in meses:
        datos = obtener(ZIPS[nombre].format(ym=m.strftime("%Y%m")))
        if not datos:
            continue
        try:
            with zipfile.ZipFile(io.BytesIO(datos)) as zf:
                for f in sorted(zf.namelist()):
                    if f.endswith(".atom"):
                        out.extend(parsear(zf.read(f))[0])
        except zipfile.BadZipFile:
            print("licitaciones: zip mensual ilegible", nombre, m.strftime("%Y%m"))
    return out



# ── Cataluña directa: datos abiertos de la Generalitat (contractaciopublica.cat), al día y con contratos menores ──
# El feed agregado de la Plataforma del Estado se para a veces (9-dic-2026) y además no trae los menores.
CATALUNA = "https://analisi.transparenciacatalunya.cat/resource/ybgg-dgi6.json"
PROC_CAT = {"obert": "1", "obert simplificat": "9", "obert simplificat abreujat": "9", "contracte menor": "6",
            "restringit": "2", "licitació amb negociació": "13", "concurs de projectes": "8",
            "negociat sense publicitat": "3", "diàleg competitiu": "5"}
TIPO_CAT = {"serveis": "2", "subministraments": "1", "obres": "3", "contracte de serveis especials (annex iv)": "2",
            "administratiu especial": "7", "concessió de serveis": "22", "concessió d'obres": "31", "privat": "8"}


def _hora_es(naive_iso):
    """'2026-12-11T22:58:00.000' (hora de Madrid) → ISO con zona."""
    from zoneinfo import ZoneInfo
    try:
        d = dt.datetime.fromisoformat(naive_iso[:19])
    except (TypeError, ValueError):
        return ""
    return d.replace(tzinfo=ZoneInfo("Europe/Madrid")).isoformat()


def parsear_cataluna(filas):
    """Filas del conjunto ybgg-dgi6 (una por lote) → entradas del radar, una por publicación."""
    out = {}
    for f in filas:
        url = f.get("enllac_publicacio")
        url = url.get("url", "") if isinstance(url, dict) else (url or "")
        pub = url.rstrip("/").rsplit("/", 1)[-1] or f.get("id_intern", "")
        if not pub or pub in out:
            continue
        termini = f.get("termini_presentacio_ofertes", "")
        fase = (f.get("fase_publicacio") or "").lower()
        cpvs = [c.split("-")[0].strip() for c in (f.get("codi_cpv") or "").split("||") if c.strip()]
        out[pub] = {
            "id": "cat-" + pub,
            "titulo": f.get("denominacio", ""),
            "actualizado": _hora_es(f.get("data_publicacio_anunci", "")),
            "url": url,
            "expediente": f.get("codi_expedient", ""),
            "estado": "PUB" if fase == "anunci de licitació" else ("PRE" if "prèvi" in fase else "OTRO"),
            "organo": f.get("nom_organ", ""), "ciudad": f.get("lloc_execucio", ""), "cp": "",
            "padres": [f.get("nom_ambit", ""), f.get("nom_departament_ens", ""), "Catalunya"],
            "tipo": TIPO_CAT.get((f.get("tipus_contracte") or "").lower(), "999"),
            "importe": f.get("pressupost_licitacio_sense_1") or f.get("pressupost_licitacio_sense", ""),
            "importe_total": f.get("pressupost_licitacio_amb_1") or f.get("pressupost_licitacio_amb", ""),
            "valor_estimado": f.get("valor_estimat_expedient") or f.get("valor_estimat_contracte", ""),
            "cpvs": cpvs, "lugar": f.get("codi_nuts", ""), "lugar_ciudad": f.get("lloc_execucio", ""),
            "procedimiento": PROC_CAT.get((f.get("procediment") or "").lower(), "999"),
            "fin": termini[:10], "fin_h": termini[11:19], "docs": [],
            "duracion": "",
        }
    return list(out.values())


def leer_cataluna(desde_iso, obtener=None):
    """Anuncios de licitación publicados después de `desde_iso` (ISO con zona)."""
    import json
    import urllib.parse
    from zoneinfo import ZoneInfo
    obtener = obtener or _get
    d = _cuando(desde_iso) or (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1))
    local = d.astimezone(ZoneInfo("Europe/Madrid")).strftime("%Y-%m-%dT%H:%M:%S")
    filas, offset = [], 0
    while offset < 20000:
        q = urllib.parse.urlencode({
            "$where": f"fase_publicacio='Anunci de licitació' AND data_publicacio_anunci>'{local}'",
            "$order": "data_publicacio_anunci ASC", "$limit": 5000, "$offset": offset})
        datos = obtener(CATALUNA + "?" + q)
        if datos is None:
            return None
        lote = json.loads(datos)
        filas.extend(lote)
        if len(lote) < 5000:
            break
        offset += 5000
    return parsear_cataluna(filas)


def docs_cataluna(url):
    """Pliegos de una ficha de contractaciopublica.cat (la web es una SPA: se usan su API pública)."""
    import json
    pub = "/".join(url.rstrip("/").split("/")[-2:])  # expediente/publicación: solo con el segundo, algunas dan 404
    datos = _get(f"https://contractaciopublica.cat/portal-api/detall-publicacio-expedient/{pub}", intentos=1)
    if not datos:
        return []
    try:
        dp = json.loads(datos)["dades"]["publicacio"]["dadesPublicacio"]
    except (ValueError, KeyError, TypeError):
        return []
    orden = ["plecsDeClausulesAdministratives", "plecsDePrescripcionsTecniques", "altresDocuments",
             "memoriaJustificativaContracte"]
    out = []
    for k in orden + [k for k in dp if k not in orden]:
        v = dp.get(k)
        for doc in (v.get("docs", []) if isinstance(v, dict) else []):
            if isinstance(doc, dict) and doc.get("id") and doc.get("hash"):
                out.append((doc.get("titol", "doc"),
                            f"https://contractaciopublica.cat/portal-api/descarrega-document/{doc['id']}/{doc['hash']}"))
    return out[:6]



# ── Euskadi directa: API de contratación del Gobierno Vasco (12-dic-2026) ──
EUSKADI = "https://api.euskadi.eus/procurements/contracting-notices"


def _tipo_nombre(n):
    n = (n or "").lower()
    return "2" if n.startswith(("servic", "serviz", "serveis")) else "1" if n.startswith(("suminis", "subminis")) \
        else "3" if n.startswith(("obra", "obres")) else "8" if n.startswith("privad") else "999"


def _proc_nombre(n):
    n = (n or "").lower()
    if "menor" in n:
        return "6"
    if "simplificad" in n or "supersimplificad" in n or "sumario" in n:
        return "9"
    if n.startswith(("abierto", "aberto")):
        return "1"
    if "negociado sin" in n or "negociado sen" in n:
        return "3"
    if "restring" in n:
        return "2"
    return "999"


def parsear_euskadi(items):
    out = []
    for it in items:
        ca = it.get("contractingAuthority") or {}
        pub = it.get("firstPublicationDate") or it.get("lastPublicationDate") or ""
        out.append({
            "id": f"eus-{it.get('id')}", "titulo": it.get("object", ""),
            "actualizado": _hora_es(pub[:10] + "T00:00:00") if pub else "",
            "url": it.get("mainEntityOfPage", ""), "expediente": it.get("code", ""),
            "estado": "PUB" if (it.get("contractProcedureStatus") or {}).get("id") == 3 else "OTRO",
            "organo": ca.get("name") or (it.get("entity") or {}).get("name", ""),
            "ciudad": ca.get("address", "")[-40:], "cp": "", "padres": ["Euskadi"],
            "tipo": _tipo_nombre((it.get("contractType") or {}).get("name")),
            "importe": str(it.get("budgetWithoutVAT") or ""), "importe_total": "", "valor_estimado": "",
            "cpvs": [], "lugar": ca.get("codNUTS", ""), "lugar_ciudad": "",
            "procedimiento": "6" if it.get("minorContract") else _proc_nombre((it.get("contractProcedureType") or {}).get("name")),
            "fin": (it.get("deadlineDate") or "")[:10], "fin_h": "", "docs": [], "duracion": "",
        })
    return out


def leer_euskadi(desde_iso, obtener=None):
    """Anuncios en plazo publicados desde el día de `desde_iso` (la API solo da fechas, sin hora)."""
    import json
    import urllib.parse
    obtener = obtener or _get
    d = _cuando(desde_iso) or (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1))
    dia = (d.date() - dt.timedelta(days=1)).isoformat()
    items, pag = [], 1
    while pag <= 20:
        q = urllib.parse.urlencode({"orderBy": "firstPublicationDate", "orderType": "DESC", "itemsOfPage": 50,
                                    "contract-procedure-status-id": 3, "publication-date.gt": dia, "currentPage": pag})
        datos = obtener(EUSKADI + "?" + q)
        if datos is None:
            return None
        j = json.loads(datos)
        lote = j.get("items") or []
        items.extend(lote)
        if len(lote) < 50 or not (j.get("_links") or {}).get("next"):
            break
        pag += 1
    return parsear_euskadi(items)


# ── Galicia directa: RSS de contratosdegalicia.gal (sin contratos menores; importe con IVA) ──
GALICIA = "https://www.contratosdegalicia.gal/rss/ultimas-publicacions.rss"


def parsear_galicia(xml_bytes):
    import html as _html
    raiz = ET.fromstring(xml_bytes)
    out = []
    for it in raiz.iter("item"):
        tit = (it.findtext("title") or "").strip()
        m = re.search(r"\s*-\s*ID:\s*(\d+)\s*$", tit)
        if not m:
            continue
        desc = _html.unescape(re.sub(r"<[^>]+>", " ", it.findtext("description") or ""))

        def campo(etq):
            r = re.search(etq + r":\s*(.+?)(?=\s{2,}|\s+[A-ZÁÉÍÓÚ][a-záéíóúñ ]+:|$)", desc)
            return r.group(1).strip() if r else ""
        # pubDate viene con el día y el mes en gallego («vie., 11 dic.»): la fecha se toma de la descripción
        fp = re.search(r"publicaci[oó]n na plataforma:\s*(\d{2})-(\d{2})-(\d{4})\s+(\d{2}:\d{2})", desc)
        pub = _hora_es(f"{fp.group(3)}-{fp.group(2)}-{fp.group(1)}T{fp.group(4)}:00") if fp else ""
        imp = campo("Importe").replace("€", "").replace(".", "").replace(",", ".").strip()
        try:
            sin_iva = f"{float(imp) / 1.21:.2f}"
        except ValueError:
            sin_iva = ""
        lim = re.search(r"l[ií]mite de presentaci[oó]n de ofertas:\s*(\d{2})-(\d{2})-(\d{4})\s+(\d{2}:\d{2})", desc)
        out.append({
            "id": "gal-" + m.group(1), "titulo": tit[:m.start()].strip(), "actualizado": pub,
            "url": f"https://www.contratosdegalicia.gal/licitacion?N={m.group(1)}", "expediente": m.group(1),
            "estado": "PUB" if "en curso" in campo("Estado").lower() else "OTRO",
            "organo": campo("Órgano de contratación"), "ciudad": "", "cp": "", "padres": ["Galicia"],
            "tipo": _tipo_nombre(campo("Tipo de contrato")), "importe": sin_iva, "importe_total": imp,
            "valor_estimado": "", "cpvs": [], "lugar": "ES11", "lugar_ciudad": "",
            "procedimiento": _proc_nombre(campo("Tipo de procedemento")),
            "fin": f"{lim.group(3)}-{lim.group(2)}-{lim.group(1)}" if lim else "",
            "fin_h": (lim.group(4) + ":00") if lim else "", "docs": [], "duracion": "",
        })
    return out


def leer_galicia(obtener=None):
    datos = (obtener or _get)(GALICIA)
    return None if datos is None else parsear_galicia(datos)


DIAS_RECORDATORIO = 7


def avisar_fuente_parada(estado, bot, marcas, prueba=False, ahora=None):
    """Un solo aviso cuando el canal del Estado se para (y un recordatorio por semana), y otro cuando vuelve.

    Las agregadas no avisan: Cataluña, Euskadi y Galicia se leen directamente; Madrid y Andalucía se citan en el aviso."""
    lic = estado.setdefault("licitaciones", {})
    ahora = ahora or dt.datetime.now(dt.timezone.utc)
    hoy = ahora.date()
    if fuente_parada(marcas.get("estado"), ahora):
        previo = lic.get("aviso_parada")
        if previo and (hoy - dt.date.fromisoformat(previo)).days < DIAS_RECORDATORIO:
            return None
        d = _cuando(marcas.get("estado"))
        t = ("⏸ <b>La Plataforma del Estado lleva sin volcar datos " + (f"desde el {d:%d/%m a las %H:%M}" if d else "un tiempo") +
             "</b>\nEs cosa suya, no del radar. En cuanto vuelva leeré todo lo atrasado y te avisaré de lo que encaje: "
             "no se pierde nada, aunque puede llegar con menos plazo.\n\n"
             "Cataluña, Euskadi y Galicia las sigo leyendo aparte. No te repetiré este aviso cada día.")
        print(t)
        if not prueba and bot.token and bot.subs:
            bot.texto_todos(t)
            lic["aviso_parada"] = hoy.isoformat()
        return t
    if not prueba and lic.pop("aviso_parada", None) and bot.token and bot.subs:
        bot.texto_todos("✅ La Plataforma del Estado vuelve a publicar. Ya he leído lo atrasado.")
    return None


def modo_historico(estado, bot, carpeta, prueba=False):
    """Carga los .zip mensuales (descargados a mano) y avisa de las que siguen en plazo."""
    cand = {}
    for z in sorted(glob.glob(f"{carpeta}/*.zip")):
        with zipfile.ZipFile(z) as zf:
            for nombre in sorted(zf.namelist()):
                if nombre.endswith(".atom"):
                    filtrar(parsear(zf.read(nombre))[0], cand)
        print("leído", z, len(cand), "candidatas")
    cand = seleccionar(cand, estado)
    cab = ("📚 <b>Licitaciones que ya estaban publicadas y en las que todavía os podéis presentar</b>: {n}. "
           "Van ordenadas por plazo, la más urgente primero. A partir de ahora solo te avisaré de las nuevas.")
    n = _avisar(estado, bot, cand, prueba, cab)
    print(f"histórico: {len(cand)} en plazo que encajan, {n} avisos")
