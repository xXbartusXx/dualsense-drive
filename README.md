# DualSense Drive

**Pad jeździ po biurku dzięki własnym wibracjom.** Kamera nad blatem mierzy jego pozycję. Wskaż dok, narysuj granicę wokół klawiatury i naciśnij **HOME**, żeby zobaczyć, jak pad wraca na miejsce.

[**Uruchom symulator**](https://xxbartusxx.github.io/dualsense-drive/) · [**Pobierz program na Windows x64**](https://github.com/xXbartusXx/dualsense-drive/releases/latest/download/DualSense-Drive-Windows-x64.zip) · [Wydania i sumy kontrolne](https://github.com/xXbartusXx/dualsense-drive/releases)

## Zobacz prawdziwy przejazd

| [▶ Obrót i ominięcie klawiatury](https://xxbartusxx.github.io/dualsense-drive/#omijanie-klawiatury) | [▶ Powrót do doku po odłożeniu pada](https://xxbartusxx.github.io/dualsense-drive/#powrot-do-doku) |
| --- | --- |
| [![Pad omija narożnik klawiatury](docs/media/omijanie-klawiatury.jpg)](https://xxbartusxx.github.io/dualsense-drive/#omijanie-klawiatury) | [![Pad na trasie do zielonego doku](docs/media/powrot-do-doku.jpg)](https://xxbartusxx.github.io/dualsense-drive/#powrot-do-doku) |
| **36 s** · Początek w tempie 32× i 48×. Przy doku obraz wraca do 1×. | **23 s** · Od odłożenia kontrolera po ostatnią korektę pozycji. |

Nagrania pokazują obraz z kamery i rzeczywisty czas przejazdu na liczniku. Oryginały były ciche. Muzykę dodano w montażu. Filmy otwierają się wyciszone, a w odtwarzaczu można włączyć dźwięk lub pobrać MP4.

## Pierwsza jazda w przeglądarce

1. Otwórz [wirtualne biurko](https://xxbartusxx.github.io/dualsense-drive/) i wybierz **Tunel L**. Biała linia pokazuje drogę do zielonego doku. Naciśnij **HOME** i obserwuj żółty ślad.
2. Przytrzymaj **W** lub **S**, żeby jechać do przodu albo cofać. Skręcaj klawiszami **A** i **D**. Działają też strzałki, gałka ekranowa i opcjonalnie lewa gałka kontrolera.
3. Włącz **Dźwięk** i cofnij. Kierunkowskazy LED mają osobny przełącznik. Pod kołem zębatym znajdziesz parkowanie tyłem, ustawienia rytmu, częstotliwości, korekty toru i widoczności trasy.
4. Wypróbuj **Tunel U** lub przeciągnij punkty w trybie **Zmień granicę**. W trybie **Zmień dok** kliknij cel, a potem wskaż kierunek przodu. Jeśli przejście jest za wąskie, pad poczeka.

| Przycisk | Co robi |
| --- | --- |
| **HOME** | Uruchamia pojedynczy powrót. |
| **Auto** | Rozpoczyna powrót po 10 sekundach bezruchu. |
| **Do skutku** | Po krótkiej stabilizacji wznawia próby bez odliczania. Po zaparkowaniu czeka na kolejne przesunięcie. |
| **STOP** lub **spacja** | Kasuje polecenie i wyłącza automatykę w aktywnym panelu. |

Symulator działa bez sprzętu. Używa uproszczonego modelu ruchu oraz kołowego zapasu miejsca wokół pada. Opcjonalna kamera jest lokalnym tłem. Sterowanie wibracjami przez Bluetooth, pomiary z żyroskopu i akcelerometru oraz śledzenie obudowy z obrazu działają w wersji Windows.

## Jazda prawdziwym padem

> **Nadzoruj jazdę i zabezpiecz krawędzie fizyczną barierą.** Zostaw zapas na poślizg i opóźnienie kamery. Program uwzględnia narysowaną granicę. Przedmioty na trasie trzeba usunąć albo ominąć, rysując wcięcie. „Do skutku” może działać po zminimalizowaniu okna. Przed podniesieniem pada użyj STOP.

1. Sparuj DualSense przez Bluetooth z komputerem Windows x64. Do parkowania zainstaluj [Iriun Webcam](https://iriun.com/) na komputerze i telefonie. Zamocuj telefon nieruchomo nad blatem.
2. Pobierz i rozpakuj **cały ZIP**. Uruchom `DualSense Drive.exe` z rozpakowanego folderu. Python jest w zestawie.
3. Wybierz Iriun i dopasuj kadr do swojego biurka. Pozostaw pad nieruchomo na czas kalibracji. Sprawdź obrys i żółtą strzałkę, która powinna wskazywać port USB.
4. Ustaw granicę oraz dok. Zacznij od krótkiej próby na środku blatu. Dobór rytmu i przyczepność zależą od powierzchni. W ustawieniach możesz osobno przetestować diody i sygnał cofania.

[Pełna instrukcja](desktop/Instrukcja.txt) · [Pomiary i kalibracja](desktop/Kalibracja.md) · [Lokalne API](desktop/API.md)

## Aktualizacje

Zamknij program, pobierz [najnowsze wydanie](https://github.com/xXbartusXx/dualsense-drive/releases/latest) i rozpakuj je do nowego folderu. Ustawienia zachowują dawną ścieżkę `%LOCALAPPDATA%\AstraDrive`. Przed pierwszą jazdą sprawdź, czy kadr i granica nadal się zgadzają. Nie publikuj plików z tego katalogu. Mogą zawierać fragmenty obrazu i klucz lokalnego API.

## Rozwój projektu

Kod symulatora jest w [docs](docs), a źródła programu w [desktop](desktop). Po sklonowaniu repozytorium możesz uruchomić symulator lokalnie poleceniem `py -3.11 -m http.server 8000 --bind 127.0.0.1 --directory docs` i otworzyć [localhost](http://127.0.0.1:8000).

Budowanie wersji Windows w PowerShell z Pythonem 3.11 x64

```powershell
git clone https://github.com/xXbartusXx/dualsense-drive.git
Set-Location dualsense-drive\desktop
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller
.\.venv\Scripts\python.exe -m unittest discover
.\.venv\Scripts\python.exe build.py
```

Skrypt sprawdza start panelu bez uruchamiania napędu i tworzy `desktop\dist\DualSense-Drive-Windows-x64.zip`. Kod tras jest w [routing.py](desktop/routing.py) i [route.js](docs/route.js). Do rozwoju wczytaj zmiany z GitHub przez `git pull --ff-only` i uruchom ponownie testy oraz budowanie.

Sygnał cofania powstał z nagrania [Truck Reverse Beeper.wav autorstwa Disasteradio](https://freesound.org/people/Disasteradio/sounds/197166/) udostępnionego na [CC0](https://creativecommons.org/publicdomain/zero/1.0/). DualSense Drive jest niezależnym projektem hobbystycznym.
