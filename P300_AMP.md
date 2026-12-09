# p300-amp: porównanie amplitudy bez treningu

Każda próba decyzyjna jest jednym blokiem: **3 TA + 3 NI**, a ponadto 12 zwykłych
TAK i 12 zwykłych NIE. Łącznie 30 bodźców; domyślny blok trwa około 37,5 s.
Klasyfikator oczekuje dokładnie 3 poprawnych oddballi każdego rodzaju i wszystkich
30 opisanych okien. Stan baseline i odpowiedzi jest zerowany dla kolejnego bloku.

## Uruchomienie

Na Windows uruchom **`windows\p300-amp.bat`**, a następnie procedurę w PsychoPy Coder.
Alternatywnie w terminalu:

```sh
python eeg_receiver.py --classifier p300-amp
```

Wynik dołączonego modułu jest automatycznie odbierany i wyświetlany przez PsychoPy.
Opcja **Oczekuj wyniku zewnętrznego klasyfikatora** jest potrzebna tylko przy
klasyfikatorze działającym w osobnym procesie. Odbiornik bez `--classifier` nadal
może służyć wyłącznie do zapisu surowych okien. Nie ma uczenia ani kalibracji modelu.

## Kanały i przetwarzanie

Konfiguracja `p300_amp` w `config.json` zawiera:

