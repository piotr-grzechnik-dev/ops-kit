# Wdrożenie jednego klienta na Ubuntu 24.04

Cel: około 55 minut od gotowych dostępów do podstawowego odbioru. Rezerwuj więcej czasu na propagację DNS, aktualizacje systemu, duże obrazy, wybór magazynu i test realnych automatyzacji. Ten czas nie został zmierzony na VPS. Nie pomijaj testu odtworzenia, żeby zmieścić się w godzinie.

Zakres: świeży VPS, jeden klient, mały ruch, SQLite, załącznik do 16 MiB, dysk lokalny Dockera. Punkt wyjścia to 2 vCPU, 4 GB RAM i 40 GB SSD; dobierz zapas do załączników i historii. Bez zdalnego demona Docker, bez istniejących danych aplikacji i bez współdzielonego n8n dla kilku klientów. Instrukcja uruchamia usługi dopiero w kroku 5.

## 1. Dostępy i DNS, 5 min

Przygotuj: adres IP, konsolę awaryjną VPS, dostęp root przez SSH, własny klucz publiczny, domenę, skrzynkę administratora, menedżer haseł oraz prywatny magazyn kopii poza tym VPS. Przed zmianami upewnij się, że konsola dostawcy działa.

W DNS ustaw rekord A dla `DOMAIN` na adres VPS. Rekord AAAA dodaj tylko przy działającym IPv6. Usuń błędny AAAA. Jeśli używasz proxy DNS, na pierwszą konfigurację TLS ustaw bezpośredni DNS. W firewallu dostawcy dopuść TCP 80/443 z internetu oraz TCP 22 tylko ze swojego IP/sieci.

