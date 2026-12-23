"""Criterios del radar. Cambia aquí los rangos sin tocar el resto del código."""

# ── Vivienda propia en Mallorca ────────────────────────────────────────────
# Pisos: Palma y municipios pegados (≤ ~20 min del trabajo).
PISOS_MUNICIPIOS = [
    "palma-de-mallorca", "marratxi", "santa-maria-del-cami", "calvia",
    "puigpunyent", "bunyola", "esporles", "consell", "llucmajor",
]
# Casas / fincas: municipios a ≤ 30 min del trabajo (sin tráfico, OSRM).
CASAS_MUNICIPIOS = PISOS_MUNICIPIOS + [
    "santa-eugenia", "valldemossa", "binissalem", "alaro", "algaida",
    "andratx", "sencelles", "lloseta", "inca", "soller",
]

PRECIO_MIN = 150_000           # algo más barato y bueno también interesa
PRECIO_OBJETIVO = 250_000      # 3-dic-2026: hasta 250k
PRECIO_MAX = 250_000
PRECIO_MAX_REFORMAR = 135_000  # «a reformar» solo si está tirado de precio
M2_MIN = 60
HABITACIONES_MIN = 2
FOTOS_MIN = 5
FOTOS_POCAS = 3                # 21-dic-2026: con 3 o 4 fotos se avisa marcado (radar/repesca.py); con menos, se espera
PLANTA_MAX_SIN_ASCENSOR = 3    # hasta 3.º sin ascensor vale (mejor 2.º); 4.º o más → descartado

# Fotocasa Mallorca lo revisa ahora el Apps Script cada minuto (código en un repositorio privado).
# GitHub solo atiende /start y /stop de los bots; pon True para volver a avisar también desde aquí.
LOCAL_FOTOCASA = False

# Anuncios descartados a mano (id de fotocasa).
EXCLUIDOS = {
    "190939550",  # Indalecio Prieto, Son Gotleu: ya reservado (22-oct-2026)
}

# Hipoteca de referencia (BBVA + aval ICO, 100 %).
HIPOTECA_TIN = 2.40
HIPOTECA_ANOS = 30

# ── Inversión en toda España ──────────────────────────────────────────────
# Capitales y ciudades con rentabilidad alta según idealista (2T 2026) más
# algunas grandes para tener referencia. Slugs de fotocasa.
CIUDADES_INVERSION = [
    "jaen-capital", "murcia-capital", "zamora-capital", "huelva-capital",
    "lleida-capital", "castellon-de-la-plana-castello-de-la-plana", "segovia-capital",
    "almeria-capital", "ciudad-real-capital", "badajoz-capital",
    "caceres-capital", "leon-capital", "albacete-capital", "cordoba-capital",
    "cartagena", "elche-elx", "alicante-alacant", "zaragoza-capital",
    "valencia-capital", "sevilla-capital", "granada-capital", "valladolid-capital",
    # Galicia
    "ourense-capital", "lugo-capital", "a-coruna-capital", "vigo", "pontevedra-capital",
    "santiago-de-compostela", "ferrol",
    # Castilla y León
    "avila-capital", "ponferrada", "palencia-capital", "salamanca-capital", "burgos-capital", "soria-capital",
    # Castilla-La Mancha y Extremadura
    "cuenca-capital", "toledo-capital", "talavera-de-la-reina", "guadalajara-capital", "puertollano",
    "merida", "plasencia",
    # Aragón, Rioja, Navarra, norte
    "teruel-capital", "huesca-capital", "logrono", "pamplona-iruna", "oviedo", "gijon", "aviles",
    "santander", "torrelavega", "bilbao",
    # Andalucía
    "linares", "ubeda", "jerez-de-la-frontera", "algeciras", "cadiz-capital", "motril",
    # Levante y Cataluña
    "alcoy-alcoi", "elda", "lorca", "orihuela", "gandia", "tarragona-capital", "reus",
    "girona-capital", "sabadell", "terrassa", "manresa",
]  # Mallorca va por el otro bot
INV_PRECIO_MAX = 160_000
INV_M2_MIN = 45
INV_M2_MAX = 130
INV_RENTAB_MIN = 9.0           # % bruta mínima para avisar
INV_MAX_AVISOS_DIA = 50        # todas las nuevas que pasen los filtros (el usuario las quiere todas)
INV_FOTOS_MIN = 8
INV_RENTAB_MAX_CREIBLE = 16.0  # por encima, casi siempre hay trampa: se avisa solo si todo lo demás está perfecto
REFORMA_EUR_M2 = 550          # coste de reforma integral orientativo
COLCHON_EUR_M2 = 120          # si el estado no consta, se reserva algo para arreglos
GASTOS_ANUALES_PCT = 1.6       # IBI+comunidad+seguros+mantenimiento ≈ % del precio

