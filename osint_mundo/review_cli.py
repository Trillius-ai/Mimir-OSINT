"""Rever fontes localmente e guardar apenas decisões humanas explícitas."""
import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .corroboration import assess
from .evidence_history import history
from .forecast_eval import timestamp
from .reliability import LIMIT, _reviews
from .review_queue import write_snapshot

ACTIONS = {
    "check_disagreement": "Comparar versões divergentes",
    "check_provenance": "Verificar origem e datas",
    "compare_sources": "Conferir se as fontes usam evidência independente",
    "seek_sources": "Procurar outra origem ou um documento primário",
    "reviewed": "Já corroborada por revisão humana",
}


def _safe(text):
    return "".join(c if c.isprintable() else " " for c in text)


def _load(root):
    with (root / "mimir-assistant.json").open("rb") as stream:
        data = json.load(stream)
    with (root / "mimir-review-queue.json").open("rb") as stream:
        queue = json.load(stream)
    if any(data[k] != queue[k] for k in ("as_of", "start")):
        raise ValueError("Recolha em atualização. Tenta novamente.")
    return data, queue["references"]


def _save(root, data, seed, review, previous):
    import fcntl

    path = root / "mimir-reviews.json"
    with (root / ".mimir-review.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if _load(root)[0] != data or _reviews(path) != previous:
            raise ValueError("A fila ou as revisões mudaram. Repete a revisão.")
        updated = {**previous[0], seed: review}
        if len(updated) > 20 or len(json.dumps(updated, ensure_ascii=False).encode()) > LIMIT:
            raise ValueError("Limite de revisões atingido. Arquiva as antigas antes de continuar.")
        write_snapshot(path, updated)


def run(root, prefix=None):
    data, refs = _load(root)
    print("Corte UTC", data["as_of"])
    if not data["items"]:
        print("Sem dossiers nesta recolha.")
    if not prefix:
        for item in data["items"]:
            seed = item["seed"]
            print(seed[:12], ACTIONS[item["action"]], _safe(refs[seed]["title"]))
        return
    matches = [item for item in data["items"] if item["seed"].startswith(prefix)]
    if len(matches) != 1:
        raise ValueError("Escolhe uma referência única da lista.")
    item, = matches
    seed = item["seed"]
    previous = _reviews(root / "mimir-reviews.json")
    if previous[1] not in ("absent", "loaded"):
        raise ValueError("Não foi possível ler as revisões existentes.")
    print(ACTIONS[item["action"]], "· Estado anterior", item["claim_status"])
    print("Grupos por sinais comuns. Grupos diferentes não demonstram independência.")
    print("Candidatos omitidos", item["omitted"])
    for i, check in enumerate(item["checks"]):
        ref = refs[check["revision"]]
        print(i, "Grupo", check["group"] + 1, check["kind"], _safe(ref["title"]))
        print(_safe(ref["url"]), ref["published"] or "sem data")
        print("Avisos", *check["flags"], *check["differences"], *check["shared"])
    claim = input("Alegação concreta a verificar (Enter cancela): ").strip()
    if not claim:
        return
    evidence = []
    for i, check in enumerate(item["checks"]):
        choice = input(f"Fonte {i} [a] apoia, [c] contradiz, [?] incerta, Enter ignora: ").strip()
        if not choice and i:
            continue
        if choice not in ("a", "c", "?"):
            raise ValueError("A fonte inicial é obrigatória. Usa a, c ou ?.")
        stance = {"a": "supports", "c": "opposes", "?": "unclear"}[choice]
        origin = input("Origem comum da evidência (Enter se desconhecida): ").strip()
        independent = bool(origin) and input("Verificaste a produção independente? [sim/N] ") == "sim"
        basis = input("Justificação baseada no documento consultado: ").strip()
        evidence.append(dict(revision=check["revision"], stance=stance, basis=basis,
                             origin=origin or None, independent=independent))
    now = datetime.now(timezone.utc)
    if now < timestamp(data["as_of"]):
        raise ValueError("Corte futuro.")
    snapshot = history(root / "mimir-evidence.sqlite3", data["start"], data["as_of"])
    review = dict(claim=claim, reviewed_at=now.isoformat(), evidence=evidence)
    # Retain exactly the archived references shown, even if the review took time.
    result = assess(dict(snapshot, as_of=review["reviewed_at"]), review)
    print("Avaliação da fase 13", result["status"], "· Grupos favoráveis", result["supporting_groups"])
    for i, entry in enumerate(evidence, 1):
        print(i, entry["revision"][:12], entry["stance"], _safe(entry["origin"] or "sem origem"),
              "independente" if entry["independent"] else "independência não demonstrada")
    prompt = "Substituir a revisão existente?" if seed in previous[0] else "Guardar a revisão?"
    if input(prompt + " [sim/N] ") == "sim":
        _save(root, data, seed, review, previous)
        print("Revisão guardada. A fase 21 reavalia-a na próxima recolha elegível.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--review")
    args = parser.parse_args()
    try:
        run(args.directory, args.review)
    except (ValueError, KeyError, OSError, EOFError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
