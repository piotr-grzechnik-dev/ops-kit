# Docker w 10 krokach na tym repo

Ćwicz na środowisku testowym. Polecenia start/stop zmieniają jego stan. W przykładach zakładamy katalog repo i uzupełniony `compose/.env`. Nie ucz się usuwania wolumenów na danych klienta.

## 1. Obraz: przepis na program

Otwórz `compose/docker-compose.yml`, znajdź `image`. Obraz zawiera program i jego środowisko. Tag wybiera wersję, digest identyfikuje konkretną zawartość. `docker image ls` pokazuje pobrane obrazy. `pull` pobiera obraz, ale nie uruchamia aplikacji. Wyjaśnij własnymi słowami, dlaczego repo nie używa `latest`.

## 2. Kontener: uruchomiony egzemplarz

`docker ps -a` pokazuje również zatrzymane kontenery. W Compose dwie usługi tworzą dwa osobne procesy środowiska: n8n i Caddy. `docker compose --env-file compose/.env -f compose/docker-compose.yml ps` pokazuje stan tego stosu. Zatrzymanie procesu nie oznacza skasowania jego danych.

## 3. Compose: jeden opis wspólnego startu

Przeczytaj sekcje `services`, `volumes`, `depends_on`. `up -d --wait` tworzy brakujące elementy i startuje usługi; po zmianie obrazu może odtworzyć kontener. `config --quiet` wykrywa błędy konfiguracji bez uruchomienia stosu. Sprawdź, co się stanie przy pustym `DOMAIN`, korzystając z oddzielnej kopii pliku `.env`.

## 4. Wolumen: dane niezależne od kontenera

Znajdź `n8n_data:/home/node/.n8n`. Lewa strona wskazuje nazwany wolumen, prawa katalog widoczny przez n8n. `docker volume ls` oraz `docker volume inspect client-automation_n8n_data` pokazują trwałe dane. `down` usuwa kontenery i sieć; `down -v` usuwa też wolumeny. Tego drugiego nie używaj na danych, które chcesz zachować.

## 5. Sieć: adres usługi i port publiczny

Caddy trafia do `n8n:5678` po wewnętrznej sieci Compose. Tylko `ports` wystawia usługę na hosta. Brak `ports` przy n8n jest zamierzony. Sprawdź `docker ps` i upewnij się, że 5678 nie jest mapowany publicznie. UFW nie zastępuje ostrożnego publikowania portów Dockera. Ruch wychodzący workflow nadal może docierać do dostawców; wewnętrzna sieć Compose nie oznacza blokady internetu.

## 6. Zmienne i sekrety: dwa różne etapy

Compose czyta `.env` i podstawia wartości w YAML; dopiero sekcja `environment` przekazuje wybrane zmienne do procesu w kontenerze. Nie każda zmienna `.env` trafia do n8n. Prześledź `BACKUP_KEEP` i `N8N_ENCRYPTION_KEY`. Zobacz, dlaczego bcrypt ma pojedyncze cudzysłowy. Używaj `config --quiet`, aby nie drukować sekretów. `.env` z prawami 600 nie jest sejfem, administrator hosta i tak ma do niego dostęp.

## 7. Zdrowie: proces działa czy usługa odpowiada?

Przeczytaj `healthcheck` w YAML. `/healthz/readiness` służy do sprawdzania gotowości aplikacji, w tym bazy. Kontener `running` może być `unhealthy`. `depends_on: service_healthy` porządkuje pierwszy start, ale nie naprawia późniejszych awarii. Znajdź w `scripts/ops.py` warunek trzech porażek i cooldown. Dlaczego restart co minutę mógłby pogorszyć awarię?

## 8. Logi i zasoby: najpierw obserwacja

Użyj `docker compose --env-file compose/.env -f compose/docker-compose.yml logs --tail 50 n8n` i `docker stats --no-stream`. Znajdź `mem_limit` i ograniczenie logów. Przepełnienie pamięci może zabić proces; sam restart nie usuwa przyczyny. Logi zawierają dane aplikacji, więc nie publikuj ich bez przeglądu. Porównaj stan procesu, gotowość HTTP i wynik realnego workflow, to trzy różne dowody.

## 9. Kopia to więcej niż tar

Przeczytaj funkcje `snapshot`, `package`, `backup` i `unpack`. SQLite może mieć najnowsze transakcje w WAL, poza głównym plikiem. Online backup API tworzy spójny obraz. Załączniki są w tej samej bazie; zwykły tar zmieniającego się katalogu nie daje tej gwarancji. Przejdź instrukcję ODTWARZANIE, zmierz czas i sprawdź załącznik. Wyjaśnij różnicę między hasłem crypt a kluczem n8n.

## 10. Aktualizacja i odpowiedzialność operatora

Na środowisku testowym zrób kopię, zanotuj wersje, zmień tag, wykonaj `pull` i `up -d --wait`, sprawdź zdrowie i workflow. Co zrobisz, jeśli nowa wersja zmieniła schemat bazy? Sam powrót do starego obrazu może nie wystarczyć. Ćwiczenie kończy się dopiero, gdy umiesz odtworzyć zgodny zestaw obrazu, konfiguracji i danych na pustej maszynie oraz wskazać, kto reaguje na brak nocnej kopii.

Po tych krokach wróć do WDROZENIE i spróbuj objaśnić każde polecenie bez czytania komentarza. Jeżeli nie umiesz, nie wykonuj go jeszcze u klienta.
