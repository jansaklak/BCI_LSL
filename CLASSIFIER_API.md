# Interfejs dla osoby tworzącej klasyfikator

Procedura i rejestracja działają samodzielnie. Nie ma treningu w `psychopy_task.py`
ani w `eeg_receiver.py`. Można użyć modelu zapisanego wcześniej; jego dobór,
walidacja, przetwarzanie EEG i sposób wyznaczania decyzji należą do osobnego modułu.
Dołączony moduł [p300-amp](P300_AMP.md) jest prostą implementacją amplitudową tego
interfejsu. Uruchomienie: `python eeg_receiver.py --classifier p300-amp`.

## 1. Pliki do analizy offline

```python
from p300.dataset import iter_epochs, iter_metadata
from p300.epochs import Epoch

# Wszystkie standardy lewego strumienia:
for epoch in iter_epochs("data/<sesja>", choice="TAK", kind="standard"):
    print(epoch.metadata["word"], epoch.eeg_uv.shape)

# Wszystkie oddballe prawego strumienia z bloków z instrukcją TAK:
for epoch in iter_epochs("data/<sesja>", choice="NIE", kind="deviant", instructed_target="TAK"):
    eeg = epoch.baseline_corrected_eeg()  # opcjonalna kopia; zapis nie jest modyfikowany

# Bloki bez znanego kierunku uwagi:
for item in iter_metadata("data/<sesja>", instructed_target=None):
    print(item["relative_path"])

epoch = Epoch.load("data/<sesja>/epochs/block-00/000001.npz")
```

Względne ścieżki w indeksie umożliwiają przenoszenie katalogów sesji.
NPZ otwiera się także bez klas projektu: `numpy.load(path, allow_pickle=False)`.

| Pole | Znaczenie |
|---|---|
| `epoch.data` | Próbki × wszystkie kanały; po opcjonalnej filtracji ciągłej, bez zmiany referencji |
| `epoch.raw_data` | Oryginalne próbki × wszystkie kanały; `None`, gdy nie było filtracji |
| `epoch.raw_eeg_uv` | Oryginalne EEG w µV; działa też dla dawnych plików bez `raw_data` |
| `epoch.timestamps` | Timestampy EEG we wspólnym lokalnym zegarze LSL |
| `epoch.time` | Czas każdej próbki względem `onset_lsl`, w sekundach |
| `epoch.eeg_uv` | Kopia próbki × kanały typu EEG, przeliczone na µV |
| `epoch.metadata["layout"]` | Nazwy, typy, jednostki, indeksy EEG i nominalne Hz |
| `stimulus` | `TAK_standard`, `TAK_deviant`, `NIE_standard`, `NIE_deviant` |
| `word`, `kind`, `ear`, `code` | Treść, standard/deviant, left/right, kod 11/12/21/22 |
| `choice` | Strumień bodźca TAK/NIE; **nie** rozpoznana odpowiedź |
| `session`, `block`, `trial` | Identyfikatory umożliwiające grupowanie i łączenie danych |
| `instructed_target` | Instrukcja dla bloku: TAK, NIE albo `None` |
| `is_instructed_stream` | Czy bodziec należy do wskazanego strumienia; `None`, gdy brak instrukcji |
| `is_instructed_oddball` | Oddball wskazanego strumienia; `None`, gdy brak instrukcji |
| `actual_attention` | Zawsze `unknown`; protokół nie potwierdza wykonania instrukcji |
| `marker_lsl`, `onset_lsl` | Marker po synchronizacji zegarów oraz onset użyty do wycięcia okna |
| `valid_timing`, `timing_problems` | Kompletność okna, przerwy, porządek timestampów; **nie** ocena artefaktów EEG |
| `valid_for_analysis`, `filter_problems` | Kompletność oraz cała epoka po rozgrzewce filtrów |
| `filters`, `data_kind` | Ustawienia ciągłych filtrów/SOS i oznaczenie `raw` albo `continuously_filtered` |
| `audio_file` | Ścieżka użytego pliku i SHA-256, kiedy wysyła go PsychoPy |

