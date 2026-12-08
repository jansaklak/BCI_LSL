# Przeniesienie repozytorium i uruchomienie na Windows

Repozytorium zawiera kod, konfigurację, dokumentację i cztery gotowe MP3.
Nagrania EEG, dane sesji, środowisko `.venv` i lokalne pliki pomocnicze są pomijane
przez `.gitignore`. Generator mowy wymaga macOS, ale Windows korzysta z gotowych
MP3 w `stimuli/`; można je również zastąpić własnymi.

## 1. Umieszczenie projektu na GitHub

Lokalne repozytorium Git można połączyć z pustym repozytorium na swoim koncie:

1. Na GitHub wybierz **New repository**, np. nazwa `p300-bci`.
2. Wybierz widoczność, np. **Private**, jeśli dostęp ma mieć tylko Twój zespół.
3. Utwórz **puste** repozytorium — bez dodawania README, licencji i `.gitignore`,
   ponieważ pliki projektu są już w lokalnym repozytorium.
4. W terminalu na Macu, w katalogu projektu, wykonaj poniższe polecenia,
   zastępując `TWOJ_LOGIN` swoim loginem, a nazwę repozytorium wybraną nazwą:

   ```sh
   git remote add origin https://github.com/TWOJ_LOGIN/p300-bci.git
   git push -u origin main
   ```

Git może poprosić o zalogowanie do GitHub. Jeżeli korzystasz z GitHub Desktop,
możesz zamiast terminala dodać istniejące lokalne repozytorium i wybrać
**Publish repository**. Nie trzeba kopiować plików do nowego katalogu.
Źródło: [dodawanie lokalnego projektu do GitHub](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github).

Nie musisz używać GitHub: można też przenieść kod jako ZIP. Archiwum samego commita,
bez lokalnych nagrań, utworzysz poleceniem `git archive --format=zip --output=p300-bci.zip HEAD`.

## 2. Pobranie na Windows

Zainstaluj:

- [Git for Windows](https://git-scm.com/downloads/win), jeżeli chcesz używać `git clone` i aktualizacji przez `git pull`.
- [Python 3.11, 64-bit](https://www.python.org/downloads/windows/) wraz z Python Launcher (`py`).
  Osobny Python służy do odbiornika EEG; wersja 3.11 odpowiada wersji sprawdzonej
  w środowisku PsychoPy tego projektu.
- [PsychoPy Standalone dla Windows](https://psychopy.org/download.html).
  Procedura korzysta z Pythona dołączonego do tej aplikacji.

W PowerShell lub terminalu:

```powershell
git clone https://github.com/TWOJ_LOGIN/p300-bci.git
cd p300-bci
```

Dla prywatnego repozytorium zaloguj się na konto mające dostęp. Alternatywnie pobierz
**Code → Download ZIP** w przeglądarce i rozpakuj cały katalog. Sama kopia ZIP nie
umożliwia aktualizacji przez `git pull`.

## 3. Jednorazowe przygotowanie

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

## 4. Uruchomienie procedury

1. Uruchom BioSemi-App nadający EEG — na tym samym lub innym komputerze w sieci.
2. Uruchom **`windows\discover.bat`**. Porównaj nazwę strumienia, source_id i Hz
   z sekcją `eeg` w `config.json`. Domyślnie: `BioSemi`, `EEG-PC2`, 512 Hz i 64 EEG.
   `source_id` opisuje komputer/źródło nadające EEG, a nie komputer odbierający.
3. Uruchom **`windows\receiver.bat`** i pozostaw jego okno otwarte.
4. Otwórz `psychopy_task.py` w **PsychoPy Coder** i wybierz **Run**.
5. Najpierw wykonaj **Test słuchawek**. Następnie uruchom skrypt ponownie w trybie
   rejestracji, pozostawiając **Oczekuj wyniku klasyfikatora** wyłączone.
6. Jeżeli nagrywasz XDF w LabRecorder, zaznacz EEG `BioSemi` i `P300_Markers`
   oraz rozpocznij zapis przed pierwszym blokiem.

Przy pierwszym uruchomieniu system może poprosić o dostęp sieciowy dla aplikacji.
LSL potrzebuje komunikacji między źródłem i odbiornikiem; przy braku strumieni
sprawdź reguły Zapory Windows i połączenie z komputerem EEG. Nie trzeba kopiować
środowiska `.venv` ani instalacji PsychoPy z Maca.

Dane trafiają do `data/` w katalogu projektu. Odbiornik wybiera 64 EEG po typach
kanałów, zachowując w oknach również trigger, EXG i AUX. Nie wymaga uczenia modelu.

## 5. Sprawdzenie i aktualizacje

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