# ── Casas de pueblo en Galicia (bot de Inversión) ────────────────────────
GAL_PRECIO_MIN = 15_000
GAL_PRECIO_MAX = 60_000
GAL_M2_MIN = 45
GAL_M2_MAX = 140               # casas más bien pequeñas
GAL_FOTOS_MIN = 8
GAL_MINUTOS_MAX = 30           # en coche a A Coruña, Santiago, Vigo, Pontevedra, Ourense, Lugo o Ferrol
GAL_EDIFICIOS_MIN = 4          # la casa y al menos 3 más a ≤150 m (si OpenStreetMap responde)
GAL_ESTADOS_BUENOS = {"Bien", "Muy bien", "Reformado", "Casi nuevo", "Nuevo", "En buen estado"}
GAL_REFORMA_INTERIOR_M2 = 300  # si por fuera está bien pero dentro hay que actualizar
GAL_RENTAB_MIN = 9.0
GAL_MAX_AVISOS_DIA = 50        # todas las nuevas que pasen los filtros

# ── Pisos baratos en el Camp de Tarragona (bot Tarragona) ────────────────
# Para alquilar o para reformar y vender; da igual que estén a reformar. Municipios en radar/tarragona.py.
TGN_PRECIO_MIN = 15_000        # por debajo casi siempre es trastero, parking o un % de la propiedad
TGN_PRECIO_MAX = 50_000
TGN_M2_MIN = 30
TGN_FOTOS_MIN = 4
TGN_ITP_GASTOS = 0.12          # ITP Cataluña 10 % + notaría/registro
TGN_REFORMA_LIGERA_M2 = 250    # si el estado es bueno: pintura, suelos, cocina/baño sencillos
TGN_DESCUENTO_VENTA = 0.90     # precio de venta real ≈ 90 % de la mediana de anuncios del barrio
TGN_GASTOS_VENTA = 0.06        # agencia + plusvalía municipal + gastos
TGN_M2_VENTA_MAX = 100         # para el precio de venta no se cuentan más de 100 m²
# Barrios a evitar además de los de zonas_marginales.json (ponent de Tarragona y barrios vulnerables de Reus).
TGN_ZONAS_EVITAR = {
    "tarragona-capital": ["riu clar", "la floresta", "icomar"],
    "reus": ["gaudi", "sol i vista", "mas pellicer", "juroca", "fortuny"],
}

