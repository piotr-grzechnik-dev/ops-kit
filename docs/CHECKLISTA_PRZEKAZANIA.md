# Przekazanie wdrożenia klientowi

Klient: __________  Domena: __________  Data: __________  Wdrożył: __________

## Dostępy i odpowiedzialność

- [ ] Konto VPS, DNS i magazyn kopii należą do uzgodnionego właściciela. Klient zna koszty cykliczne.
- [ ] Klucze administratora i dostęp awaryjny są sprawdzone. `deploy` ma dostęp root-equivalent przez Docker, klient biznesowy go nie potrzebuje.
- [ ] Bramka Caddy i konto właściciela n8n mają osobne silne hasła. 2FA włączone, kody odzyskiwania w sejfie.
- [ ] Oryginalny `N8N_ENCRYPTION_KEY`, konfiguracja rclone i hasło crypt są zachowane poza serwerem.
- [ ] Uzgodniono zasady dostępów dostawców i licencji n8n dla tego wdrożenia.

## Stan techniczny

- [ ] Drugie wykonanie provisioningu: `Changes: 0`. Wynik zapisany.
- [ ] SSH na klucz działa, hasła SSH wyłączone, fail2ban/cron/Docker działają.
- [ ] UFW i firewall dostawcy sprawdzone, tylko 80/443 publicznie i ograniczony SSH. Port 5678 niedostępny z internetu.
- [ ] Certyfikat ważny; wejście do panelu wymaga obu warstw logowania.
- [ ] Oba kontenery działają, n8n jest healthy, logi nie pokazują ciągłych błędów.
- [ ] Kopia testowa zakończona `BACKUP_OK`; pierwszy zaplanowany backup też sprawdzony.
- [ ] Odtworzenie na oddzielnej maszynie: workflow, załącznik, historia, dostęp do poświadczeń i ręczne wykonanie testowe sprawdzone. Protokół dołączony.
- [ ] Pomiar czasu odzyskania: ________. Maksymalna akceptowana utrata danych: ________.
- [ ] Watchdog sprawdzony. Jeśli włączono alert, odbiorca potwierdził test. Monitoring zewnętrzny pokrywa cały VPS/TLS i brak świeżej kopii.
- [ ] Miejsce na dysku i retencja bazy, backupów oraz logów zostały uzgodnione.

## Automatyzacja i dane

- [ ] Każdy publiczny formularz/wyzwalacz ma własne zabezpieczenia i ograniczenia liczby żądań odpowiednie do zastosowania.
- [ ] Wykonano przypadek poprawny, brak danych, powtórzenie zgłoszenia i awarię dostawcy. Nie wysłano testu do prawdziwego klienta bez zgody.
- [ ] Człowiek akceptuje ofertę/newsletter, jeśli tego wymaga proces. Ustalono drogę ręczną przy awarii.
- [ ] Właściciel zna zakres danych, miejsca ich przetwarzania, okres przechowywania i sposób usunięcia. Ocena umów i obowiązków prawnych jest osobnym zadaniem, ta checklista jej nie zastępuje.
- [ ] Załącznik o maksymalnym spodziewanym rozmiarze przeszedł próbę. Większy niż 16 MiB jest poza konfiguracją podstawową.

## Instrukcja dla właściciela firmy

Przekaż jedną stronę: adres logowania, co uruchamia proces, gdzie zatwierdzać wynik, jak rozpoznać awarię, jak wykonać pracę ręcznie i komu zgłosić problem. Nie wysyłaj haseł tą samą wiadomością co adres i login.

Uzgodnij godziny obsługi, kanał zgłoszeń, czas reakcji, zakres miesięcznej opieki, plan aktualizacji, osobę akceptującą prace i termin cyklicznej próby odtworzenia. Nie deklaruj całodobowej dostępności bez umowy i monitoringu.

Odbiór klienta: __________  Otwarte punkty: __________  Następny test kopii: __________
