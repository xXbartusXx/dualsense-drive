# Kalibracja DualSense na blacie

## Iriun i sterowanie z korektą toru

W trybie Kierunkowy BT ustawienie 62 Hz na suwaku uruchamia automatyczny dobór rytmu. Jazda na wprost zaczyna się od 61 Hz, profil 49. Fast wcześniej porównuje przesuw i znoszenie. Cofanie zaczyna się od 27 Hz przy fazie +9°. Sterownik łączy odczyty kamery z obrotem z żyroskopu. Akcelerometr służy do oceny drgań i spoczynku.

Poniższe wyniki dotyczą krótkich prób fizycznych na konkretnym blacie przy mocy 100%. Przesuw i odchylenie zmierzono po ustaniu drgań względem początkowej osi pada w wycinku 269 × 240 px. Czas obejmuje polecenia napędu. Próby przeprowadzono w trakcie strojenia przy różnych pozycjach i kierunkach. Nie stanowią porównania prędkości przed i po zmianach w identycznych warunkach.

| Polecenie | Próby z ruchem w zadanym kierunku | Łączny czas | Łączny przesuw wzdłuż osi | Maksymalne odchylenie boczne w jednej próbie |
|---|---:|---:|---:|---:|
| W | 6/6 | 4,97 s | 14,21 px | 0,30 px |
| S | 39/39 | 42,35 s | −46,88 px | 0,28 px |

Pełny skręt w lewo zaczyna się od 61 Hz i fazy −58°, w prawo od 60 Hz i +90°. Przy skręcie pad może się przesuwać do przodu i na bok. Wynik zmienia się z tarciem blatu. Próby obejmowały jeden skręt A i dwa skręty D z doborem kierunku. Sprawdź działanie w swoim miejscu jazdy.

## Archiwalne pomiary ze starszego sterownika

W dalszej części podano dawne ustawienia i wyniki z innego kadru. Aktualne sterowanie opisuje Instrukcja.txt.
**Wybrany profil to Kierunkowy BT, 62 Hz przy jeździe prosto i 60 Hz przy pełnym skręcie.** Zostaw włączoną korektę i zaznacz środek oraz przód obudowy. Prędkość zależy od blatu i ułożenia pada. Oba uchwyty pracują przy pełnym skręcie. Kierunek zmienia się przez różnicę faz między nimi.

## Cofanie i Fast

**Cofanie zadziałało w 20 z 20 prób końcowego profilu.** Każde polecenie trwało 1,35 s. Przy 28 Hz pad cofał się o 4,20–5,51 px na próbę, średnio o 4,81 px. Łącznie to 96,24 px w tył. Średnie znoszenie wyniosło 0,74 px w prawo na próbę. Największy obrót pojedynczej próby wyniósł 0,45°. Na innych fragmentach blatu podczas dobierania częstotliwości pad czasem stał w miejscu. W razie braku postępu sterownik zmienia rytm, a następnie zatrzymuje napęd.

**Fast przesunął pada o 27,3% dalej w tym samym zadanym czasie** w dwóch końcowych seriach porównawczych. Oba warianty pracowały z mocą 100% i włączoną korektą. Pad był skierowany uchwytami do Kinecta. W każdej czwórce pomiarów jeden profil otwierał i zamykał serię, a drugi wykonywał dwie próby pośrodku.

| Zadany czas próby | Prób na profil | Szybko, 62 Hz | Fast, 61 i 122 Hz | Różnica |
|---|---:|---:|---:|---:|
| 480 ms | 6 | 14,93 px | 19,69 px | +31,9% |
| 650 ms | 4 | 13,07 px | 15,96 px | +22,1% |
| Razem po 5,48 s | 10 | 28,00 px | 35,65 px | +27,3% |

W obu trybach pad zbaczał w lewo. W Fast średnio o 0,58 px na próbę, w „Szybko” o 0,25 px. Dlatego domyślnie wybrany jest tryb „Szybko”. Wyniki dotyczą krótkich impulsów na tym blacie. Odległości mierzyliśmy na obrazie 960 × 720 względem osi pada po ustaniu drgań. Rozdzielczość i perspektywa wpływają na wynik.