Okno ma domyślnie −0,2…+1,0 s. `baseline_seconds` podaje propozycję okna baseline
−0,2…0 s. Funkcja `baseline_corrected_eeg()` oblicza skorygowaną kopię na żądanie.
Odejmuje średnią tego przedziału w **tej samej epoce**, osobno dla każdego kanału;
oba końce przedziału są włączone. Suma i średnia skorygowanego baseline są bliskie
zeru. Nie jest to baseline wspólny dla bloku. `p300-amp` stosuje tę samą zasadę
do swoich kanałów ROI po odjęciu mastoidów.
Artefakty, uszkodzone elektrody i re-referencję trzeba obsłużyć w analizie.
Filtry można włączyć na strumieniu przed epokowaniem przez [moduł filtrów](FILTERS.md).
Sprawdź `valid_for_analysis` i `filters`; nie filtruj ponownie epoki, jeśli model
oczekuje danych po takim samym ciągłym przetwarzaniu.
Nie zakładaj stałej liczby próbek ani obecności P300 po każdym oddballu.

## 2. Moduł wywoływany przy każdym gotowym oknie

Skopiuj `classifier_plugins/template.py` pod własną nazwę. Eksportuj
`create_classifier(context)`. Fabryka jest wywoływana **raz** przy starcie odbiornika:
to miejsce na wczytanie gotowego modelu, bez treningu sesyjnego.

```python
from classifier_plugins.interface import Decision

class MyClassifier:
    def __init__(self, context):
        self.layout = context["layout"]
        # self.model = load_pretrained_model(...)

    def on_epoch(self, epoch):
        # Otrzymujesz KAŻDY standard i oddball po zebraniu całego okna.
        # Sprawdź jakość, wyznacz cechy, dopisz wynik do agregatora bloku.
        return None

    def on_block_end(self, block_id):
        # Po agregacji można zwrócić Decision("TAK"), Decision("NIE")
        # lub Decision("BRAK_DECYZJI"). None oznacza brak publikacji wyniku.
        return None

def create_classifier(context):
    return MyClassifier(context)
```

Uruchomienie:

```sh
python3 eeg_receiver.py --classifier classifier_plugins.template:create_classifier
```

Szablon niczego nie rozpoznaje i nie zwraca pozorowanych wyników.
Wynik lokalnie dołączonego modułu jest odbierany przez PsychoPy automatycznie.
Przy osobnym procesie zaznacz **Oczekuj wyniku zewnętrznego klasyfikatora**.
Wyniki są kierowane do odpowiedniej sesji i bloku, publikowane przez P300_Results
i wyświetlane przez PsychoPy. Błąd modułu jest raportowany, a zapis EEG trwa dalej.
Wywołania są synchroniczne; długie obliczenia wykonuj w osobnym procesie lub kolejce.
Po przerwaniu bloku zwykłe `on_block_end` nie jest wywoływane. Moduł może opcjonalnie
udostępnić `on_block_abort(block_id)` do wyczyszczenia stanu i zwrócenia braku decyzji.

## 3. Klasyfikator w osobnym procesie

Subskrybuj LSL `P300_Epochs` (1 kanał string, JSON). Każda wiadomość `event="epoch"`
zawiera metadane oraz `path` do już zamkniętego NPZ. Plik wczytasz przez `Epoch.load`.
Odbiorca na innym komputerze musi mieć dostęp do tych plików, np. przez współdzielony
katalog; same próbki nie są przesyłane w tym strumieniu powiadomień.

Koniec bloku otrzymasz na `P300_Status`: `event="block_complete"`, `session`, `block`.
Opublikuj wynik w osobnym outlecie **P300_Results**, typ `BCIResults`, 1 kanał string:

```json
{"event":"decision","session":"<id z markera>","block":"block-00","choice":"TAK","details":{}}
```

Dozwolone `choice`: TAK, NIE, BRAK_DECYZJI. Nie uruchamiaj dwóch outletów
P300_Results jednocześnie. Przy osobnym procesie uruchom odbiornik bez `--classifier`.
Przykładowe funkcje `outlet`, `inlet_by_name`, `send` są w `p300/lsl_io.py`.
`session` odczytasz również z P300_Markers, P300_Status lub metadanych NPZ.

Identyfikatory instrukcji i odpowiedzi bodźcowej nie są medyczną oceną świadomości.
Odbiornik celowo nie zamienia ich w prawdziwe etykiety uwagi czy obecności P300.
