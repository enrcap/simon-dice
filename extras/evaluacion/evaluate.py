"""Cruza registros reales con anotaciones humanas, sin inventar resultados."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import statistics
import sys

LABELS = ("none", "left", "right", "both", "squat", "jump")
FIELDS = ("session", "attempt_id", "player_id", "expected_gesture", "expected_eliminated", "notes")


def read_sessions(paths):
    records, attempts, timings = {}, {}, []
    names = set()
    for path in paths:
        path = Path(path)
        if path.name in names:
            raise ValueError(f"Nombre de sesión repetido: {path.name}")
        names.add(path.name)
        events, opens, settings = {}, {}, {}
        rows = []
        with path.open(encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as error:
                    raise ValueError(f"JSON inválido en {path.name}:{line_number}") from error
        for row in rows:
            attempt = row.get("attempt_id")
            if row.get("kind") == "session_start":
                settings = row.get("settings", {})
            if row.get("kind") == "response_open":
                opens[attempt] = row
            if row.get("kind") == "gesture":
                event = row.get("event", {})
                if "player_id" in event:
                    events.setdefault((attempt, int(event["player_id"])), []).append(event)
        for row in rows:
            if row.get("kind") != "round_result":
                continue
            if "attempt_id" not in row:
                raise ValueError(f"Falta attempt_id en resultado de {path.name}")
            attempt = int(row["attempt_id"])
            result = row["result"]
            attempt_key = (path.name, attempt)
            if attempt_key in attempts:
                raise ValueError(f"Resultado duplicado: {attempt_key}")
            attempts[attempt_key] = result
            window = opens.get(attempt, {})
            audio_end = window.get("audio_end", float("inf"))
            scoring_start = window.get("scoring_start", audio_end)
            if "deadline" in window:
                deadline = window["deadline"]
            elif settings:
                duration = max(settings.get("minimum_response", 1.5),
                               settings.get("response_seconds", 3.0)
                               - (result.get("round_number", 1) - 1) * settings.get("speedup", 0.08))
                deadline = audio_end + duration
            else:
                deadline = float("inf")
            confirmation_deadline = window.get("confirmation_deadline", deadline)
            for pid_string, player in result.get("players", {}).items():
                pid = int(pid_string)
                eligible = [e for e in events.get((attempt, pid), [])
                            if scoring_start <= e.get("started_at", -1) <= deadline
                            and e.get("confirmed_at", float("inf")) <= confirmation_deadline]
                event = player.get("event") or (eligible[0] if eligible else None)
                key = (path.name, attempt, pid)
                records[key] = {"gesture": event["gesture"] if event else "none",
                                "eliminated": bool(player["eliminated"]),
                                "invalid": bool(result.get("invalid")),
                                "reason": player.get("reason", ""),
                                "round_number": result.get("round_number"),
                                "event": event}
                if event and not result.get("invalid"):
                    latency = event["confirmed_at"] - event["started_at"]
                    if latency >= 0:
                        timings.append(latency)
    return records, attempts, timings


def write_template(records, destination):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Do not prefill reference labels with system predictions: annotation must be independent.
    with destination.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        for (session, attempt, player_id), record in sorted(records.items()):
            writer.writerow({"session": session, "attempt_id": attempt, "player_id": player_id,
                             "notes": "Ronda invalidada" if record["invalid"] else ""})


def percentile(values, fraction):
    if not values:
        return None
    values = sorted(values)
    index = (len(values) - 1) * fraction
    low = int(index)
    high = min(low + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (index - low)


def evaluate(records, attempts, timings, annotation_path):
    confusion = {expected: {actual: 0 for actual in LABELS} for expected in LABELS}
    annotated, skipped, false_eliminations, missed_eliminations = 0, 0, 0, 0
    should_survive, should_eliminate = 0, 0
    errors, seen = [], set()
    with Path(annotation_path).open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if not set(FIELDS[:-1]).issubset(reader.fieldnames or []):
            raise ValueError(f"El CSV debe contener: {', '.join(FIELDS)}")
        for row in reader:
            key = (row["session"], int(row["attempt_id"]), int(row["player_id"]))
            if key in seen:
                raise ValueError(f"Anotación duplicada: {key}")
            seen.add(key)
            if key not in records:
                raise ValueError(f"No existe el resultado anotado: {key}")
            prediction = records[key]
            if prediction["invalid"]:
                skipped += 1
                continue
            expected = row["expected_gesture"].strip().lower()
            eliminated = row["expected_eliminated"].strip()
            if not expected and not eliminated:
                skipped += 1
                continue
            if expected not in LABELS or eliminated not in ("0", "1"):
                raise ValueError(f"Etiqueta inválida en {key}: usa {LABELS} y eliminación 0/1")
            expected_eliminated = eliminated == "1"
            actual = prediction["gesture"]
            confusion[expected][actual] += 1
            annotated += 1
            should_survive += int(not expected_eliminated)
            should_eliminate += int(expected_eliminated)
            false_eliminations += int(prediction["eliminated"] and not expected_eliminated)
            missed_eliminations += int(not prediction["eliminated"] and expected_eliminated)
            if actual != expected or prediction["eliminated"] != expected_eliminated:
                errors.append({"session": key[0], "attempt_id": key[1], "player_id": key[2],
                               "expected_gesture": expected, "detected_gesture": actual,
                               "expected_eliminated": expected_eliminated,
                               "eliminated": prediction["eliminated"],
                               "reason": prediction["reason"], "notes": row.get("notes", "")})
    invalid = sum(bool(result.get("invalid")) for result in attempts.values())
    confusions = sum(count for expected, cells in confusion.items()
                     for actual, count in cells.items() if expected != actual)
    return {
        "completed_attempts": len(attempts), "invalid_attempts": invalid,
        "invalid_rate": invalid / len(attempts) if attempts else None,
        "invalid_reasons": dict(Counter(result.get("reason", "Sin motivo") for result in attempts.values()
                                        if result.get("invalid"))),
        "annotated_valid_player_rounds": annotated, "skipped_rows": skipped,
        "unannotated_player_rounds": len(set(records) - seen),
        "gesture_errors": confusions, "confusion_matrix": confusion,
        "incorrect_eliminations": false_eliminations,
        "incorrect_elimination_rate": false_eliminations / should_survive if should_survive else None,
        "missed_eliminations": missed_eliminations,
        "missed_elimination_rate": missed_eliminations / should_eliminate if should_eliminate else None,
        "confirmation_latency_seconds": {"count": len(timings),
            "mean": statistics.mean(timings) if timings else None,
            "median": statistics.median(timings) if timings else None,
            "p95": percentile(timings, 0.95)},
        "errors": errors,
        "method": "Una fila por jugador e intento. Se usa el gesto del resultado o el primer evento elegible. "
                  "Rondas inválidas excluidas de errores de clasificación/eliminación. Latencia: confirmación menos inicio "
                  "del evento en todas las rondas válidas; no mide la reacción humana desde el audio.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path, nargs="+", help="Uno o varios archivos session_*.jsonl")
    parser.add_argument("--annotations", type=Path)
    parser.add_argument("--template", type=Path, help="Crea un CSV vacío a partir de estas sesiones")
    parser.add_argument("--output", type=Path, default=Path("outputs/evaluation.json"))
    args = parser.parse_args()
    try:
        records, attempts, timings = read_sessions(args.logs)
        if args.template:
            write_template(records, args.template)
            print(f"Plantilla creada: {args.template}")
        if args.annotations:
            report = evaluate(records, attempts, timings, args.annotations)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"Informe: {args.output}")
            print(f"Intentos: {report['completed_attempts']}; invalidados: {report['invalid_attempts']}")
            print(f"Filas evaluadas: {report['annotated_valid_player_rounds']}; errores de gesto: {report['gesture_errors']}")
            print(f"Eliminaciones incorrectas: {report['incorrect_eliminations']}; omitidas: {report['missed_eliminations']}")
        if not args.template and not args.annotations:
            parser.error("Indica --template o --annotations.")
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"No se pudo evaluar: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
