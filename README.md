# Słuchowe BCI — procedura i opisane okna EEG

Projekt przygotowuje bodźce w PsychoPy i zapisuje okna EEG do przyszłego klasyfikatora.
Zawiera prosty klasyfikator amplitudowy **p300-amp**, bez treningu i kalibracji modelu.
Sposób obliczania baseline, porównania 3 TA z 3 NI oraz uruchomienie opisuje [P300_AMP.md](P300_AMP.md).
Baseline jest odejmowany **osobno w każdej epoce i kanale**, z przedziału −200…0 ms.
Logika klasyfikatora jest wydzielona do `classifier_plugins/`; można później podłączyć wcześniej
wytrenowany model albo osobny proces przesyłający wyniki przez LSL.

**Uruchomienie na Windows:** [WINDOWS.md](WINDOWS.md).
Gotowe skrypty instalacji, wykrywania LSL i odbiornika są w `windows/`.
**High-pass, low-pass i notch 50 Hz przed epokowaniem:** [FILTERS.md](FILTERS.md).

## Uruchomienie na tym komputerze

1. Włącz BioSemi-App nadający EEG. Sprawdź widoczność:

   ```sh
   cd /Users/jans/Programy/BCI/LSL
   python3 discover_streams.py
   ```

2. Uruchom odbiornik okien:

   ```sh
   python3 eeg_receiver.py
   ```

3. Otwórz `psychopy_task.py` w **PsychoPy Coder** i wybierz **Run**.
   PsychoPy jest zainstalowane w `/Applications/PsychoPy.app`; systemowy Python 3.14
   służy do odbiornika, a procedura korzysta z Pythona dołączonego do PsychoPy.

4. Najpierw wybierz **Test słuchawek**. Sprawdź głośność i strony.
   Następnie uruchom procedurę ponownie i wybierz tryb rejestracji:
   - **Swobodny wybór / rejestracja** — kierunek uwagi pozostaje nieznany w danych.
   - **Rejestracja ze wskazaną stroną** — program zapisuje instrukcję TAK/NIE dla bloku.
     To opcjonalne zbieranie danych, bez uczenia modelu.

   Do samego zapisu pozostaw **Oczekuj wyniku zewnętrznego klasyfikatora** wyłączone.
   Dołączony lokalnie `p300-amp` przekazuje wynik automatycznie.
   Operator rozpoczyna bloki spacją, ESC przerywa procedurę. Nie ma wymogu naciskania
   przycisków przez uczestnika. Instrukcję dla uczestnika należy przekazać w dostępnej
   dla niego formie; ekran i spacja obsługują również pracę operatora.

5. Jeśli używasz LabRecorder, nagrywaj **BioSemi** i **P300_Markers** do jednego XDF.
   Dodatkowo można nagrywać P300_Status/P300_Epochs oraz P300_Results, kiedy pojawi się
   klasyfikator. Pełny ciągły zapis XDF pozwala później zmienić granice okien.
   Włącz nagrywanie przed pierwszym blokiem i zakończ po ostatnim.

Po procedurze zatrzymaj odbiornik Ctrl+C. Dla kolejnej procedury uruchom nowy odbiornik;
każde uruchomienie tworzy osobny katalog sesji w `data/`.

Zależności są w `requirements.txt`: `numpy`, `scipy`, `pylsl` i `imageio-ffmpeg`
(przenośne dekodowanie MP3). W innym środowisku: `python -m pip install -r requirements.txt`.
Procedura wymaga PsychoPy z PTB i pylsl oraz ffmpeg. Na tym komputerze sprawdzono obecność
tych modułów w dołączonym Pythonie PsychoPy oraz działanie ffmpeg.

## Bodźce i pliki MP3