Na Macu, jeśli nie masz oddzielnego klucza dla klienta:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/ops_client
scp ~/.ssh/ops_client.pub root@{{VPS_IP}}:/root/deploy.pub
```

Ustaw hasło do klucza prywatnego. Na VPS trafia wyłącznie plik `.pub`. Sprawdź odcisk klucza hosta z konsoli dostawcy przed zaakceptowaniem pierwszego połączenia SSH.

## 2. Przenieś repo i przygotuj system, 12 min

Z katalogu zawierającego lokalne repo wyślij wyłącznie śledzone pliki ostatniego commita:

```bash
git -C ops-kit archive --format=tar HEAD | ssh root@{{VPS_IP}} 'mkdir -p /srv/ops-kit && tar -x -C /srv/ops-kit'
ssh root@{{VPS_IP}}
cd /srv/ops-kit
```

Alternatywnie po publikacji sklonuj repo do `/srv/ops-kit`. Nie kopiuj `.venv`, lokalnych konfiguracji ani cudzych danych. Wszystkie kolejne polecenia VPS wykonuj jako root z `/srv/ops-kit`, chyba że krok wyraźnie mówi inaczej.

Sprawdź `cat /etc/os-release`: wymagane Ubuntu 24.04. Sprawdź `printf '%s\n' "$SSH_CONNECTION"`: pierwszy adres to klient SSH. Dla pojedynczego IPv4 użyj `/32`, dla IPv6 `/128`. Wstaw to zamiast `{{ADMIN_CIDR}}`:

```bash
bash scripts/provision.sh --ssh-key /root/deploy.pub --ssh-cidr '{{ADMIN_CIDR}}' --timezone Europe/Warsaw --dry-run
bash scripts/provision.sh --ssh-key /root/deploy.pub --ssh-cidr '{{ADMIN_CIDR}}' --timezone Europe/Warsaw
```

Skrypt instaluje pakiety, Docker z oficjalnego repo, Compose, rclone, fail2ban, cron i aktualizacje bezpieczeństwa. Tworzy użytkownika `deploy`, ustawia SSH na klucze i dodaje reguły UFW. Nie usuwa innych reguł UFW ani istniejących kluczy. Grupa `docker` daje uprawnienia równoważne rootowi. Nie przydzielaj jej zwykłemu użytkownikowi klienta.

Z **drugiego okna terminala Maca** sprawdź:

```bash
ssh -i ~/.ssh/ops_client deploy@{{VPS_IP}} 'id && docker compose version'
```

Nie zamykaj pierwotnej sesji root przed tym testem. Na VPS sprawdź `ufw status verbose`, `systemctl is-active docker fail2ban cron`, `timedatectl` i `/usr/sbin/sshd -T`. Port SSH ma być 22, logowanie hasłem wyłączone. Jeśli system wymaga restartu (`/var/run/reboot-required`), zrób go teraz przez konsolę/SSH i ponownie sprawdź dostęp. To może wydłużyć harmonogram.

Ponów `provision.sh` z identycznymi argumentami. Oczekuj `Changes: 0`. Symulacja w testach to sprawdza; rzeczywisty wynik na Ubuntu zapisz w protokole odbioru. Przy zmianach sprawdź ich powód, nie ignoruj komunikatu.

## 3. Sekrety i ustawienia, 7 min

```bash
umask 077
cp compose/.env.example compose/.env
chmod 600 compose/.env
docker pull caddy:2.11.9
docker run --rm -it --entrypoint caddy caddy:2.11.9 hash-password
openssl rand -hex 32
nano compose/.env
```

Pierwsze interaktywne polecenie daje hash bcrypt hasła do bramki. Drugie generuje `N8N_ENCRYPTION_KEY`. Zapisz oba oryginalne sekrety w menedżerze haseł. Hash bcrypt w `.env` otocz pojedynczymi cudzysłowami. Nie wpisuj jawnego hasła w argumentach polecenia. Wypełnij pozostałe wartości według [tabeli](ZMIENNE.md). `N8N_USER/PASS` są kontem bramki Caddy; właściciela n8n utworzysz w przeglądarce.

Pozostaw dane binarne i dane wykonania w bazie. Nie przełączaj ich na pliki, nie dodawaj community nodes ani montowań z załącznikami bez nowego projektu kopii. Limit 16 MiB ogranicza koszt pamięci i rozmiar bazy. Przetestuj największy spodziewany dokument klienta.

## 4. Magazyn szyfrowanych kopii, 7 min

```bash
install -d -m 700 /root/.config/rclone
rclone config --config /root/.config/rclone/rclone.conf
chmod 600 /root/.config/rclone/rclone.conf
```

W interaktywnym konfiguratorze:

1. Dodaj profil `storage` odpowiedniego dostawcy (np. S3). Wpisz konto i klucze klienta z panelu dostawcy. Użyj osobnego prywatnego bucketu i uprawnień ograniczonych do niego: odczyt, zapis, listowanie, usuwanie dla retencji.
2. Dodaj profil `client-crypt` typu `crypt`. Jako zdalny katalog wybierz `storage:{{CLIENT_BUCKET}}/encrypted`. Wybierz standardowe szyfrowanie nazw plików i włącz szyfrowanie nazw katalogów. Nie wyłączaj szyfrowania treści.
3. Wygeneruj silne hasło crypt i dodatkową sól przez konfigurator. Zachowaj je poza VPS razem z konfiguracją rclone. Po utracie hasła crypt nie da się odzyskać kopii samym kluczem n8n.
4. W `.env` ustaw `BACKUP_REMOTE=client-crypt:ops-kit`. Utwórz katalog: `rclone --config /root/.config/rclone/rclone.conf mkdir client-crypt:ops-kit`. Potwierdź dostęp przez `rclone --config /root/.config/rclone/rclone.conf lsf client-crypt:ops-kit`.

Na magazynie włącz wersjonowanie lub uzgodnioną ochronę przed usunięciem. Skrypt nie gwarantuje odporności kopii na przejęcie VPS, bo VPS posiada klucz do ich usuwania. Retencja skryptu usuwa tylko własne nazwy archiwów w katalogu danego projektu i dopiero po odczycie kontrolnym nowej kopii.

## 5. Start i odbiór TLS, 8 min

```bash
bash scripts/check-env.sh --env compose/.env
docker compose --env-file compose/.env -f compose/docker-compose.yml config --quiet
docker compose --env-file compose/.env -f compose/docker-compose.yml pull
docker compose --env-file compose/.env -f compose/docker-compose.yml up -d --wait --wait-timeout 180
docker compose --env-file compose/.env -f compose/docker-compose.yml ps
```

Otwórz `https://TWOJA_DOMENA`. Sprawdź ważny certyfikat, bramkę Caddy, następnie ekran konfiguracji właściciela n8n. Utwórz silne osobne konto i włącz 2FA w ustawieniach konta. Sprawdź wylogowanie i ponowne logowanie. Jeśli potrzebujesz odzyskiwania hasła przez e-mail, konfiguracja SMTP jest osobnym zadaniem, nie ma jej w bazowym Compose.

Bez hasła panel ma zwracać 401. Po podaniu samego hasła bramki nadal wymagane jest konto n8n. Port 5678 nie może być dostępny z internetu. Docker może omijać UFW dla opublikowanych portów, dlatego w Compose nie ma mapowania 5678. Sprawdź także firewall dostawcy.

Przy problemie przeczytaj logi:

```bash
docker compose --env-file compose/.env -f compose/docker-compose.yml logs --tail 80 caddy
docker compose --env-file compose/.env -f compose/docker-compose.yml logs --tail 80 n8n
```

Nie publikuj całych logów: sam n8n lub workflow może zawierać dane klienta. Błędy TLS zwykle wymagają sprawdzenia A/AAAA, portów 80/443 i aktualnego DNS. Nie usuwaj wolumenów w ramach diagnozy. Dane certyfikatów Caddy są trwałe między restartami.

