# Neu da
Meldet neue Releases deiner Künstler. Läuft zweimal täglich über GitHub Actions, Daten von Deezer, Nachrichten über Telegram.

1. Settings > Secrets and variables > Actions: `TELEGRAM_TOKEN` (von @BotFather) und `TELEGRAM_CHAT` (deine Chat-Nummer) anlegen. Fehlt die Nummer, schickt der Bot sie dir beim nächsten Testlauf, wenn du ihm vorher geschrieben hast.
2. Settings > Pages: Branch `main`, Ordner `/ (root)`
3. Actions > Neue Songs suchen > Run workflow
