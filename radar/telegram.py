"""Avisos por Telegram. El repositorio es público: a quién se avisa va en el secreto RADAR_CHATS
({"mallorca": [id, …], "licitaciones": […], …}) y nunca se escribe en el estado. Hay cinco bots (cinco chats distintos):
  - Mallorca     → secreto TELEGRAM_TOKEN
  - Inversión    → secreto TELEGRAM_TOKEN_INVERSION (si falta, se usa el de Mallorca)
  - Licitaciones → secreto TELEGRAM_TOKEN_LICITACIONES (si falta, no se envía nada)
  - Tarragona    → secreto TELEGRAM_TOKEN_TARRAGONA (si falta, no se envía nada)
  - Subvenciones → secreto TELEGRAM_TOKEN_SUBVENCIONES (si falta, no se envía nada)
/stop deja de avisar a quien lo escribe y /start lo reactiva; quien no está en el secreto no recibe nada."""
import json
import os
import urllib.request

BIENVENIDA = {
    "mallorca": "✅ Conectado al <b>Radar Mallorca</b>. Te avisaré de pisos en Palma y alrededores y casas a ≤30 min "
                "que encajen contigo, y de las subastas de viviendas de Mallorca (juzgados, Hacienda, ATIB, ayuntamientos y "
                "Seguridad Social), y de solares donde edificar una casa por ≤100.000 € en toda Mallorca. /stop para dejar de recibir avisos, /estado para comprobar que funciono.",
    "inversion": "✅ Conectado al <b>Radar Inversión España</b>. Una vez al día te paso los mejores chollos para "
                 "alquilar fuera de Mallorca. /stop para dejar de recibir avisos, /estado para comprobar que funciono.",
    "licitaciones": "✅ Conectado al <b>Radar Licitaciones</b>. Te avisaré de los contratos públicos de Mallorca y el "
                    "Govern balear (webs, apps, IA, software, diseño, vídeo, comunicación…) y de toda España los que se "
                    "pueden hacer a distancia (de cualquier importe, sin ENS medio), a los que todavía os podéis presentar. /stop para dejar de recibir avisos, /estado para comprobar que funciono.",
    "tarragona": "✅ Conectado al <b>Radar Tarragona</b>. Te avisaré de pisos de hasta 50.000 € en Tarragona, Reus y la "
                 "costa cercana (sin okupas, subastas ni barrios conflictivos), con lo que darían alquilados o "
                 "reformados y vendidos. Ahora te mando lo que hay. /stop para dejar de recibir avisos, /estado para comprobar que funciono.",
    "subvenciones": "✅ Conectado al <b>Radar Subvenciones</b>. Te avisaré de las ayudas públicas (estatales, del Govern balear, "
                    "del Consell de Mallorca y de Palma) a las que puede optar una autónoma en Mallorca con apps, software, IA, "
                    "3D, vídeo y contenidos digitales: digitalización, innovación, emprendimiento, mujer emprendedora, "
                    "cuota cero… Solo las que siguen abiertas o están a punto de abrir, y un recordatorio 3 días antes de que "
                    "cierre el plazo. /stop para dejar de recibir avisos, /estado para comprobar que funciono.",
}


class Bot:
    def __init__(self, canal):
        self.canal = canal
        if canal in ("licitaciones", "tarragona", "subvenciones"):
            self.token = os.environ.get(f"TELEGRAM_TOKEN_{canal.upper()}", "")
        else:
            tok = os.environ.get("TELEGRAM_TOKEN_INVERSION") if canal == "inversion" else None
            self.token = tok or os.environ.get("TELEGRAM_TOKEN", "")
        self.api = f"https://api.telegram.org/bot{self.token}"
        self.subs = []

    def _post(self, metodo, datos):
        if not self.token:
            print(f"[telegram:{self.canal}] sin token; no se envía", metodo)
            return None
        req = urllib.request.Request(f"{self.api}/{metodo}", data=json.dumps(datos).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            return json.load(urllib.request.urlopen(req, timeout=30))
        except urllib.error.HTTPError as e:
            print(f"[telegram:{self.canal}] error", metodo, e.code, e.read()[:200])
        except Exception as e:  # noqa: BLE001
            print(f"[telegram:{self.canal}] error", metodo, e)
        return None

    def actualizar_suscriptores(self, estado):
        """Lee /start, /stop y /estado pendientes. En el estado solo quedan el puntero y la posición de quien se dio de baja."""
        b = estado.setdefault("bots", {}).setdefault(self.canal, {"offset": 0})
        if not self.token:
            self.subs = []
            return self.subs
        chats = json.loads(os.environ.get("RADAR_CHATS") or "{}").get(self.canal, [])
        bajas = set(b.get("bajas", []))
        r = self._post("getUpdates", {"offset": b["offset"], "timeout": 0, "allowed_updates": ["message"]}) or {}
        for u in r.get("result", []):
            b["offset"] = u["update_id"] + 1
            msg = u.get("message") or {}
            chat = (msg.get("chat") or {}).get("id")
            texto = (msg.get("text") or "").strip().lower()
            if chat not in chats:
                continue
            i = chats.index(chat)
            if texto.startswith("/stop"):
                bajas.add(i)
                self.texto(chat, "Avisos desactivados. Escribe /start para volver.")
            elif texto.startswith("/estado"):
                self.texto(chat, f"🟢 Funcionando. Anuncios revisados en total: {len(estado.get('vistos', {}))}.")
            elif i in bajas or texto.startswith("/start"):
                bajas.discard(i)
                self.texto(chat, BIENVENIDA[self.canal])
        b["bajas"] = sorted(bajas)
        self.subs = [c for i, c in enumerate(chats) if i not in bajas]
        return self.subs

    def texto(self, chat, texto):
        return self._post("sendMessage", {"chat_id": chat, "text": texto, "parse_mode": "HTML",
                                          "disable_web_page_preview": True})

    def texto_todos(self, texto):
        for c in self.subs:
            self.texto(c, texto)

    def anuncio(self, texto, url, foto=None, boton="Ver anuncio"):
        teclado = {"inline_keyboard": [[{"text": boton, "url": url}]]}
        for chat in self.subs:
            if foto:
                r = self._post("sendPhoto", {"chat_id": chat, "photo": foto, "caption": texto[:1020],
                                             "parse_mode": "HTML", "reply_markup": teclado})
                if r and r.get("ok"):
                    continue
            self._post("sendMessage", {"chat_id": chat, "text": texto, "parse_mode": "HTML",
                                       "reply_markup": teclado})