## 6. Workflow próbny, kopia i odtworzenie, 10 min

Najpierw utwórz ręcznie uruchamiany workflow z nieszkodliwym wynikiem oraz załącznikiem testowym. Zapisz go, uruchom ręcznie, sprawdź wynik. Dopiero potem importuj wybrany szablon Starter Kitu. Uzupełnij jego dane dostępowe w interfejsie, zatwierdzenia, odbiorcę testowego i zasady prywatności. Nie publikuj jeszcze wysyłek do rzeczywistych klientów.

Ścieżki `/webhook/`, `/webhook-waiting/`, `/form/` i `/form-waiting/` są publiczne, aby formularze i akceptacje działały. Muszą mieć własne ograniczenia: uwierzytelnienie lub nieprzewidywalny identyfikator akceptacji, walidację, limity danych i ochronę przed ponowieniem. Zewnętrzny publiczny czat wymaga limitowania żądań. Bramka panelu nie zabezpiecza tych ścieżek.

```bash
bash scripts/backup.sh --env compose/.env --dry-run
bash scripts/backup.sh --env compose/.env
```

Oczekuj `BACKUP_OK nazwa.tar.gz`. Kopia nie zatrzymuje n8n. Skrypt weryfikuje zapis przez pełne pobranie i porównanie. Nazwę oraz czas zachowaj w protokole. Sprawdź stan `healthy` po kopii i obecność zaszyfrowanych plików w panelu magazynu. Wykonaj [próbę odtworzenia](ODTWARZANIE.md) na osobnym pustym środowisku. To może przekroczyć 10 minut przy większej bazie, ale jest warunkiem przekazania.

## 7. Watchdog i harmonogram, 6 min

```bash
bash scripts/watchdog.sh --env compose/.env --dry-run
bash scripts/watchdog.sh --env compose/.env
```

Przy sprawnej usłudze oczekuj `health=healthy action=none`. Skrypt nie uruchamia celowo zatrzymanego kontenera. Przy trzech kolejnych złych próbach restartuje tylko n8n, z co najmniej 15 minutami między próbami. Awaria Dockera, całego VPS, Caddy lub DNS wymaga oddzielnego monitoringu zewnętrznego.

Jeśli ustawisz `ALERT_WEBHOOK_URL`, wybierz odbiornik niezależny od tego n8n. Wyślij własny test po uzgodnieniu odbiorcy, potwierdź dostarczenie. Puste pole oznacza brak alertów. Skrypt nie powtarza bez końca niedostarczonego powiadomienia, zapisze błąd w logu crona. Alert nie może być jedyną kontrolą kopii.

Jako root uruchom `crontab -e` i dodaj **jeden raz** poniższe wpisy. Sprawdź wcześniej `crontab -l`, aby uniknąć duplikatów. Cron działa w strefie hosta ustawionej podczas provisioningu:

```cron
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
15 2 * * * /bin/bash /srv/ops-kit/scripts/backup.sh --env /srv/ops-kit/compose/.env 2>&1 | /usr/bin/logger -t ops-kit-backup
* * * * * /bin/bash /srv/ops-kit/scripts/watchdog.sh --env /srv/ops-kit/compose/.env 2>&1 | /usr/bin/logger -t ops-kit-watchdog
```

Kontrola logów: `journalctl -t ops-kit-backup -t ops-kit-watchdog --since today`. Potwierdź pierwszy zaplanowany `BACKUP_OK`. Codziennie kontroluj świeżość kopii lub dodaj zewnętrzny monitor braku sukcesu. Logger rejestruje komunikaty, ale nie jest usługą alarmowania o awarii crona. Ustal retencję journald na VPS i alert wykorzystania dysku. Wypełnij [checklistę przekazania](CHECKLISTA_PRZEKAZANIA.md).

## Aktualizacja i przerwa serwisowa

Przed aktualizacją: kopia z `BACKUP_OK`, próba odtworzenia, zapis dotychczasowych tagów oraz czas serwisowy uzgodniony z klientem. Zmień konkretny tag w `.env`, wykonaj `pull`, `up -d --wait`, sprawdź logowanie i testowy workflow. Aktualizacja może migrować bazę. Cofnięcie samego obrazu nie jest bezpiecznym rollbackiem bazy; odtwórz zgodną kopię na świeżym stosie według instrukcji. Nie używaj automatycznego aktualizatora kontenerów.

Przerwa: `docker compose --env-file compose/.env -f compose/docker-compose.yml stop`. Watchdog pozostawi zatrzymaną usługę. Wznowienie przez `up -d --wait`. Usunięcie kontenerów przez `down` zachowuje wolumeny; **nie dodawaj `-v`**, jeśli chcesz zachować dane.