# ── Fincas y solares para EDIFICAR una casa en Mallorca (bot Mallorca, 5-nov-2026) ──
FIN_PRECIO_MIN = 10_000        # por debajo suelen ser huertos, cuotas de un proindiviso o parkings
FIN_PRECIO_MAX = 100_000
FIN_URBANO_M2_MIN = 80         # solar entre medianeras más pequeño que sigue dando para una casa
FIN_URBANO_EUR_M2_MIN = 60     # por debajo es rústico aunque ponga «solar» (Petra 7.718 m² a 8 €/m²)
FIN_RUSTICO_M2_MIN = 14_000    # parcela mínima orientativa para vivienda en suelo rústico común (PTI Mallorca)
FIN_FOTOS_MIN = 3              # rústicas: mínimo; solares urbanos con 1-2 fotos se avisan marcados «pocas»
FIN_MINUTOS_MAX = 45           # en coche a tu trabajo (decisión del usuario 5-nov); de 30 a 45 va marcado «fuera de tus 30 min»
FIN_ITP = 0.08                 # un solar no tiene el ITP reducido de primera vivienda
FIN_GASTOS = 2_000             # notaría, registro, gestoría
FIN_CASA_M2 = 80               # casa industrializada (steel frame) de referencia, como en el informe del 22-oct
PER_PRECIO_TECHO = 20_000_000  # permutas: sin tope real (pisos.com exige uno en la dirección)
PER_FICHAS_POR_VUELTA = 60     # fichas nuevas de pisos.com leídas por pasada (su listado corta el texto)
FIN_CASA_EUR_M2 = 1_300        # ≈103.300 € la casa de 80 m² terminada con proyecto y licencia (informe 22-oct)
# A más de 45 min (OSRM, 5-nov-2026): para anuncios sin coordenadas, correos de idealista y subastas.
FIN_LEJOS = ["manacor", "porto cristo", "s'illot", "sillot", "cala millor", "cala morlanda", "santanyi", "santanyí",
             "cala d'or", "cala figuera", "cala santanyi", "s'alqueria blanca", "es llombards", "portopetro",
             "sant llorenç", "sant llorenc", "son carrió", "son carrio", "son servera", "cala bona", "artà", "arta",
             "colònia de sant pere", "colonia de sant pere", "capdepera", "cala ratjada", "cala rajada", "canyamel",
             "portocolom", "cala murada", "s'horta", "calonge", "escorca", "lluc", "sa calobra", "cala sant vicenç"]

# ── Pisos de bancos y ocupados (6-nov-2026, petición del usuario) ─────────
BAN_PRECIO_MIN = 40_000
OBN_PRECIO_MAX = 310_000        # obra nueva libre (también sobre plano): precio máximo; la protegida no tiene tope
COR_PUJA_MAX = 100_000         # subastas en A Coruña: la primera puja tiene que poder ser menor que esto
SUB_PISO_PRECIO_MIN = 15_000   # pisos en subasta: salen muy baratos; por debajo suelen ser garajes, trasteros o cuotas
BAN_PRECIO_MAX = 250_000   # 4-dic-2026: subido desde 200.000 a petición del usuario
BAN_M2_MIN = 35
BAN_MINUTOS_MAX = 45           # en coche a tu trabajo, como las fincas; de 30 a 45 va marcado
BAN_OCUPADO_DESCUENTO_MIN = 0.25  # un ocupado solo se avisa si su €/m² está ≥25 % por debajo de la mediana de la zona

# ── Radar subvenciones (9-nov-2026): ayudas públicas para una autónoma en Palma ──
# Fuente: API pública de la BDNS (infosubvenciones.es). Todos los textos se comparan sin tildes y en minúsculas.
SUB_DESDE = "2026-11-01"        # solo convocatorias recibidas en la BDNS desde esta fecha (fechaRecepcion)
SUB_HASTA = "2027-12-31"        # a partir del día siguiente el modo no hace nada
SUB_SOLAPE_DIAS = 4             # cada pasada vuelve a mirar los últimos días por si la BDNS publica con retraso
SUB_AVISO_DIAS = 3              # recordatorio cuando queden ≤3 días de plazo de una convocatoria ya avisada
SUB_UMBRAL = 3                  # puntos mínimos de encaje (fuerte = 2, suave = 1): un fuerte + un suave, o dos fuertes.
                                # Una clave fuerte en el TÍTULO basta sola. Dos suaves (p. ej. «internacionalización» + «pymes») no.