Lokalny zbiór pomiarów (pominięty w dystrybucji) obejmuje wszystkie 302 próby z tej części kalibracji, w tym wstępne poszukiwania sygnału i nieudane warianty. Do powyższego porównania weszły tylko końcowe serie dwóch wybranych profili z czasem zadanym 480 i 650 ms. Pole `spec` zawiera zadany czas, a `ms` to oszacowanie z próbek logu. Kody i format opisuje [API.md](API.md).

## Co pokazały wcześniejsze próby

- W dwóch próbach przy 62 Hz i początkowej fazie +21° przesunięcie do przodu wyniosło 5,66 i 8,80 px. Boczne odchylenie wyniosło 0,61 i 0,70 px w lewo. Obrót po połączeniu danych z kamery i żyroskopu wyniósł −0,10° i −0,03°.
- Przy 60 Hz pełne skręty dały −1,79° i −1,83° w lewo oraz +1,58° i +1,77° w prawo. Pad jednocześnie przesuwał się do przodu. Przy 62 Hz skręty były mniej symetryczne.
- Szczytowy odczyt drgań nie jest pomiarem drogi. Pomiary służą do porównań na tym konkretnym blacie. Odchylenia poniżej jednego piksela traktuj orientacyjnie.

## Jak czytać tabele

Każdy wiersz odpowiada jednemu poleceniu. Czas oznacza zadany impuls. Przód i bok podano w pikselach względem kierunku pada na początku próby. Dodatni bok i dodatni obrót oznaczają prawo pada. Gdy pad jedzie w stronę obiektywu, jego prawa strona jest po lewej stronie obrazu. Obrót łączy pomiar kamery i żyroskopu. Drgania to maksymalna odczytana wartość RMS przyspieszenia w m/s². Częstotliwość oznacza nastawę źródła sygnału. Faza dodatnia oznacza opóźnienie prawego kanału. W trybie korekty faza zmieniała się podczas jazdy.

Wszystkie obrazy miały 960 × 720 pikseli. Odległość od kamery i położenie pada zmieniały się między seriami, więc porównuj odległości tylko w obrębie tej samej serii. W pierwszej serii zegar systemowy ograniczał regularność wysyłania próbek. W następnych seriach działał już zegar wysokiej rozdzielczości.

## Dobór nastaw do jazdy i skrętu

| Nr | Sygnał | Hz | L/P % | ms | Przód | Bok | Obrót ° | Drgania |
|---:|:---|---:|---:|---:|---:|---:|---:|---:|
| 1 | Faza +12° z korektą | 60 | 100/100 | 480 | 6,25 | -0,47 | 0,19 | 16,64 |
| 2 | Faza -90° | 60 | 100/100 | 440 | 4,84 | -4,04 | -1,79 | 14,48 |
| 3 | Faza +90° | 60 | 100/100 | 440 | 2,96 | 2,19 | 1,58 | 15,13 |
| 4 | Faza -90° | 60 | 100/100 | 440 | 3,94 | -3,79 | -1,83 | 14,25 |
| 5 | Faza +90° | 60 | 100/100 | 440 | 4,05 | 3,00 | 1,77 | 15,50 |
| 6 | Faza +12° z korektą | 58 | 100/100 | 470 | 3,95 | -0,16 | 0,12 | 14,87 |
| 7 | Faza +12° z korektą | 62 | 100/100 | 470 | 8,21 | -1,02 | -0,12 | 17,47 |
| 8 | Faza +12° z korektą | 64 | 100/100 | 430 | 6,33 | -1,31 | -0,35 | 17,39 |
| 9 | Faza +12° z korektą | 60 | 100/100 | 430 | 5,81 | 0,33 | -0,43 | 17,00 |
| 10 | Faza +12° z korektą | 62 | 100/100 | 430 | 7,16 | -1,21 | -0,32 | 18,53 |
| 11 | Faza +12° z korektą | 62 | 100/100 | 430 | 8,02 | -1,12 | -0,13 | 18,33 |
| 12 | Faza +21° z korektą | 62 | 100/100 | 420 | 5,66 | -0,61 | -0,10 | 17,71 |
| 13 | Faza +21° z korektą | 62 | 100/100 | 420 | 8,80 | -0,70 | -0,03 | 18,03 |
| 14 | Faza -90° | 62 | 100/100 | 400 | 3,12 | -5,98 | -2,39 | 15,25 |
| 15 | Faza +90° | 62 | 100/100 | 450 | 5,32 | 1,36 | 0,86 | 16,08 |

