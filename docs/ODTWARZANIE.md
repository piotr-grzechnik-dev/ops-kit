# Próba odtworzenia i odzyskanie po awarii

Próbę wykonuj na osobnym, świeżym VPS z Ubuntu 24.04 albo na dedykowanej pustej maszynie z lokalnym Dockerem. Nie na wolumenie pracującego klienta. Skrypt odmówi, jeśli do docelowego wolumenu jest podłączony jakikolwiek kontener, również zatrzymany. Przy awarii najpierw ustal, że stary serwer nie wznowi automatyzacji równolegle.

## Przygotowanie

1. Wykonaj provisioning nowej maszyny według WDROZENIE, ale **nie uruchamiaj `compose up`**.
2. Skopiuj repo do `/srv/ops-kit`. Odzyskaj konfigurację rclone z sejfu, zapisz ją z prawami 600. Magazyn musi być dostępny, hasło crypt i ewentualna sól muszą być oryginalne.
3. Utwórz `compose/.env` z szablonu i wypełnij wszystkie pola. `COMPOSE_PROJECT_NAME` oraz `N8N_ENCRYPTION_KEY` muszą odpowiadać kopii. Weź klucz z menedżera haseł, nie generuj nowego. Pozostałe wartości mają opisy w ZMIENNE.
4. Znajdź nazwę archiwum w logu `BACKUP_OK` lub przez `rclone --config /root/.config/rclone/rclone.conf lsf client-crypt:ops-kit/client-automation`. Dostosuj obie nazwy do konfiguracji klienta. Na dysku powinno być przynajmniej 6× więcej miejsca niż rozmiar danych.

## Odtworzenie bez startu usług

Jako root w `/srv/ops-kit`:

```bash
bash scripts/restore.sh --env compose/.env --archive '{{ARCHIVE_NAME}}' --config-out /root/restored-config --dry-run
bash scripts/restore.sh --env compose/.env --archive '{{ARCHIVE_NAME}}' --config-out /root/restored-config
```

Podaj pełną nazwę `ops-kit-...tar.gz`, bez ścieżki. Oczekuj `RESTORE_OK changes=1; services remain stopped`. Skrypt odszyfrowuje przez rclone, sprawdza archiwum, manifest oraz SQLite, tworzy pusty nazwany wolumen i kopiuje dane. Dane n8n otrzymują UID/GID 1000. Konfiguracja jest oddzielnie w `/root/restored-config`, z prawami 600. Certyfikaty Caddy nie są w archiwum; po właściwym starcie zostaną wydane ponownie, z uwzględnieniem limitów dostawcy certyfikatów.

Drugie identyczne polecenie, przed uruchomieniem n8n lub zmianą danych, powinno dać `changes=0`. Jeśli zawartość się różni, skrypt nie nadpisze jej. Po przerwaniu kopiowania możesz mieć częściowy, nieuruchomiony wolumen. Zachowaj go do diagnozy i ponów na nowym pustym środowisku; skrypt nie usuwa automatycznie częściowych danych.

## Odbiór kopii bez wysyłek do klientów

Porównaj zapisane tagi i konfigurację. Dopiero po przeczytaniu plików skopiuj odtworzone `docker-compose.yml`, `Caddyfile` i `.env` do katalogu `compose`. W kopii testowej zmień domenę na testową i ustaw poprawne lokalne ścieżki rclone. Zachowaj oryginalny klucz n8n.

Pobierz dokładny obraz n8n wskazany w odzyskanej konfiguracji. Przykład poniżej używa początkowych wartości; zamień nazwę wolumenu i tag, jeśli kopia ma inne:

```bash
docker pull docker.n8n.io/n8nio/n8n:3.6.8
docker run --rm --network none --user 1000:1000 \
  --env-file compose/.env \
  --mount type=volume,source=client-automation_n8n_data,target=/home/node/.n8n \
  --entrypoint n8n docker.n8n.io/n8nio/n8n:3.6.8 \
  export:workflow --all --output=/tmp/workflows.json
```

Kontener ma wyłączoną sieć i uruchamia tylko polecenie administracyjne, nie harmonogram workflow. Wynik eksportu pozostaje wewnątrz jednorazowego kontenera i znika po jego usunięciu. Sprawdź kod zakończenia i oczekiwaną liczbę workflow w komunikacie n8n. Do testu interfejsu, **tylko na tej kopii**, najpierw wyłącz publikację workflow:

```bash
docker run --rm --network none --user 1000:1000 \
  --env-file compose/.env \
  --mount type=volume,source=client-automation_n8n_data,target=/home/node/.n8n \
  --entrypoint n8n docker.n8n.io/n8nio/n8n:3.6.8 \
  unpublish:workflow --all
```

Potem uruchom stos z testową domeną, sprawdź logowanie, obecność workflow, historii i załącznika testowego. Uruchom wyłącznie ręczny workflow na testowym odbiorcy. Sprawdź odczyt zapisanych danych dostępowych w kontrolowanym połączeniu, bez wysyłania prawdziwych ofert lub wiadomości. Wyłączenie publikacji modyfikuje kopię i dlatego kolejny restore do tego samego wolumenu będzie odmówiony. Nie wykonuj tego na jedynej kopii produkcyjnej.

Zapisz datę, nazwę archiwum, czas odzyskania, liczby workflow, wynik testu załącznika i danych dostępowych. Sam napis `RESTORE_OK` potwierdza integralność odtworzenia plików, nie poprawność automatyzacji klienta.

## Właściwe wznowienie usługi

Przy odtwarzaniu produkcji nie publikuj workflow zbiorczo. Po zakończeniu odbioru upewnij się, że stary stos jest zatrzymany, DNS wskazuje właściwy serwer, a przerwane wykonania zostały sprawdzone. Operacja mogła już wysłać maila przed awarią. Przywracaj workflow pojedynczo, uzgadniając oczekujące akcje z właścicielem firmy. Nie ma gwarancji dokładnie jednokrotnego wykonania zewnętrznych skutków tylko dzięki kopii bazy.

Ograniczenia: kopia nie obejmuje danych w zewnętrznych usługach, plików montowanych poza wolumenem, pamięci trwających procesów ani historii systemowych logów. Skrypt nie robi migracji między wersjami aplikacji. RPO to okres od ostatniej poprawnej kopii; czas odzyskania trzeba zmierzyć na realnym środowisku.

Podstawa poleceń: [oficjalny CLI n8n](https://docs.n8n.io/hosting/cli-commands/). Ich działanie na właściwym obrazie jest częścią testu na VPS, nie zostało potwierdzone lokalnym Dockerem podczas budowy tego repo.
