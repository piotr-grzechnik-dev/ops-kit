# Konfiguracja i źródła wartości

Skopiuj `compose/.env.example` do `compose/.env`. Wartości są danymi, nie kodem powłoki. Nie wykonuj `source compose/.env`. Format obsługuje `NAZWA=wartość`, komentarze w osobnych wierszach i pojedyncze cudzysłowy. Bez rozwijania innych zmiennych, wielowierszowych wartości i komentarzy na końcu wartości. Wszystkie 17 kluczy muszą pozostać w pliku.

| Zmienna | Co wpisać i skąd wziąć | Używana przez |
|---|---|---|
| `COMPOSE_PROJECT_NAME` | Unikalna nazwa klienta, np. `client-automation`. Małe litery, cyfry, myślnik. Wybierasz Ty. Nie zmieniaj po starcie: nazwa wskazuje wolumen i katalog kopii. | Compose, backup, restore, watchdog |
| `DOMAIN` | Pełna domena z panelu DNS, bez protokołu, ścieżki i portu. Rekord A wskazuje VPS. | n8n, Caddy |
| `TLS_EMAIL` | Działający adres administratora, kontakt dla certyfikatów. | Caddy |
| `TZ` | Strefa IANA, np. `Europe/Warsaw`. Lista: `timedatectl list-timezones`. | n8n |
| `N8N_IMAGE` | Tag oficjalnego obrazu n8n, początkowo z przykładu. Aktualizujesz świadomie po kopii i próbie odtworzenia. | Compose |
| `CADDY_IMAGE` | Tag oficjalnego Caddy, początkowo z przykładu. Nigdy `latest`. | Compose |
| `N8N_USER` | Login dodatkowej bramki Caddy. Wybierasz Ty. To nie konto właściciela aplikacji. | Caddy |
| `N8N_PASS` | Hash bcrypt otrzymany z `caddy hash-password`. Cały hash zapisz w pojedynczych cudzysłowach, by Compose zachował znaki `$`. Jawne hasło trzymaj tylko w menedżerze haseł. | Caddy |
| `N8N_ENCRYPTION_KEY` | Wynik `openssl rand -hex 32`, czyli 64 znaki hex. Zachowaj poza VPS. Nie zmieniaj w istniejącej instalacji. | n8n, backup, restore |
| `BACKUP_REMOTE` | Profil rclone typu `crypt` z katalogiem, np. `client-crypt:ops-kit`. Konfigurujesz przez `rclone config`. Skrypt dopisuje nazwę projektu. | backup, restore |
| `BACKUP_RCLONE_CONFIG` | Ścieżka do konfiguracji rclone, domyślnie `/root/.config/rclone/rclone.conf`. Prawa 600. W pliku są dostęp do magazynu i hasło crypt. | backup, restore |
| `BACKUP_KEEP` | Liczba kopii, np. `14`. Uzgodnij z klientem. Przy jednej kopii dziennie daje nominalnie 14 punktów dziennych; dodatkowe kopie też zużywają ten limit. | backup |
| `BACKUP_WORK_DIR` | Dedykowany katalog na VPS, domyślnie `/var/lib/ops-kit/backups`, prawa 700. Zapas co najmniej 6× rozmiar danych na snapshot, archiwum, odczyt kontrolny i rozpakowanie. | backup, restore |
| `WATCHDOG_STATE_DIR` | Dedykowany katalog liczników i blokady, `/var/lib/ops-kit/watchdog`, prawa 700. Jeden projekt na katalog. | watchdog |
| `WATCHDOG_FAILURES` | Próg kolejnych złych prób, domyślnie 3. Przy cronie co minutę restart następuje po około 3 nieudanych próbach. | watchdog |
| `WATCHDOG_COOLDOWN` | Minimalny czas między próbami restartu w sekundach, domyślnie 900. | watchdog |
| `ALERT_WEBHOOK_URL` | Opcjonalny adres HTTPS niezależnego odbiornika JSON `{"text":"..."}`. Puste wyłącza powiadomienia. Dla Telegrama wzór: `https://api.telegram.org/bot{{TELEGRAM_BOT_TOKEN}}/sendMessage?chat_id={{TELEGRAM_CHAT_ID}}`. Token z BotFather, chat_id z konfiguracji Twojego odbiorcy. Ogólny adres: `{{ALERT_WEBHOOK_URL}}`. | watchdog |

`{{CADDY_BCRYPT_HASH}}` i `{{N8N_ENCRYPTION_KEY}}` z pliku przykładowego trzeba zastąpić. Domeny `example.com` i adresy przykładowe nie są danymi klienta. Klucze dostawcy magazynu, nazwa bucketu i hasło crypt powstają w interaktywnym `rclone config`, poza repozytorium. Przykładowe `{{VPS_IP}}`, `{{ADMIN_CIDR}}`, `{{ARCHIVE_NAME}}` i `{{CLIENT_BUCKET}}` w instrukcjach oznaczają odpowiednio adres serwera, sieć administratora, nazwę z `BACKUP_OK` i prywatny bucket klienta.

Hasła rclone zapisane jako „obscured” są odwracalnie ukryte. To nie szyfrowanie pliku konfiguracyjnego. Ten zestaw używa konfiguracji rclone z prawami 600, bez interaktywnego hasła do całego pliku, żeby cron mógł działać. Zaszyfrowany sejf z kopią tej konfiguracji musi być niezależny od VPS. Nie dodawaj żadnego rzeczywistego `.env`, konfiguracji rclone ani archiwum do Git.

Walidacja przed startem:

```bash
chmod 600 compose/.env
bash scripts/check-env.sh --env compose/.env
docker compose --env-file compose/.env -f compose/docker-compose.yml config --quiet
```

`check-env.sh --dry-run` sprawdza jedynie składnię szablonu, nie gotowość sekretów. Nie używaj zwykłego `docker compose config` do raportu: drukuje rozwiniętą konfigurację, w tym sekrety. W tym repo używamy `--quiet`.