SUB_PAUSA = 0.4                 # segundos entre peticiones al detalle (cortesía con la API)
SUB_MAX_PAGINAS = 12            # tope de páginas de 500 del listado por pasada

# Geografía (listado): ESTADO siempre; AUTONOMICA solo Illes Balears; LOCAL/OTROS solo si el órgano es de Palma,
# del Consell de Mallorca o de un ente de toda Mallorca. Los ayuntamientos de otros municipios no pasan.
SUB_ORGANOS_MALLORCA = (r"\bpalma\b|\bmallorca\b|illes balears|islas baleares|\bbaleares\b|\bbalears\b|fundaci\w+ bit|"
                        r"camara\w* (oficial )?de comercio[^,;]{0,60}(mallorca|palma|baleares)|\bsoib\b")
SUB_ORGANOS_FUERA = r"menorca|eivissa|ibiza|formentera|\bmao\b|mahon|ciutadella|insular de (menorca|ibiza|eivissa|formentera)"
# Códigos de región del detalle que incluyen Mallorca (si el detalle lista regiones y ninguna es de estas, se descarta)
SUB_REGIONES_OK = ("ES", "ES5", "ES53", "ES532", "XXXX")

# Beneficiarios (detalle): categorías de la BDNS que admiten a una autónoma
SUB_BENEF_OK = ("pyme y personas fisicas que desarrollan actividad economica", "sin informacion especifica")
# Si la BDNS no dice quién puede pedirla, el título delata a las entidades que no son ella
SUB_SOLO_ENTIDADES = (r"entidades? (sin animo de lucro|locales|publicas)|ayuntamientos|universidades|asociaciones|"
                      r"fundaciones|centros (educativos|docentes|sanitarios)|comunidades de propietarios|corporaciones locales|"
                      r"cooperacion (al desarrollo|internacional)|consorcio|federaciones|entidades religiosas|clubes?")