| Kod | Ucho | Słowo | Rodzaj | Plik do podmiany |
|---|---|---|---|---|
| 11 | lewe | TAK | standard | `stimuli/tak.mp3` |
| 12 | lewe | TA | oddball (`deviant`) | `stimuli/ta.mp3` |
| 21 | prawe | NIE | standard | `stimuli/nie.mp3` |
| 22 | prawe | NI | oddball (`deviant`) | `stimuli/ni.mp3` |

Pliki zostały wygenerowane polskim głosem Zosia w macOS. Można je zastąpić własnymi MP3
z zachowaniem nazw albo zmienić ścieżki w `config.json`. Wszystkie pliki są dekodowane
przed blokiem do PCM 48 kHz i kierowane do właściwego kanału stereo. Nie ma dekodowania
MP3 w chwili bodźca. Podmiana wymaga ponownego uruchomienia procedury. Zapis zawiera
nazwę pliku oraz SHA-256, żeby odróżniać wersje bodźców.

Generator: `python3 make_stimuli.py`; zachowuje istniejące pliki.
Opcja `--force` generuje je ponownie. Kontrola bez odtwarzania: `python3 psychopy_task.py --check`.
Nagrania należy odsłuchać: zbliżony poziom szczytowy nie oznacza identycznej głośności
ani dobrej rozróżnialności TA/TAK i NI/NIE. Początkowa cisza w podmienionym nagraniu
przesuwa faktyczny początek słowa względem markera.

Domyślnie blok zawiera 15 bodźców na każde ucho: 12 standardów i dokładnie 3 oddballe,
łącznie 30 bodźców, w tym 3 TA i 3 NI.
W obrębie każdego ucha przed pierwszym oddballem i pomiędzy kolejnymi są co najmniej
dwa standardy. Bodźce obu uszu są **przeplatane w czasie**; nie są odtwarzane jednocześnie.
Kolejność uszu jest losowana w parach, odstęp między onsetami wynosi 1,25 ± 0,05 s.
Blok trwa około 37,5 s, domyślnie jest 6 bloków. Parametry i seed są w `config.json`.
Domyślny odstęp ułatwia analizę pojedynczego bodźca w oknie −0,2…+1,0 s bez onsetu
następnego bodźca w tym oknie. Skrócenie odstępu może powodować nakładanie odpowiedzi.

## Konfiguracja BioSemi ustalona z nagrania

Odczytano `Recordings/sub-P001/ses-S001/eeg/sub-P001_ses-S001_task-Default_run-001_eeg.xdf`:

| Pole | Wartość |
|---|---|
| Nazwa LSL | `BioSemi` |
| source_id / komputer źródłowy | `EEG-PC2` |
| Próbkowanie | 512 Hz |
| Kanały | 89 |
| Indeks 0 | `Trig1` |
| Indeksy 1–64 | EEG `A1…A32`, `B1…B32` |
| Indeksy 65–72 | `EX1…EX8` |
| Indeksy 73–88 | `AUX1…AUX16` |
| Jednostki EEG | microvolts |

Metadane wymieniają referencję EX7/EX8 i `subtracted=No`.
Projekt zachowuje oryginalny sygnał bez odejmowania referencji, interpolacji lub
odrzucania kanałów. Opcjonalne filtry działają na ciągłym EEG przed epokowaniem;
wtedy zapisywane są obie wersje: filtrowana i surowa. Osoba tworząca model ma dostęp także do EXG,
AUX i triggera. Wygodny widok `.eeg_uv` wybiera wyłącznie kanały opisane jako EEG.

Przykładowy XDF ma 4883 próbki, około 9,53 s i jeden strumień EEG. Nie zawiera osobnego
strumienia markerów bodźców. Nie przypisujemy jego próbek do TAK/TA/NIE/NI.
Pełne metadane lokalnego nagrania zapisano w `recording_metadata.json` (ten plik
i nagranie nie są częścią repozytorium). Jeśli masz XDF, można je ponownie odczytać:

```sh
python3 inspect_xdf.py
python3 inspect_xdf.py --json
```

## Zapis okien i przekazanie do klasyfikatora

