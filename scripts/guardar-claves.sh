#!/bin/bash
# Pide en ventanas del Mac las claves de los bots y las guarda como secretos de GitHub. No las escribe en ningún sitio.
# Uso: bash scripts/guardar-claves.sh usuario/repositorio
REPO=$1; USADOS=" "
pedir() {  # secreto, nombre para la persona, palabra obligatoria en el nombre del bot
  local aviso="" token nombre texto
  while :; do
    texto=$(osascript - "$aviso" "$2" <<'FIN'
on run argv
  tell current application to activate
  set r to display dialog (item 1 of argv) & "Clave del bot de " & (item 2 of argv) & "." & return & return & "En Telegram abre @BotFather, escribe /mybots, elige ese bot, pulsa «API Token» y copia la clave. Pégala aquí (Cmd+V)." default answer "" with hidden answer with title "Radar: clave de " & (item 2 of argv) buttons {"Cancelar", "Guardar"} default button "Guardar" cancel button "Cancelar"
  return text returned of r
end run
FIN
) || { echo "Cancelado en $2"; exit 1; }
    token=$(printf '%s' "$texto" | grep -oE '[0-9]{6,}:[A-Za-z0-9_-]{30,}' | head -1); texto=""
    [ -n "$token" ] || { aviso="Eso no parece una clave: son números, dos puntos y muchas letras. "; continue; }
    nombre=$(printf 'url = "https://api.telegram.org/bot%s/getMe"\n' "$token" | curl -s -m 20 -K - | python3 -c 'import json,sys; print(json.load(sys.stdin).get("result",{}).get("username",""))' 2>/dev/null)
    [ -n "$nombre" ] || { aviso="Telegram no reconoce esa clave. Cópiala otra vez. "; continue; }
    case "$USADOS" in *" $nombre "*) aviso="Esa es la clave de $nombre, que ya está puesta. "; continue;; esac
    if [ -n "$3" ] && ! printf '%s' "$nombre" | grep -qi "$3"; then aviso="Esa clave es de $nombre, no del bot de $2. "; continue; fi
    if [ -z "$3" ]; then
      osascript -e "tell current application to activate" -e "display dialog \"La clave es del bot $nombre. ¿Es el de $2?\" with title \"Comprobación\" buttons {\"No\", \"Sí\"} default button \"Sí\" cancel button \"No\"" >/dev/null 2>&1 || { aviso="Vale, pega la buena. "; continue; }
    fi
    printf '%s' "$token" | gh secret set "$1" -R "$REPO" >/dev/null || { echo "GitHub no ha aceptado $1"; exit 1; }
    USADOS="$USADOS$nombre "; echo "✅ $1 guardada ($nombre)"; return
  done
}
pedir TELEGRAM_TOKEN "pisos de Mallorca" mallorca
pedir TELEGRAM_TOKEN_LICITACIONES "licitaciones" ""
pedir TELEGRAM_TOKEN_SUBVENCIONES "subvenciones" ""
osascript -e 'display notification "Las tres claves están guardadas." with title "Radar"' >/dev/null 2>&1