# Tema. (etiqueta que se enseña, expresión sin tildes, puntos). Fuertes = 2, suaves = 1.
SUB_CLAVES = [
    ("digitalización", r"digitaliz|digitalitz|transformacion digital|transformacio digital", 2),
    ("inteligencia artificial", r"inteligencia artificial|intel.?ligencia artificial|\bia\b", 2),
    ("software / apps", r"software|programari|aplicaciones? (moviles?|informatic|web)|\bapps?\b|desarrollo de aplicaci", 2),
    ("I+D+i", r"\bi\s*\+\s*d|\bi\+d\+i\b|investigacion,? desarrollo|investigacio,? desenvolupament", 2),
    ("tecnología / TIC", r"\btics?\b|tecnologias? de la informacion|tecnologias? digitales|nuevas tecnologias|tecnologia|"
                         r"tecnologic|industria 4\.0|\bdeep ?tech|ciberseguridad|ciberseguretat|blockchain", 2),
    ("emprendimiento", r"emprendimiento|emprendedor|emprenedor|emprendiment|startups?|empresas? emergentes|"
                       r"empresas? de nueva creacion|nuevas empresas|nova creacio", 2),
    ("autónomos", r"\bautonomos?\b|trabajadoras? autonoma|trabajo autonomo|treball autonom|por cuenta propia|compte propi|"
                  r"trabajadores? autonom|persona(s)? fisicas? (que )?(desarroll|con actividad)", 2),
    ("inicio / cuota cero", r"cuota cero|tarifa plana|inicio de (la )?actividad|inici d.activitat|establecimiento como|"
                            r"capitalizacion|alta (en|como) (el )?(reta|autonomo)|consolidacion (de|del) (trabajo|empleo|negocio|proyecto)", 2),
    ("mujer emprendedora", r"mujeres? (emprendedora|empresaria|autonoma|profesional)|emprendedoras|empresarias|"
                           r"dona emprenedora|dones emprenedores|perspectiva de genero en (el )?(emprendimiento|empresa)", 2),
    ("audiovisual / animación", r"audiovisual|videojuego|videojoc|animacion|animacio|contenidos? digitales|continguts digitals|"
                                r"\b3d\b|realidad (virtual|aumentada)|efectos visuales|multimedia|esports|ciberdeporte|"
                                r"cine y|cinematograf|produccion (de )?(video|contenidos)", 2),
    ("industrias creativas", r"industrias? (culturales|creativas)|industries (culturals|creatives)|sector creativo|economia creativa", 2),
    ("comercio electrónico", r"comercio electronico|comerc electronic|venta online|tienda online|marketplace|e-?commerce", 2),
    ("innovación", r"innovacion|innovacio|innovador|innovadora|innovative|prototip|prueba de concepto", 1),
    ("digital", r"\bdigital|\bdigitals\b|\bonline\b|en linea|internet", 1),
    ("internacionalización", r"internacionaliz|exportaci|exporta(r|dor)|internacionalitz", 1),
    ("pymes / microempresas", r"\bpymes?\b|micropymes?|microempresas?|pequenas empresas|petita empresa|empresas de menos de", 1),
    ("empresa / negocio", r"proyectos? empresarial|plan de negocio|plan de empresa|creacion de empresas|creacio d.empreses|"
                          r"consolidacion|competitividad|competitivitat", 1),
    ("mujer", r"\bmujeres?\b|\bdones?\b|igualdad de oportunidades", 1),
    ("cultura / creación", r"creaci(on|o) (artistica|cultural|de contenidos)|artes visuales|artes (plasticas|escenicas)|"
                           r"\bcultural|\bcultura\b|creativ", 1),
    ("formación / capacitación", r"formacion (para|de) (emprendedor|autonom|empresari|profesional)|capacitacion digital|competencias digitales", 1),
]
# Sectores ajenos que se descartan SIEMPRE (título o detalle), aunque salga «digitalización» o «innovación»
SUB_EXCLUIR_DURO = (r"agricol|agrari|agricultur|ganader|pesca\b|pesquer|acuicult|forestal|silvic|apicult|fertilizante|"
                    r"desarrollo rural|\btaxis?\b|\bvtc\b|transporte (de viajeros|por carretera|escolar|publico)|vivienda|"
                    r"rehabilitacion (de )?(edificios|viviendas)|\bfeader\b|\bfeaga\b|ganado|vitivinic|olivar|aceite|"
                    r"danos? (por|causados)|catastrofe|incendio|\bdana\b|inundaci|plan renove|vehiculos? electricos?|"
                    r"fotovoltaic|rehabilitacion energetica|seguros agrarios|cooperacion (al desarrollo|internacional)|"
                    # Cine del ICAA (13-nov): es para productoras de cine inscritas, no para vídeo/3D por encargo
                    r"instituto de (la )?cinematografia|\bicaa\b|largometrajes?|cortometrajes?|"
                    r"distribucion (de )?(peliculas|largometrajes|cine)|salas de (cine|exhibicion)|festivales? de cine|"
                    r"obras? cinematografic|peliculas? cinematografic")
# Sectores ajenos «blandos»: solo se salvan con una clave del núcleo (ver SUB_NUCLEO) en el TÍTULO
SUB_EXCLUIR = (r"alquiler|hosteler|restauraci|\bclubes? deportiv|federacion(es)? deportiv|deportistas|deporte|feria|"
               r"participacion agrupada|misiones? comerciales?|pabellon|salon (internacional|profesional)|comercio minorista|"
               r"pequeno comercio|comercio local|bono consumo|autoconsumo|eficiencia energetica|turismo (rural|de interior)|"
               r"energia|energetic")
# Etiquetas de SUB_CLAVES que indican de verdad «lo mío» (autónoma, emprendedora, software/IA, audiovisual)
SUB_NUCLEO = ("autónomos", "emprendimiento", "inicio / cuota cero", "mujer emprendedora", "software / apps",
              "inteligencia artificial", "audiovisual / animación", "industrias creativas", "comercio electrónico")
