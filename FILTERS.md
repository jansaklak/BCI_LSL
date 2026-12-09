# Filtry ciągłego EEG przed epokowaniem

Moduł `p300/filters.py` filtruje kolejne paczki LSL **przed** przekazaniem ich do
bufora epok. Zachowuje stan przez cały strumień, także w przerwach między bodźcami
i blokami. Nie uruchamia filtra od nowa na każdym oknie, nie dokleja paddingu do
epok i nie korzysta z przyszłych próbek.

Modułu można też użyć niezależnie od PsychoPy i LSL:

```python
from p300.filters import ContinuousFilter

filt = ContinuousFilter({"enabled": True, "highpass_hz": 0.1,
                         "lowpass_hz": 30, "notch_hz": 50}, layout)
# Twórz obiekt raz; wywołuj wielokrotnie na kolejnych paczkach:
filtered_chunk, ready_mask = filt.process(samples, lsl_timestamps)
```

```text
BioSemi LSL → ContinuousFilter → bufor ciągły → wycięcie epoki → klasyfikator
                  │
                  └─ równolegle zachowane oryginalne próbki epoki
```

## Ustawienia w PsychoPy

Po aktualizacji uruchom na Windows `windows\setup.bat`, żeby doinstalować SciPy
w środowisku odbiornika, następnie odbiornik i procedurę jak dotychczas.
W początkowym oknie PsychoPy dostępne są:

- **Filtruj ciągłe EEG** — główny przełącznik; domyślnie wyłączony.
- **High-pass Hz** — wartość początkowa 0,1 Hz; `0` wyłącza ten stopień.
- **Low-pass Hz** — wartość początkowa 30 Hz; `0` wyłącza ten stopień.
- **Notch 50 Hz** — włączenie/wyłączenie filtra sieciowego.
- **Rząd HP/LP** — początkowo 2, osobno dla każdego stopnia Butterwortha.
- **Rozgrzewka filtrów** — początkowo 10 s; odbiornik może ją wydłużyć dla niskiego HP.

Pole HP/LP przyjmuje kropkę lub przecinek dziesiętny. Ustawienia są wysyłane do
odbiornika przez marker `configure_filters`; PsychoPy oczekuje potwierdzenia
`filters_configured` i następnie `filters_ready`. Przed kolejnymi blokami również
sprawdza gotowość. Połączenie lub brak napływających próbek nie jest zastępowane
samym odczekaniem czasu: rozgrzewka wymaga rzeczywistych próbek EEG.

Do trwałej zmiany wartości początkowych służy sekcja `filters` w `config.json`:

```json
{
  "enabled": false,
  "highpass_hz": 0.1,
  "lowpass_hz": 30.0,
  "notch_hz": 50.0,
  "notch_q": 30.0,
  "order": 2,
  "warmup_seconds": 10.0
}
```

`notch_q` można zmienić w konfiguracji; większe Q oznacza węższy notch. Częstotliwości
muszą być poniżej połowy nominalnego próbkowania, a HP mniejsze od LP. Gdy wszystkie
stopnie są wyłączone, dane przechodzą bez zmian. Zmiana ustawień jest zabroniona
w aktywnym bloku lub przy oczekujących epokach. Między blokami zmiana konfiguracji
czyści stary bufor i zaczyna nową rozgrzewkę; ponowne potwierdzenie identycznych
ustawień zachowuje dotychczasowy stan.

## Filtr i rozgrzewka

Łańcuch ma postać HP Butterworth → notch IIR → LP Butterworth. Współczynniki są
przechowywane jako sekcje SOS. Kolejne wywołania `scipy.signal.sosfilt` otrzymują
stan `zi` z poprzedniej paczki. Początek ciągłego segmentu jest inicjalizowany przez
`sosfilt_zi` i pierwszą próbkę każdego kanału. Dokumentacja:
[sosfilt](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.sosfilt.html),
[sosfilt_zi](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.sosfilt_zi.html),
[iirnotch](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.iirnotch.html).

Filtrowane są **wszystkie EEG oraz EXG**, w ich oryginalnych jednostkach. Dzięki temu
EEG, mastoidy EX7/EX8 i pozostałe EXG mają tę samą charakterystykę filtra. Trigger
i AUX nie są filtrowane. Moduł nie zmienia referencji; p300-amp odejmuje mastoidy
od filtrowanych kanałów ROI po wycięciu okna.