- ROI: A31, A32, B16, odpowiadające Pz, CPz, Cz przy standardowym przypisaniu
  BioSemi 64. Założenie kolejności kabli trzeba porównać z własną konfiguracją;
  w strumieniu nie ma współrzędnych elektrod. Przykład tego przypisania:
  [opis zestawu BioSemi 64 w OpenNeuro](https://github.com/OpenNeuroDatasets/ds004514/blob/main/README).
- Referencja: średnia EX7 i EX8 (potwierdzone przez użytkownika lewy i prawy mastoid).
  Jest odejmowana od ROI próbka po próbce.
- EOG: EX1−EX2 (pionowo) i EX3−EX4 (poziomo), zgodnie z opisem elektrod twarzowych.
- Okno baseline: **−200…0 ms**, wyłącznie próbki sprzed bodźca.
- Okno odpowiedzi: **300…600 ms** od zaplanowanego onsetu audio z uwzględnieniem
  skonfigurowanej korekty opóźnienia.

300–600 ms jest domyślnym oknem do porównania średniej dodatniej odpowiedzi.
W badaniach słuchowego oddballu z bodźcami mowy stosowano również takie okno:
[P300 as an index of speech-in-noise understanding](https://pmc.ncbi.nlm.nih.gov/articles/PMC11879943/).
Nie jest to indywidualnie wyznaczona latencja; opóźniona odpowiedź może wypaść poza
tym zakresem. Okno jest edytowalne, np. na 300–800 ms. Przedziały 200–300 ms mogą
obejmować wcześniejsze komponenty słuchowe:
[ERP u osób niereagujących behawioralnie](https://pmc.ncbi.nlm.nih.gov/articles/PMC8301772/).

Moduł nie zmienia zapisów NPZ. Otrzymuje dane po opcjonalnej
[filtracji ciągłej](FILTERS.md) i nie filtruje samych epok. Nie stosuje korekcji EOG;
jedynie odrzuca z analizy okna z przerwami, rozgrzewką filtrów, nieprawidłowymi wartościami,
przerwanym audio lub zbyt dużymi wahaniami EEG/EOG. Domyślne progi peak-to-peak
wynoszą 150 µV i dotyczą zakresu −200…600 ms. To nastawy prototypu, nie wyznaczone
na danych konkretnego uczestnika progi skuteczności.
EOG jest sprawdzane na surowych EX1–EX4, także kiedy EEG i referencja są filtrowane.

## Baseline i wynik

1. Dla każdego poprawnego standardu i oddballu obliczana jest średnia baseline
   **tej konkretnej epoki**, osobno dla każdego kanału ROI po odjęciu referencji
   mastoidalnej. Przedział −200…0 ms obejmuje oba końce, jeśli są tam próbki.
2. Ta średnia jest odejmowana od wszystkich próbek danego kanału w tej samej
   epoce. W rezultacie suma i średnia jej próbek baseline są bliskie zeru
   z dokładnością numeryczną. Nie ma wspólnego baseline dla całego bloku.
3. Dla każdego oddballu obliczana jest średnia 300–600 ms **po jego własnej
   korekcji baseline**, a następnie wynik jest uśredniany po trzech kanałach ROI.
4. Powstają trzy amplitudy dla TA oraz trzy dla NI. Porównywane są ich średnie.
   Nie jest wybierane największe maksimum wśród trzech odpowiedzi.

W zapisie skrótowym, gdzie `x_i` to EEG po odjęciu mastoidów:

```text
B_i[channel] = średnia −200…0 ms z epoki i, osobno dla kanału
x_i_corr     = x_i − B_i
suma(x_i_corr w −200…0 ms) ≈ 0, osobno dla każdego kanału
A_i          = średnia po ROI i czasie 300…600 ms z x_i_corr
A_TAK     = średnia z dokładnie 3 wartości A_i dla TA
A_NIE     = średnia z dokładnie 3 wartości A_i dla NI
```

Korekcja jest odejmowaniem stałej, a nie filtrowaniem epoki. Dotyczy kopii danych
używanej w analizie; `epoch.data` i surowy zapis nie są nadpisywane. Niezależnie
można uzyskać skorygowaną kopię wszystkich EEG przez `epoch.baseline_corrected_eeg()`
albo użyć `p300.baseline.correct_baseline(data, times, window)`.

Standardy nie zmieniają baseline ani amplitudy żadnego oddballu. Ich własne,
już wycentrowane odcinki prestimulus są jednak uwzględniane w pomocniczej ocenie
szumu. Dzielimy baseline każdej epoki na dwie połowy (domyślnie po około 100 ms),
obliczamy średnie ROI w tych połowach, a następnie `1.4826 × MAD` tych wartości
ze wszystkich poprawnych bodźców. Stałe różnice offsetu pomiędzy epokami nie
podnoszą tego progu. Jest to wskaźnik wahań, nie prawdopodobieństwo P300 ani
przedział ufności. Samo odjęcie średniej nie usuwa zmiennego w czasie dryfu.

Zwracane jest TAK albo NIE, jeśli większa średnia wynosi co najmniej 0,5 µV,
a różnica przekracza `max(0,5 µV, baseline_noise_multiplier × szum baseline)`.
Progi można zmienić w konfiguracji. Przy remisie, zbyt małej dodatniej odpowiedzi,
artefaktach zabierających którykolwiek z trzech oddballi, błędnej liczbie bodźców
lub niepełnym bloku zwracane jest **BRAK_DECYZJI** z przyczyną. Nie przenosimy
odpowiedzi z poprzedniego bloku, aby uzupełnić brakujące oddballe.

## Odczyt i sprawdzenie

Wynik trafia przez `P300_Results` do PsychoPy, a także do `decisions.jsonl` w
katalogu sesji. Pole `details` zawiera m.in. trzy amplitudy dla każdej odpowiedzi,
ich średnie, baseline każdego kanału **osobno dla każdej epoki**, liczbę standardów
i oddballi po korekcji, maksymalną bezwzględną sumę reszt baseline,
liczbę odrzuconych okien i zastosowany próg różnicy.
Wartości odejmowane w każdej epoce są w `details.baselines_uv_by_epoch`, a kontrola
zerowej sumy baseline w `details.baseline_sum_max_abs_uv`.

Testy:

```sh
python -m unittest discover -s tests -v
python -m tests.lsl_smoke --classifier p300-amp
```

Sprawdzana jest arytmetyka baseline, referencja, okno czasowe, uśrednianie trzech
odpowiedzi, artefakty i transport wyników. Syntetyczny ERP pozwala sprawdzić
zwrot TAK i NIE przez odbiornik, a sam szum powinien dać brak decyzji.
W bieżącym środowisku test sieciowy nowego modułu zatrzymał się na wykrywaniu
syntetycznego źródła EEG przez LSL, przed uruchomieniem klasyfikatora. Testy
obliczeń i integracja modułu z odbiornikiem na danych syntetycznych przeszły;
przesył nowego wyniku między procesami wymaga potwierdzenia na komputerze docelowym.
Trzy oddballe na stronę dają niewiele danych: ten prosty wskaźnik amplitudy nie
potwierdza obecności P300, wykonania instrukcji ani poziomu świadomości.
