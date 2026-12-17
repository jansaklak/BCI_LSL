"""Open in PsychoPy Coder and Run; eeg_receiver.py runs in a separate terminal."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import uuid

# Coder may execute this file without adding its directory to sys.path.
# Resolve imports relative to the saved script, rather than the working directory.
PROJECT_DIRECTORY = Path(__file__).resolve().parent
if not (PROJECT_DIRECTORY / "p300" / "__init__.py").is_file():
    raise RuntimeError(
        "Brak katalogu p300 obok psychopy_task.py. Pobierz i rozpakuj cały katalog "
        "projektu BCI_LSL, a następnie otwórz psychopy_task.py z tego katalogu. "
        "Nie kopiuj samego skryptu do innego folderu."
    )
sys.path.insert(0, str(PROJECT_DIRECTORY))

from p300.audio import decode_stimuli
from p300.common import ROOT, bci_questions, instructed_targets, load_config, new_rng, sequence
from p300.filters import DEFAULT_FILTERS, filter_settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config")
    parser.add_argument("--check", action="store_true", help="Sprawdź MP3 bez otwierania okna/dźwięku")
    args = parser.parse_args()
    cfg = load_config(args.config)
    arrays = decode_stimuli(cfg)
    if args.check:
        for key, array in arrays.items():
            print(key, f"{len(array) / cfg['task']['sample_rate']:.3f} s", array.shape)
        return

    from psychopy import prefs
    prefs.hardware["audioLib"] = ["ptb"]
    prefs.hardware["audioLatencyMode"] = 3
    from psychopy import core, event, gui, visual
    from p300.psychopy_audio import create_ptb_sounds
    import psychtoolbox as ptb
    from pylsl import local_clock
    from p300.lsl_io import ResultClient, inlet_by_name, outlet, send

    filters = {**DEFAULT_FILTERS, **cfg.get("filters", {})}
    options = {
        "Tryb": ["BCI — lista pytań", "Swobodny wybór / rejestracja", "Rejestracja ze wskazaną stroną", "Test słuchawek"],
        "Oczekuj wyniku zewnętrznego klasyfikatora": False,
        "Pauza po wyniku BCI (s, 0 = SPACJA)": "0",
        "Filtruj ciągłe EEG": filters["enabled"],
        "High-pass Hz (0 = wyłącz)": str(filters["highpass_hz"] or 0),
        "Low-pass Hz (0 = wyłącz)": str(filters["lowpass_hz"] or 0),
        "Notch 50 Hz": filters["notch_hz"] is not None,
        "Rząd HP/LP": str(filters["order"]),
        "Rozgrzewka filtrów (sekundy)": str(filters["warmup_seconds"]),
    }
    dialog = gui.DlgFromDict(options, title="Słuchowe BCI — TAK / NIE", sortKeys=False)
    if not dialog.OK:
        return
    mode, feedback = options["Tryb"], options["Oczekuj wyniku zewnętrznego klasyfikatora"]
    try:
        bci_pause_seconds = float(options["Pauza po wyniku BCI (s, 0 = SPACJA)"].replace(",", "."))
        if bci_pause_seconds < 0:
            raise ValueError("Pauza po wyniku BCI nie może być ujemna.")
        questions = bci_questions(cfg) if mode == "BCI — lista pytań" else []
    except ValueError as exc:
        error = gui.Dlg(title="Niepoprawne ustawienia procedury")
        error.addText(str(exc))
        error.show()
        return
    try:
        cfg["filters"] = filter_settings({**filters,
            "enabled": options["Filtruj ciągłe EEG"],
            "highpass_hz": options["High-pass Hz (0 = wyłącz)"].replace(",", "."),
            "lowpass_hz": options["Low-pass Hz (0 = wyłącz)"].replace(",", "."),
            "notch_hz": 50. if options["Notch 50 Hz"] else None,
            "order": options["Rząd HP/LP"],
            "warmup_seconds": options["Rozgrzewka filtrów (sekundy)"].replace(",", "."),
        }, cfg["eeg"]["expected_srate"])
    except ValueError as exc:
        error = gui.Dlg(title="Niepoprawne ustawienia filtrów")
        error.addText(str(exc))
        error.show()
        return
    win = visual.Window(size=(1100, 750), fullscr=cfg["task"]["full_screen"],
                        color=(-0.9, -0.9, -0.9), units="height")
    text = visual.TextStim(win, height=0.042, wrapWidth=1.35, color="white")
    sounds = {}
    session = uuid.uuid4().hex
    markers = status_inlet = decision_inlet = None
    status_client = decision_client = None
    rng = new_rng(cfg)
    task = cfg["task"]
    log_path = ROOT / "data" / f"psychopy-{session}.jsonl"
    log_path.parent.mkdir(exist_ok=True)
    assets = {}
    for key, filename in cfg["stimuli"].items():
        path = ROOT / filename
        assets[key] = {"filename": filename, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    def show(message):
        text.text = message
        text.draw()
        win.flip()

    def keys():
        pressed = event.getKeys()
        if "escape" in pressed:
            raise KeyboardInterrupt
        return pressed

    def pause(seconds):
        until = time.perf_counter() + seconds
        while time.perf_counter() < until:
            keys()
            core.wait(0.005)

    def space(message):
        event.clearEvents()
        show(message + "\n\nSPACJA — kontynuuj     ESC — zakończ")
        while "space" not in keys():
            core.wait(0.01)

    def marker(event_name, timestamp=None, **payload):
        msg = {"event": event_name, "session": session, **payload}
        stamp = local_clock() if timestamp is None else timestamp
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({**msg, "timestamp": stamp}, ensure_ascii=False) + "\n")
        send(markers, msg, stamp)

    def wait_result(client, event_name, block=None, seconds=30):
        until = time.perf_counter() + seconds
        while time.perf_counter() < until:
            keys()
            result = client.take(event_name, block)
            if result:
                return result
            core.wait(0.005)
        raise RuntimeError(f"Brak odpowiedzi {event_name}. Sprawdź odbiornik EEG / klasyfikator.")

    def run_block(block_id, instructed_target, question=None, question_index=None, total_questions=None):
        if question is not None:
            space(f"Pytanie {question_index}/{total_questions}:\n{question['text']}\n\n"
                  "TAK — licz rzadkie „TA” w LEWYM uchu.\n"
                  "NIE — licz rzadkie „NI” w PRAWYM uchu.\n\n"
                  "Operator: SPACJA uruchamia blok.")
        elif instructed_target:
            word, side = ("TA", "lewym") if instructed_target == "TAK" else ("NI", "prawym")
            space(f"Instrukcja: {instructed_target}\n\nLicz w myślach rzadkie „{word}” w {side} uchu.\n"
                  "Ignoruj dźwięki z drugiego ucha.\n\nOperator: SPACJA uruchamia blok.")
        else:
            space("Wybierz odpowiedź i utrzymuj uwagę przez cały blok.\n\n"
                  "TAK: licz rzadkie „TA” w LEWYM uchu.\n"
                  "NIE: licz rzadkie „NI” w PRAWYM uchu.\n\nOperator: SPACJA uruchamia blok.")
        show("Sprawdzanie gotowości ciągłego EEG…")
        marker("wait_filters")
        wait_result(status_client, "filters_ready", seconds=max(30., 2 * warmup + 15))
        block_mode = "bci_question" if question is not None else ("instructed" if instructed_target else "free")
        block_meta = {"question_id": question["id"], "question_text": question["text"]} if question is not None else {}
        marker("block_start", block=block_id, mode=block_mode,
               instructed_target=instructed_target, **block_meta)
        show(f"Pytanie: {question['text']}\n\n+" if question is not None else "+")
        pause(1.)
        next_onset = ptb.GetSecs() + task["audio_schedule_ahead_seconds"] + 0.05
        for trial in sequence(cfg, rng):
            while ptb.GetSecs() < next_onset - task["audio_schedule_ahead_seconds"]:
                keys()
                core.wait(0.002)
            if next_onset - ptb.GetSecs() < 0.03:
                raise RuntimeError("Spóźnione planowanie audio. Zamknij obciążające aplikacje i powtórz blok.")
            before = local_clock()
            ptb_now = ptb.GetSecs()
            after = local_clock()
            onset_lsl = (before + after) / 2 + next_onset - ptb_now
            sounds[trial["stimulus"]].play(when=next_onset)
            marker("stimulus", timestamp=onset_lsl, block=block_id,
                   audio_file=assets[trial["stimulus"]],
                   audio_duration_seconds=len(arrays[trial["stimulus"]]) / task["sample_rate"],
                   scheduling_lead_seconds=next_onset - ptb_now, **trial)
            next_onset += task["soa_seconds"] + rng.uniform(-task["jitter_seconds"], task["jitter_seconds"])
        until = onset_lsl + cfg["epochs"]["window_seconds"][1] + max(
            0., cfg["epochs"]["audio_onset_offset_seconds"]) + 0.2
        while local_clock() < until:
            keys()
            core.wait(0.005)
        marker("block_end", block=block_id)
        show("Zapisywanie okien EEG…")
        return wait_result(status_client, "block_complete", block_id)

    try:
        show("Przygotowanie dźwięków…")
        sounds = create_ptb_sounds(arrays, task)
        if mode == "Test słuchawek":
            space("Za chwilę: TAK i TA tylko w lewym uchu, następnie NIE i NI tylko w prawym.\n"
                  "Sprawdź strony słuchawek i wygodną głośność.")
            for name in ("TAK_standard", "TAK_deviant", "NIE_standard", "NIE_deviant"):
                show(name.replace("_", " "))
                sounds[name].play(when=ptb.GetSecs() + 0.15)
                pause(1.5)
            space("Test zakończony. SPACJA zamknie okno.")
            return

        show("Połączenie z odbiornikiem LSL…\nUruchom eeg_receiver.py.")
        markers = outlet(cfg["lsl"]["markers"], "Markers", f"p300-psychopy-{session}")
        status_inlet = inlet_by_name(cfg["lsl"]["status"], cfg["lsl"]["resolve_timeout"])
        status_client = ResultClient(status_inlet, session)
        deadline = time.perf_counter() + cfg["lsl"]["resolve_timeout"]
        ready = None
        while ready is None and time.perf_counter() < deadline:
            marker("hello")
            pause(0.3)
            ready = status_client.take("ready")
        if ready is None:
            raise RuntimeError("Odbiornik nie potwierdził połączenia. Sprawdź eeg_receiver.py i EEG.")
        show("Ustawianie filtrów ciągłego EEG…")
        marker("configure_filters", filters=cfg["filters"])
        configured = wait_result(status_client, "filters_configured")
        warmup = configured["filters"]["warmup_seconds"]
        show(f"Przygotowanie ciągłego EEG…\nRozgrzewka filtrów: {warmup:g} s.\n"
             "Bodźce rozpoczną się po potwierdzeniu gotowości odbiornika.")
        wait_result(status_client, "filters_ready", seconds=max(30., 2 * warmup + 15))
        marker("session_info", config=cfg, assets=assets)
        feedback = bool(feedback or ready.get("classifier_attached"))
        if mode == "BCI — lista pytań" and not feedback:
            raise RuntimeError("Tryb BCI wymaga uruchomionego klasyfikatora (np. eeg_receiver.py --classifier p300-amp) "
                               "lub zaznaczenia opcji oczekiwania na zewnętrzny klasyfikator.")
        if feedback:
            decision_inlet = inlet_by_name(cfg["lsl"]["results"], cfg["lsl"]["resolve_timeout"])
            decision_client = ResultClient(decision_inlet, session)

        if mode == "BCI — lista pytań":
            items = [(None, q) for q in questions]
        elif mode == "Rejestracja ze wskazaną stroną":
            items = [(target, None) for target in instructed_targets(cfg, rng)]
        else:
            items = [(None, None) for _ in range(task["blocks"])]

        bci_answers = []
        total_items = len(items)
        for i, (target, question) in enumerate(items):
            block_id = f"block-{i:02d}"
            result = run_block(block_id, target, question=question,
                               question_index=i + 1, total_questions=total_items)
            if feedback:
                show("Oczekiwanie na wynik klasyfikatora…")
                decision = wait_result(decision_client, "decision", block_id)
                choice_label = ("Klasyfikator nie wydał decyzji." if decision["choice"] == "BRAK_DECYZJI"
                                else f"Wybrano: {decision['choice']}")
                shown = f"Pytanie: {question['text']}\n\n{choice_label}" if question is not None else choice_label
                detail = decision.get("details", {})
                if decision["choice"] == "BRAK_DECYZJI" and detail.get("message"):
                    shown += "\n" + detail["message"]
                if detail.get("classifier") == "p300-amp" and detail.get("amplitudes_uv"):
                    amps = detail["amplitudes_uv"]
                    shown += f"\nAmplituda: TAK {amps['TAK']:.2f} µV; NIE {amps['NIE']:.2f} µV"
                if question is not None:
                    bci_answers.append({
                        "block": block_id,
                        "question_id": question["id"],
                        "question_text": question["text"],
                        "choice": decision["choice"],
                        "details": detail,
                    })
            else:
                shown = f"Zapisano blok {i + 1}/{total_items}."
            summary_line = f"{shown}\nOkna: {result['saved']}; niegotowe lub z przerwami: {result['invalid_timing']}."
            if question is not None and bci_pause_seconds > 0:
                show(f"{summary_line}\n\nKolejne pytanie za {bci_pause_seconds:g} s… (ESC — zakończ)")
                pause(bci_pause_seconds)
            else:
                space(summary_line)

        if mode == "BCI — lista pytań" and bci_answers:
            answers_path = ROOT / "data" / f"psychopy-{session}-answers.json"
            answers_path.write_text(json.dumps(bci_answers, ensure_ascii=False, indent=2), encoding="utf-8")
            lines = ["Podsumowanie odpowiedzi BCI:\n"]
            for idx, item in enumerate(bci_answers, start=1):
                lines.append(f"{idx}. {item['question_text']} → {item['choice']}")
            space("\n".join(lines))
    except KeyboardInterrupt:
        if markers is not None:
            marker("abort")
    except Exception as exc:
        if markers is not None:
            marker("abort")
        print(f"BŁĄD: {exc}", flush=True)
        space(f"Błąd:\n{exc}")
    finally:
        for snd in sounds.values():
            snd.stop()
        for inlet in (status_inlet, decision_inlet):
            if inlet is not None:
                inlet.close_stream()
        win.close()


if __name__ == "__main__":
    main()