Filtr jest **przyczynowy**. Nie jest to zerofazowy `filtfilt`; charakterystyka fazowa
może zmienić kształt i obserwowaną latencję ERP. Timestampy próbek oraz markerów
pozostają bez przesunięcia; nie kompensujemy opóźnienia filtra jedną stałą.
Niski HP i rząd powinny być dobrane do analizowanego ERP, ponieważ filtrowanie może
zmieniać wolne komponenty: [omówienie filtrowania w MNE](https://mne.tools/stable/auto_tutorials/preprocessing/25_background_filtering.html).

Czas rozgrzewki to `max(warmup_seconds, order / (2 × highpass_hz))`, jeśli HP jest
włączony, albo podany czas przy wyłączonym HP. To ostrożna reguła początkowa, nie
gwarancja całkowitego zaniku stanów przejściowych. Przy HP 0,1 Hz i rzędzie 2 jest
to co najmniej 10 s. Gotowość przed bodźcami wymaga również dojrzałego fragmentu
sprzed bodźca, domyślnie 200 ms.

Przerwy większe niż `epochs.max_gap_samples`, cofnięcie timestampu lub niefinitywna
próbka EEG/EXG resetują stan. Po resecie rozgrzewka zaczyna się ponownie, a odbiornik
zapisuje zdarzenie `filter_reset`. Nie filtrujemy przez dziurę w sygnale i nie
wypełniamy jej sztucznymi próbkami.

## Zapis i interfejs do klasyfikatora

Gdy filtry są aktywne:

- `epoch.data` i `epoch.eeg_uv` zawierają dane **już filtrowane na strumieniu**.
- `epoch.raw_data` zawiera oryginalne 89 kanałów w tych samych chwilach czasu;
  `epoch.raw_eeg_uv` daje surowe 64 EEG w µV.
- NPZ przechowuje obie tablice oraz wspólne timestampy. Bez filtrów dodatkowa
  tablica `raw_data` nie jest zapisywana; `raw_eeg_uv` nadal działa.
- `metadata.filters` zawiera ustawienia, częstotliwość próbkowania, filtrowane
  kanały, SOS, czas rozgrzewki i stan resetów w chwili markera.
- `valid_timing` opisuje kompletność/czas próbek. **`valid_for_analysis`** wymaga
  dodatkowo, aby całe okno było po rozgrzewce. `filter_problems` opisuje jej naruszenie.

`p300-amp` dostaje dane po filtracji i odrzuca okna niegotowe do analizy.
Następnie odejmuje własną średnią −200…0 ms każdej epoki i każdego kanału ROI.
Ta korekcja baseline jest odejmowaniem stałej, nie ponowną filtracją na epokach.
Duże artefakty oczne sprawdza na **surowych EX1–EX4**, żeby low-pass nie ukrywał
mrugnięć. Nie wykonuje drugiego filtrowania na epokach. Dotychczasowe NPZ bez
filtrów pozostają czytelne.

Ustawienia użyte w sesji są zapisane również w jej `config.json`, markerach
i potwierdzeniach. Oddzielny klasyfikator powinien sprawdzić metadane przetwarzania
przed użyciem wcześniej wytrenowanego modelu. Pełny oryginalny strumień BioSemi
w LabRecorder pozostaje surowy; ten moduł go nie nadpisuje. Do ponownego
**ciągłego** filtrowania offline potrzebny jest ciągły zapis XDF, nie same surowe
wycinki epok.

## Sprawdzenia

Testy porównują wyjście dla całego sygnału i wielu paczek, charakterystykę pasmową,
niezmienność triggera/AUX, reset po przerwach/NaN, rozgrzewkę, potwierdzanie ustawień,
zapis raw/filtered oraz równość epoki z odpowiednim wycinkiem już przefiltrowanego
sygnału ciągłego. Syntetyczny ERP przechodzi przez cały odbiornik i p300-amp.

```sh
python -m unittest discover -s tests -v
```

Testy nie zastępują sprawdzenia audio, synchronizacji LSL i charakterystyki ERP
na docelowym stanowisku Windows z PsychoPy 2022.2.4 i wzmacniaczem.
