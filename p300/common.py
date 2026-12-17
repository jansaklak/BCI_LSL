"""Configuration, JSON protocol and balanced auditory sequences (no EEG imports)."""
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHOICES = ("TAK", "NIE")
EARS = {"TAK": "left", "NIE": "right"}
WORDS = {"TAK_standard": "TAK", "TAK_deviant": "TA", "NIE_standard": "NIE", "NIE_deviant": "NI"}
CODES = {"TAK_standard": 11, "TAK_deviant": 12, "NIE_standard": 21, "NIE_deviant": 22}


def load_config(path=None):
    with open(path or ROOT / "config.json", encoding="utf-8") as handle:
        cfg = json.load(handle)
    task, ep = cfg["task"], cfg["epochs"]
    n, k, gap = (task[x] for x in (
        "trials_per_ear", "deviants_per_ear", "min_standards_between_deviants"))
    if not (k >= 1 and gap >= 1 and n >= k * (gap + 1)):
        raise ValueError("Za mało standardów na zadaną liczbę oddballi i odstępy.")
    if not (ep["window_seconds"][0] < 0 < ep["window_seconds"][1]):
        raise ValueError("Niepoprawne okno epoki.")
    if not (ep["window_seconds"][0] <= ep["baseline_seconds"][0]
            < ep["baseline_seconds"][1] <= 0):
        raise ValueError("Baseline musi zawierać się w części przed bodźcem.")
    if ep["buffer_seconds"] < (ep["window_seconds"][1] - ep["window_seconds"][0]
                                + ep["wait_for_eeg_seconds"] + 2):
        raise ValueError("Bufor EEG jest zbyt krótki w stosunku do okna i limitu oczekiwania.")
    if task["soa_seconds"] - task["jitter_seconds"] <= task["audio_schedule_ahead_seconds"]:
        raise ValueError("SOA musi być większe niż zapas planowania dźwięku.")
    if task["blocks"] < 2 or task["blocks"] % 2:
        raise ValueError("Ustaw parzystą liczbę bloków, minimum 2.")
    if not 0 < task["volume"] <= 1:
        raise ValueError("Głośność musi być w zakresie (0, 1].")
    return cfg


def encode(message):
    return json.dumps(message, ensure_ascii=False, allow_nan=False)


def sequence(cfg, rng):
    """Fixed rare counts, initial standards and gaps within EACH ear stream.

    Ear order is shuffled in pairs; timestamps have independent jitter. The two
    ear streams are interleaved, not mixed simultaneously.
    """
    task = cfg["task"]
    n, k, gap = (task[x] for x in (
        "trials_per_ear", "deviants_per_ear", "min_standards_between_deviants"))
    streams = {}
    for choice in CHOICES:
        # Compress mandatory standard runs, then sample positions uniformly.
        positions = sorted(rng.sample(range(n - gap * k), k))
        positions = {pos + gap * (i + 1) for i, pos in enumerate(positions)}
        streams[choice] = ["deviant" if i in positions else "standard" for i in range(n)]
    trials = []
    for i in range(n):
        pair = list(CHOICES)
        rng.shuffle(pair)
        for choice in pair:
            kind = streams[choice][i]
            trials.append({"trial": len(trials), "choice": choice,
                           "ear": EARS[choice], "kind": kind,
                           "stimulus": f"{choice}_{kind}",
                           "word": WORDS[f"{choice}_{kind}"],
                           "code": CODES[f"{choice}_{kind}"]})
    return trials


def instructed_targets(cfg, rng):
    targets = list(CHOICES) * (cfg["task"]["blocks"] // 2)
    rng.shuffle(targets)
    return targets


def bci_questions(cfg):
    """Return normalized list of {'id': ..., 'text': ...} dicts from cfg['questions']."""
    raw = cfg.get("questions")
    if not isinstance(raw, list) or not raw:
        raise ValueError("Brak listy pytań w konfiguracji (klucz 'questions').")
    questions = []
    for index, item in enumerate(raw, start=1):
        if isinstance(item, str):
            text = item.strip()
            qid = f"q{index}"
        elif isinstance(item, dict):
            text = str(item.get("text", "")).strip()
            qid = str(item.get("id") or f"q{index}").strip()
        else:
            raise ValueError(f"Niepoprawny wpis pytania nr {index} w 'questions'.")
        if not text:
            raise ValueError(f"Puste pytanie nr {index} w 'questions'.")
        questions.append({"id": qid, "text": text})
    return questions


def new_rng(cfg):
    return random.Random(cfg["task"]["seed"])