## Porównanie rytmów, kształtów i stron

| Nr | Sygnał | Hz | L/P % | ms | Przód | Bok | Obrót ° | Drgania |
|---:|:---|---:|---:|---:|---:|---:|---:|---:|
| 16 | Klasyczny | — | 100/100 | 550 | -0,03 | -0,08 | 0,02 | 8,25 |
| 17 | Sinus | 55 | 100/100 | 550 | 0,01 | -0,20 | -0,06 | 10,65 |
| 18 | Sinus | 60 | 100/100 | 550 | 6,18 | -1,19 | -0,52 | 14,88 |
| 19 | Sinus | 65 | 100/100 | 450 | 3,00 | -0,74 | -0,35 | 13,51 |
| 20 | Sinus | 70 | 100/100 | 450 | 1,10 | 0,06 | -0,01 | 10,10 |
| 21 | Sinus | 60 | 100/0 | 550 | 1,04 | 0,81 | 0,68 | 7,14 |
| 22 | Sinus | 60 | 0/100 | 550 | 2,83 | -1,48 | -1,01 | 13,10 |
| 23 | Przeciwfaza | 60 | 100/100 | 400 | 0,89 | 0,51 | 0,31 | 14,37 |
| 24 | W lewo | 60 | 100/100 | 420 | 3,76 | -4,70 | -1,94 | 14,20 |
| 25 | W prawo | 60 | 100/100 | 420 | 5,02 | 2,81 | 2,17 | 15,12 |
| 26 | Spłaszczony sinus | 60 | 100/100 | 380 | 5,52 | -1,48 | -0,35 | 16,93 |

## Wstępne próby przed poprawą zegara

| Nr | Sygnał | Hz | L/P % | ms | Przód | Bok | Obrót ° | Drgania |
|---:|:---|---:|---:|---:|---:|---:|---:|---:|
| 27 | Sinus | 80 | 65/65 | 440 | -0,01 | 0,01 | 0,02 | 4,51 |
| 28 | Sinus | 80 | 95/95 | 520 | -0,03 | -0,01 | 0,01 | 5,91 |
| 29 | Klasyczny | — | 100/100 | 510 | 0,14 | -0,16 | -0,03 | 8,29 |
| 30 | Sinus | 40 | 100/100 | 600 | -0,04 | -0,06 | -0,03 | 2,97 |
| 31 | Sinus | 55 | 100/100 | 600 | 0,48 | -0,23 | -0,06 | 9,57 |
| 32 | Sinus | 65 | 100/100 | 600 | 0,28 | -0,53 | -0,15 | 11,18 |
| 33 | Sinus | 95 | 100/100 | 600 | 0,24 | -0,05 | 0,01 | 4,95 |
| 34 | Sinus | 120 | 100/100 | 600 | -0,00 | 0,03 | -0,01 | 3,65 |
| 35 | Sinus | 60 | 100/0 | 650 | -0,01 | -0,14 | 0,01 | 5,77 |
| 36 | Sinus | 60 | 0/100 | 650 | 0,16 | -0,03 | -0,14 | 11,03 |
| 37 | Przeciwfaza | 60 | 100/100 | 650 | 0,18 | 0,03 | 0,17 | 12,83 |
| 38 | W lewo | 60 | 100/100 | 650 | 1,06 | -1,16 | -0,64 | 12,06 |
| 39 | W prawo | 60 | 100/100 | 650 | 1,01 | -0,43 | 0,14 | 12,67 |
| 40 | Spłaszczony sinus | 60 | 100/100 | 650 | 0,83 | -0,76 | -0,12 | 13,93 |


