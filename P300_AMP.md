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
   osobno dla każdego kanału ROI po odjęciu referencji mastoidalnej.
2. Po końcu bloku te średnie są uśredniane z jednakową wagą dla każdego bodźca.
   Powstaje wspólny baseline bloku. Także standardy występujące **po ostatnim
   oddballu** wchodzą do tego obliczenia. Baseline nie jest liczony z całej epoki
   ani z fragmentu po bodźcu.
3. Dla każdego oddballu obliczana jest średnia 300–600 ms, odejmowany jest wspólny
   baseline, a następnie wynik jest uśredniany po trzech kanałach ROI.
4. Powstają trzy amplitudy dla TA oraz trzy dla NI. Porównywane są ich średnie.
   Nie jest wybierane największe maksimum wśród trzech odpowiedzi.

W zapisie skrótowym, gdzie `x_i` to EEG po odjęciu mastoidów:

```text
B[channel] = średnia po wszystkich poprawnych bodźcach i czasie −200…0 ms
A_i       = średnia po ROI i czasie 300…600 ms z (x_i − B)
A_TAK     = średnia z dokładnie 3 wartości A_i dla TA
A_NIE     = średnia z dokładnie 3 wartości A_i dla NI
```

Wspólny baseline przesuwa obie amplitudy o tę samą wartość; sam nie tworzy różnicy
TAK−NIE. Zmienność średnich prestimulus służy też do oszacowania poziomu wahań
baseline: `1.4826 × MAD` po średnich ROI z kolejnych bodźców. Nie jest to
prawdopodobieństwo P300 ani przedział ufności. Wspólny baseline może być podatny
na dryf w obrębie bloku; zapis surowych danych umożliwia ocenę i zmianę metody.

Zwracane jest TAK albo NIE, jeśli większa średnia wynosi co najmniej 0,5 µV,
a różnica przekracza `max(0,5 µV, baseline_noise_multiplier × szum baseline)`.
Progi można zmienić w konfiguracji. Przy remisie, zbyt małej dodatniej odpowiedzi,
artefaktach zabierających którykolwiek z trzech oddballi, błędnej liczbie bodźców
lub niepełnym bloku zwracane jest **BRAK_DECYZJI** z przyczyną. Nie przenosimy
odpowiedzi z poprzedniego bloku, aby uzupełnić brakujące oddballe.

## Odczyt i sprawdzenie

Wynik trafia przez `P300_Results` do PsychoPy, a także do `decisions.jsonl` w
katalogu sesji. Pole `details` zawiera m.in. trzy amplitudy dla każdej odpowiedzi,
ich średnie, baseline każdego kanału, liczbę standardów/oddballi użytych w baseline,
liczbę odrzuconych okien i zastosowany próg różnicy.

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
