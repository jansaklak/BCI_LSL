# Uruchomienie na Windows

Repozytorium zawiera kod, konfigurację, dokumentację i cztery gotowe MP3.
Nagrania EEG, dane sesji, środowisko `.venv` i lokalne pliki pomocnicze są pomijane
przez `.gitignore`. Generator mowy wymaga macOS, ale Windows korzysta z gotowych
MP3 w `stimuli/`; można je również zastąpić własnymi.

## 1. Pobranie na Windows

Zainstaluj:

- [Git for Windows](https://git-scm.com/downloads/win), jeżeli chcesz używać `git clone` i aktualizacji przez `git pull`.
- [Python 3.11, 64-bit](https://www.python.org/downloads/windows/) wraz z Python Launcher (`py`).
  Osobny Python służy do odbiornika EEG; wersja 3.11 odpowiada wersji sprawdzonej
  w środowisku PsychoPy tego projektu.
- [PsychoPy Standalone dla Windows](https://psychopy.org/download.html).
  Procedura korzysta z Pythona dołączonego do tej aplikacji.

W PowerShell lub terminalu:

```powershell
git clone https://github.com/jansaklak/BCI_LSL.git
cd BCI_LSL
```

Dla prywatnego repozytorium zaloguj się na konto mające dostęp. Alternatywnie pobierz
**Code → Download ZIP** w przeglądarce i rozpakuj cały katalog. Sama kopia ZIP nie
umożliwia aktualizacji przez `git pull`.

## 2. Jednorazowe przygotowanie

Kliknij dwukrotnie **`windows\setup.bat`**. Skrypt tworzy `.venv`, instaluje
`requirements.txt` i sprawdza dekodowanie MP3. Nie instaluje PsychoPy w `.venv`.
Pierwsze uruchomienie potrzebuje internetu do pobrania pakietów.

FFmpeg może być dostarczony przez `imageio-ffmpeg`, więc nie trzeba ręcznie dodawać
osobnego `ffmpeg.exe` do PATH. Pakiet publikuje koła zawierające ten program dla
Windows: [dokumentacja imageio-ffmpeg](https://pypi.org/project/imageio-ffmpeg/).

Odbiornik i PsychoPy mają **osobne środowiska Pythona**. W PsychoPy Coder otwórz
panel Python Shell i sprawdź:

```python
import pylsl
import imageio_ffmpeg
import psychtoolbox
```

Jeżeli brakuje `pylsl` lub `imageio_ffmpeg`, doinstaluj je w środowisku **PsychoPy**,
np. z jego panelu Python Shell:

```python
import subprocess, sys
subprocess.check_call([sys.executable, "-m", "pip", "install", "pylsl", "imageio-ffmpeg"])
```

Następnie uruchom ponownie PsychoPy. Instalacja tych pakietów w `.venv` nie dodaje
ich automatycznie do PsychoPy. Jeśli brakuje `psychtoolbox`, sprawdź instalację
Standalone i jej backend audio PTB przed uruchomieniem procedury.

## 3. Uruchomienie procedury

1. Uruchom BioSemi-App nadający EEG — na tym samym lub innym komputerze w sieci.
2. Uruchom **`windows\discover.bat`**. Porównaj nazwę strumienia, source_id i Hz
   z sekcją `eeg` w `config.json`. Domyślnie: `BioSemi`, `EEG-PC2`, 512 Hz i 64 EEG.
   `source_id` opisuje komputer/źródło nadające EEG, a nie komputer odbierający.
3. Uruchom **`windows\receiver.bat`** i pozostaw jego okno otwarte.
   Do klasyfikacji amplitudy uruchom zamiast niego **`windows\p300-amp.bat`**.
   Ten wariant oczekuje 3 TA i 3 NI w każdym bloku; szczegóły w [P300_AMP.md](P300_AMP.md).
4. Otwórz `psychopy_task.py` w **PsychoPy Coder** i wybierz **Run**.
5. Najpierw wykonaj **Test słuchawek**. Następnie uruchom skrypt ponownie w trybie
   rejestracji. Lokalny `p300-amp` wyświetla wynik automatycznie; opcja
   **Oczekuj wyniku zewnętrznego klasyfikatora** jest potrzebna dla osobnego procesu.
6. Jeżeli nagrywasz XDF w LabRecorder, zaznacz EEG `BioSemi` i `P300_Markers`
   oraz rozpocznij zapis przed pierwszym blokiem.

Przy pierwszym uruchomieniu system może poprosić o dostęp sieciowy dla aplikacji.
LSL potrzebuje komunikacji między źródłem i odbiornikiem; przy braku strumieni
sprawdź reguły Zapory Windows i połączenie z komputerem EEG. Nie trzeba kopiować
środowiska `.venv` ani instalacji PsychoPy z Maca.

Dane trafiają do `data/` w katalogu projektu. Odbiornik wybiera 64 EEG po typach
kanałów, zachowując w oknach również trigger, EXG i AUX. Nie wymaga uczenia modelu.

## Filtry przed epokowaniem

Po aktualizacji uruchom ponownie `windows\setup.bat`, aby doinstalować SciPy
w środowisku odbiornika. W oknie procedury zaznacz **Filtruj ciągłe EEG** i ustaw
HP, LP oraz notch 50 Hz. Początkowe wartości to 0,1 Hz, 30 Hz i notch 50 Hz;
filtry domyślnie są wyłączone. PsychoPy przekaże ustawienia odbiornikowi i poczeka
na rzeczywiste próbki potrzebne do rozgrzewki. Szczegóły: [FILTERS.md](FILTERS.md).
SciPy nie trzeba doinstalowywać do starego środowiska PsychoPy: filtrowanie wykonuje
oddzielny odbiornik, a okno PsychoPy tylko ustawia parametry.

## 4. Sprawdzenie i aktualizacje

**`windows\check.bat`** sprawdza MP3 i uruchamia testy bez wzmacniacza.
Test dostarczonego wcześniej XDF jest pomijany, jeżeli nie przeniesiono nagrania.
Z samego repozytorium można też wykonać test danych syntetycznych:

```powershell
.\.venv\Scripts\python.exe simulate_session.py
```

Po zmianach opublikowanych z Maca zatrzymaj procedurę i odbiornik, następnie:

```powershell
git pull
.\windows\setup.bat
```

Nie kopiuj instalacji bibliotek pomiędzy macOS i Windows. Pliki `.bat` i procedura
wymagają sprawdzenia na docelowym komputerze: dotychczasowe testy uruchomiono na
macOS, w tym test LSL między procesami na sztucznym EEG.

## Brak modułu `p300` w PsychoPy

`p300` jest lokalnym folderem tego projektu. Musi znajdować się obok
`psychopy_task.py`, razem z `config.json` i `stimuli/`. Pobierz i rozpakuj cały
projekt, a w Coder otwórz skrypt z rozpakowanego folderu. Nie przenoś samego
skryptu do folderu innego eksperymentu. Procedura dodaje swój katalog do ścieżki
importów, więc katalog roboczy PsychoPy może być inny.

## Brak modułu `psychopy.hardware.speaker`

Starsze wersje PsychoPy, w tym 2022.2.4, nie zawierają tego modułu. Procedura wykrywa dostępne API:
w nowszych wersjach tworzy współdzielony `SpeakerDevice`, a w starszych korzysta
bezpośrednio z `SoundPTB`. W obu przypadkach pozostaje planowanie onsetu przez PTB.
Preferencja `audioLatencyMode` jest ustawiana przed importem backendu.
Nie trzeba instalować osobnego pakietu o nazwie `speaker`.
Sygnaturę konstruktora i planowanie audio sprawdzono w
[kodzie PsychoPy 2022.2.4](https://github.com/psychopy/psychopy/blob/2022.2.4/psychopy/sound/backend_ptb.py).

Przy dalszych błędach podaj wersję PsychoPy, odczytaną w jego Python Shell:

```python
import psychopy
print(psychopy.__version__)
```

Komunikat startowy `pygame ... Python ...` nie podaje wersji PsychoPy.
