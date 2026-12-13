# DualSense Drive • pomiary lokalne

## Podgląd i sygnały

W Iriun punkty pozycji są w jednostkach obrazu śledzenia podanych przez `width` i `height` w `/status`. Klatka JPEG zawiera ten sam kadr w rozdzielczości podglądu. Przy nakładaniu punktów na JPEG przelicz obie osie proporcjonalnie do jej wymiarów.

Plik `reverse-beep.opusframes` zawiera 64 pakiety stereo Opus po 200 bajtów. Źródłem jest [Truck Reverse Beeper.wav autorstwa Disasteradio](https://freesound.org/people/Disasteradio/sounds/197166/) na licencji [CC0](https://creativecommons.org/publicdomain/zero/1.0/). Fragment został skrócony, wyciszony na końcach, dostosowany do częstotliwości próbkowania kontrolera i zakodowany do odtwarzania lokalnego.

Format raportów Bluetooth jest opisany w [ds5-bt-haptics](https://github.com/yyusvf/ds5-bt-haptics/blob/HEAD/DS5BtHaptics/Protocol.cs). Raport 0x36 zawiera próbki wibracji i dźwięk, a 0x31 steruje między innymi [diodami gracza](https://github.com/RPCS3/rpcs3/blob/master/rpcs3/Input/dualsense_pad_handler.cpp).

## Uruchomienie

Uruchom **DualSense Drive.exe**. Serwer nasłuchuje tylko na 127.0.0.1. Port i losowy klucz zmieniają się przy każdym uruchomieniu. Nie udostępniaj pliku api.json. Klucz daje m.in. dostęp do bieżącego obrazu. Po zamknięciu programu serwer przestaje działać.

Iriun automatycznie rozpoznaje pad i kierunek portu USB. Odczyt match_score wskazuje zgodność obrazu ze wzorcem. W tym trybie features wynosi 0 i POST /mark jest wyłączony. Poniższe przykłady ręcznych oznaczeń dotyczą dawnych źródeł Kinect.

## Odczyt w PowerShell

```powershell
$cfg = Get-Content -Raw "$env:LOCALAPPDATA\AstraDrive\api.json" | ConvertFrom-Json
$headers = @{ Authorization = "Bearer $($cfg.token)" }
$base = $cfg.url
Invoke-RestMethod "$base/status" -Headers $headers
(Invoke-RestMethod "$base/logs" -Headers $headers) | Select-Object -Last 10
```

| Metoda | Ścieżka | Zastosowanie |
|---|---|---|
| GET | /status | Stan połączeń, pomiar z najnowszej klatki i dostępne czujniki |
| GET | /frame.jpg | Bieżąca klatka w orientacji podglądu, bez nakładek |
| GET | /logs | Do 3600 najnowszych próbek z bieżącej sesji |
| POST | /mark | Wybiera środek, opcjonalnie przód i promień obszaru śledzenia |
| POST | /reset | Zeruje pozycję odniesienia, obrót i ślad, zachowuje zaznaczenie |

Przykład dla obrazu 960 × 720. Dopasuj piksele do własnej klatki. Parametr front zawiera x i y przedniej krawędzi, a radius wynosi od 3,5 do 16% szerokości obrazu. Zmiana zaznaczenia następuje w kolejnej klatce. Potwierdź nowy id i tracked w /status.

```powershell
$body = @{ x=420; y=295; front=@(516,296); radius=76 } | ConvertTo-Json
Invoke-RestMethod "$base/mark" -Method Post -Headers $headers -ContentType 'application/json' -Body $body
Invoke-RestMethod "$base/reset" -Method Post -Headers $headers -ContentType 'application/json' -Body '{}'
```

Zwykły start aplikacji nie udostępnia sterowania napędem przez API. Wewnętrzny tryb diagnostyczny wymaga osobnego uruchomienia z parametrem --calibrate. Po 10 minutach wygasa. Nie używaj go do zwykłej jazdy.

## Jak czytać wyniki

Aplikacja zapisuje pomiary podczas śledzenia do `%LOCALAPPDATA%\AstraDrive\motion.jsonl`. Przy 8 MB przenosi go do motion.previous.jsonl, zastępując starszą kopię. Wyzerowanie śladu zaczyna nowy pomiar, zachowując logi. Surowe logi z prób sprzętowych pominięto w dystrybucji. Każdy wiersz to osobny obiekt JSON. W pierwszych próbach były dostępne tylko pomiary kamery. Kolejne mają identyfikator sesji i dane czujników.

- **session, id, t** oznaczają sesję, numer pomiaru i czas Unix w sekundach. **L, R** to komendy po korekcie w skali 0–1 przed modulacją rytmu. profile 40 to stała moc, 41 to krok, 42 to rozruch.
- **dx, dy, distance** podają przesunięcie środka i odległość od początku w pikselach obrazu. X rośnie w prawo, Y w dół. Zmiany poniżej 1 px są oznaczone jako postój. **forward, right** odnoszą się do kierunku strzałki przy zerowaniu. Nie porównuj pikseli między rozdzielczościami. Perspektywa kamery wpływa na odległości i kąty.
- **rotation** to obrót obrazu w stopniach, dodatni zgodnie z ruchem wskazówek zegara. **gyro_turn** to osobny szacunek z żyroskopu, który może dryfować. **fused_turn** łączy oba źródła, ograniczając wpływ błędu żyroskopu. **heading** podaje kierunek strzałki na obrazie względem prawej krawędzi po wskazaniu przodu. **features** i **inliers** określają liczbę zgodnych punktów i ich udział.
- **accel_xyz** to trzy osie przyspieszenia z grawitacją w m/s². **vibration_rms** to skuteczna wartość zmian przyspieszenia po odjęciu wektora spoczynkowego z ostatniego okresu kalibracji, w oknie około 160 ms. Obejmuje również ruch i przechyły. **gyro_xyz_dps** to trzy osie żyroskopu po korekcie zera w °/s. **yaw_rate** mierzy obrót wokół pionu pada w °/s. Odczyty zależą od próbkowania i zakłóceń wywołanych wibracjami. Przesunięcie jest mierzone z kamery.

## Sterowanie kierunkowe Bluetooth

Pole wave w /status oznacza dostępny kanał Bluetooth. blocks to licznik wysłanych bloków sygnału. W logach aktywnej jazdy hz opisuje zadaną częstotliwość drgań, steering_deg podaje kąt przesunięcia fazy po korekcie. Przy jeździe na wprost z zaznaczeniem korekta uwzględnia bieżący obrót i odchylenie boczne. Przesunięcie dodatnie opóźnia prawy kanał. W tym trybie lewy i prawy wskaźnik mogą pokazywać taką samą wartość podczas skrętu. Format haptyczny 0x32 opracowano na podstawie [opisu protokołu DualSense](https://github.com/yyusvf/ds5-bt-haptics/blob/HEAD/DS5BtHaptics/Protocol.cs). Tryb nie przesyła dźwięku do głośnika.

Plik Proby-BT.jsonl zawiera pomiary kalibracyjne. Każdy wiersz opisuje jedną próbę. Pole data zawiera szereg próbek, spec zawiera kod sygnału, procent lewego i prawego kanału, zadany czas w ms i opcjonalną jedynkę dla aktywnej korekty. Wyniki w postaci tabel znajdziesz w Kalibracja.md.

Plik Wstecz-Fast.jsonl ma ten sam układ. W polu `spec` kod 6000 oznacza sterownik cofania, 22511 to jazda prosto 62 Hz z początkowym przesunięciem +21°, a 5824592 to Fast przy 61 Hz z przesunięciem +12° i drugą harmoniczną. W poszczególnych próbkach `profile` opisuje faktyczny sygnał po korekcie. Pole `shape` rozróżnia kształty fal, w tym 35 dla pierwszego rytmu cofania oraz 48 dla Fast. Ujemne `forward` oznacza ruch w tył. Ujemne `right` oznacza ruch w lewo względem zaznaczonego przodu.

