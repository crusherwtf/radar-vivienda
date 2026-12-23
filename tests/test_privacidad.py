"""El repositorio es público: a quién se avisa no puede acabar en el estado."""
import json
import os
import unittest
from unittest import mock

from radar import telegram as T


class Privacidad(unittest.TestCase):
    def test_los_chats_salen_del_secreto_y_no_del_estado(self):
        def mensaje(n, chat, texto):
            return {"update_id": n, "message": {"chat": {"id": chat}, "text": texto}}
        env = {"TELEGRAM_TOKEN": "x", "RADAR_CHATS": json.dumps({"mallorca": [111222333, 444555666]})}
        estado = {}
        with mock.patch.dict(os.environ, env):
            bot = T.Bot("mallorca")
            with mock.patch.object(bot, "_post", return_value={"result": [mensaje(1, 444555666, "/stop"), mensaje(2, 999888777, "/start")]}):
                self.assertEqual(bot.actualizar_suscriptores(estado), [111222333])
            with mock.patch.object(bot, "_post", return_value={"result": [mensaje(3, 444555666, "/start")]}):
                self.assertEqual(bot.actualizar_suscriptores(estado), [111222333, 444555666])
        for chat in ("111222333", "444555666", "999888777"):
            self.assertNotIn(chat, json.dumps(estado))

    def test_sin_clave_no_hay_a_quien_avisar(self):
        with mock.patch.dict(os.environ, {"TELEGRAM_TOKEN": "", "RADAR_CHATS": '{"mallorca": [1]}'}):
            self.assertEqual(T.Bot("mallorca").actualizar_suscriptores({}), [])


if __name__ == "__main__":
    unittest.main()
