"""CLI para unificar exportaciones CSV y MBOX en el esquema SIBE."""

from __future__ import annotations

import argparse
import mailbox
from email import policy
from email.parser import BytesParser
from pathlib import Path

import pandas as pd

from sibe.dedup import deduplicate
from sibe.schema import conform_corpus


def read_csv(path: Path) -> pd.DataFrame:
    source = pd.read_csv(path, dtype="string").fillna("")
    rename = {"date": "received_at", "body": "text", "from": "sender", "link": "url"}
    source = source.rename(columns={key: value for key, value in rename.items() if key in source.columns})
    source["source"] = "csv"
    source["source_id"] = source.get("source_id", pd.Series(source.index.astype(str), index=source.index))
    return source


def read_mbox(path: Path) -> pd.DataFrame:
    rows = []
    for index, message in enumerate(mailbox.mbox(path, factory=lambda f: BytesParser(policy=policy.default).parse(f))):
        body = message.get_body(preferencelist=("plain",)) if message.is_multipart() else message
        rows.append({
            "source": "mbox",
            "source_id": str(message.get("Message-ID") or index),
            "received_at": str(message.get("Date") or ""),
            "sender": str(message.get("From") or ""),
            "subject": str(message.get("Subject") or ""),
            "text": body.get_content() if body else "",
        })
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Carpeta con archivos .csv y .mbox")
    parser.add_argument("--output", type=Path, required=True, help="Ruta del corpus CSV de salida")
    args = parser.parse_args()
    if not args.input.is_dir():
        parser.error(f"No existe la carpeta de entrada: {args.input}")

    frames = []
    for path in sorted(args.input.iterdir()):
        if path.suffix.casefold() == ".csv":
            frames.append(read_csv(path))
        elif path.suffix.casefold() == ".mbox":
            frames.append(read_mbox(path))
    corpus = conform_corpus(pd.concat(frames, ignore_index=True) if frames else pd.DataFrame())
    missing_id = corpus["id"].isna() | corpus["id"].str.strip().eq("")
    corpus.loc[missing_id, "id"] = (
        corpus.loc[missing_id, "source"].fillna("source")
        + ":"
        + corpus.loc[missing_id, "source_id"].fillna("")
    )
    corpus = deduplicate(corpus)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    corpus.to_csv(args.output, index=False)
    print(f"Corpus guardado en {args.output} ({len(corpus)} registros)")


if __name__ == "__main__":
    main()