Zapis obejmuje **każdy** standard i oddball. Domyślne okno to −200…+1000 ms względem
zaplanowanego onsetu audio. Odbiornik czeka na próbki po bodźcu i zapisuje:

```text
data/<sesja>/
  config.json, layout.json, eeg_stream.xml
  markers.jsonl, status.jsonl, epochs.jsonl
  epochs/block-00/000001.npz
  epochs/block-00/000001.json
  ...
```

NPZ zawiera `data` (próbki × 89, oryginalne jednostki; po filtracji, jeśli ją włączono),
opcjonalne `raw_data` (oryginalne próbki), `timestamps` (LSL po korekcji
zegara), `time` (sekundy względem onsetu) i metadane JSON. Liczba próbek może się
różnić o próbkę zależnie od położenia markera względem próbkowania. Dane nie są
resamplowane. Brakujące lub nieprawidłowo zsynchronizowane fragmenty są zapisywane
z opisem problemu, zamiast wypełniania sztucznymi próbkami.

Przykład dostępu:

```python
from p300.dataset import iter_epochs

for epoch in iter_epochs("data/<sesja>", choice="TAK", kind="deviant", valid_for_analysis=True):
    eeg = epoch.eeg_uv                       # próbki × 64, µV
    time = epoch.time                        # sekundy względem onsetu
    late = eeg[(time >= 0.25) & (time <= 0.8)]
    all_channels = epoch.data                # także EXG, AUX i Trig1
    original_eeg = epoch.raw_eeg_uv           # oryginalne EEG, także przy włączonych filtrach
```

Dokładny kontrakt i sposoby zwracania wyniku opisano w **CLASSIFIER_API.md**.
Pole `choice` oznacza strumień bodźca, a nie odpowiedź uczestnika. `instructed_target`
opisuje przekazaną instrukcję; `actual_attention` pozostaje `unknown`. Żaden bodziec
nie otrzymuje automatycznej etykiety „P300 wystąpiło”. Ma to znaczenie szczególnie
przy późniejszej pracy z osobami z zaburzeniami świadomości.

## Synchronizacja i sprawdzenie

Dźwięki są wstępnie ładowane i planowane przez PsychoPy/PTB. Timestamp markera to
zaplanowany onset audio przeliczony z zegara PTB na LSL. Odbiorniki EEG i markerów
stosują `proc_clocksync` — korekcja zegara jest stosowana raz.
Zachowanie odpowiada dokumentacji [planowania audio PsychoPy](https://devdocs.psychopy.org/api/sound/playback.html)
i [synchronizacji LSL](https://labstreaminglayer.readthedocs.io/info/time_synchronization.html).

To nie jest pomiar rzeczywistego początku dźwięku w słuchawce. Przed analizą latencji
potrzebny jest pomiar opóźnienia/jittera toru audio i EEG, np. z pętlą audio/triggerem.
Ustawienie `epochs.audio_onset_offset_seconds` dodaje zmierzoną różnicę do onsetu
przy wycinaniu okien; wartość dodatnia oznacza późniejszy onset fizyczny. Oryginalny
timestamp markera również pozostaje w metadanych. Projekt nie odejmuje ponownie
opóźnień wpisanych przez BioSemi-App w metadane.

Sprawdzenia:

```sh
python3 -m unittest discover -s tests -v
python3 simulate_session.py
python3 -m tests.lsl_smoke
```

Sprawdzono eksport wszystkich kategorii, indeksy kanałów na dostarczonym XDF,
zachowanie próbek, etykiety instrukcji/nieznanej uwagi, braki danych, podmianę MP3,
opcjonalny interfejs dekodera oraz prawdziwy przesył LSL między procesami na danych
syntetycznych. Nie przeprowadzono pełnego testu prezentacji PsychoPy z działającym
wzmacniaczem i pomiarem onsetu audio. Testy nie mierzą skuteczności rozpoznawania P300.
