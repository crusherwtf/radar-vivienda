# Radar Vivienda

Avisa por Telegram de:
- **Pisos** en Palma y alrededores y **casas** a ≤30 min del trabajo (150–230k, ≥70 m², sin ocupados/subastas/nuda propiedad, sin 3.º+ sin ascensor, «a reformar» solo ≤135k). 
- (Quitados el 22-nov-2026: «Inversión España» y «Radar Tarragona». Solo queda Mallorca.)

Criterios en `radar/config.py`. Para descartar un anuncio concreto, añade su id de fotocasa a `EXCLUIDOS`.

Bot de Telegram: escribe `/start` para recibir avisos, `/stop` para dejar de recibirlos, `/estado` para comprobar que funciona.
Secretos (Settings → Secrets and variables → Actions): `TELEGRAM_TOKEN`, `TELEGRAM_TOKEN_LICITACIONES`, `TELEGRAM_TOKEN_SUBVENCIONES`, `RADAR_CHATS` (a quién se avisa) y `RADAR_ORIGEN` (punto desde el que se miden las distancias).

**Repositorio público: nada de nombres, direcciones, identificadores ni claves en el código, el estado o los registros.**

Fuente: fotocasa (idealista bloquea los servidores; para idealista usa sus alertas en la app).

## Fincas con permuta (24-nov-2026)

`radar/permutas.py`, dentro del paso de fincas (cada 3 h): solares y fincas para edificar en Mallorca cuyo dueño admite
permuta (cambiar el suelo por obra), **sin tope de precio ni de distancia**. Lee fotocasa (todos los terrenos),
pisos.com (ficha de cada anuncio nuevo, 60 por pasada) y milanuncios («permuta» en Baleares, sin los «busco»).
Idealista no se deja leer: va por el Apps Script con una búsqueda guardada cuyo nombre contenga «FINCAS PERMUTA»
(terrenos de Mallorca sin precio máximo); solo pasan los anuncios cuyo texto hable de permuta.

## Subastas en A Coruña (3-dic-2026)

Viviendas de la provincia de A Coruña en el Portal de Subastas cuya primera puja puede ser menor de 100.000 €
(`COR_PUJA_MAX`); «sin puja mínima» también entra. Van al bot de Mallorca, dentro de `radar/subastas.py`.

Pruebas: `python3 -m unittest discover tests` (el hook de `.githooks` las pasa antes de cada commit).

## Obra nueva (4-dic-2026)

`python3 -m radar.main obranueva`: promociones de toda Mallorca en fotocasa, un aviso por promoción. Libres hasta
`OBN_PRECIO_MAX` (310.000 €), también sobre plano publicados como anuncio normal; protegidas y de precio limitado, sin tope. También mira el boletín balear.
Idealista: búsqueda guardada «RADAR Mallorca OBRA NUEVA hasta 400k» → Apps Script.

Repartos del instituto balear de la vivienda (4-dic-2026): dentro del mismo paso, avisa cuando aparece una convocatoria
nueva en la web de «procesos de adjudicación en curso» o un anuncio de adjudicación del instituto en el boletín.

## Subastas de la Seguridad Social (16-dic-2026)

No salen en el Portal de Subastas. `radar/seguridad_social.py` (dentro del paso de subastas) lee el buscador de bienes
embargados de w6.seg-social.es y los inmuebles propios anunciados en el boletín estatal. Avisa si no se vende la
propiedad entera. Solo Mallorca.

## Repesca de pisos (21-dic-2026)

`radar/repesca.py`, cada 2 h: pisos normales de pisos.com, pisos antiguos que bajan de precio hasta el rango y anuncios
publicados con pocas fotos que luego las añaden (con tres o cuatro avisa ya, marcado «pocas fotos»). El Apps Script solo ve la primera página de fotocasa y no los pillaba.
No repite lo que él ya manda. Si una fuente lleva unas doce horas sin responder, avisa una vez por Telegram.
