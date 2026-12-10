"""Téléchargement des datasets bruts du projet dans data/raw/.

Usage :
    python data/download.py                    # tout télécharger
    python data/download.py --only olist abcd  # une partie seulement
    python data/download.py --force            # retélécharger même si présent

Prérequis : `pip install kagglehub` et un token Kaggle
(~/.kaggle/access_token, ~/.kaggle/kaggle.json ou variable KAGGLE_API_TOKEN).

Le script est idempotent : un dataset déjà présent est ignoré.
À la fin, data/raw/MANIFEST.json liste chaque fichier avec sa taille et son SHA-256
pour que tout le groupe puisse vérifier qu'il travaille sur les mêmes données.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RAW_DIR = Path(__file__).resolve().parent / "raw"

KAGGLE_DATASETS = {
    "olist": "olistbr/brazilian-ecommerce",
    "twitter": "thoughtvector/customer-support-on-twitter",
}

ABCD_BASE = "https://raw.githubusercontent.com/asappresearch/abcd/master/data/"
ABCD_FILES = ["abcd_v1.1.json.gz", "kb.json", "ontology.json", "guidelines.json"]

# Catégories Amazon choisies pour correspondre aux principales catégories Olist
# (beleza_saude, eletroportateis / utilidades_domesticas) tout en restant légères.
AMAZON_BASE = "https://mcauleylab.ucsd.edu/public_datasets/data/amazon_2023/raw/"
AMAZON_CATEGORIES = ["All_Beauty", "Health_and_Personal_Care", "Appliances"]

SOURCES = ["olist", "abcd", "twitter", "amazon"]


def log(msg: str) -> None:
    print(msg, flush=True)


def is_done(target: Path) -> bool:
    return target.exists() and any(target.iterdir())


def fetch(url: str, dest: Path, force: bool) -> None:
    """Télécharge une URL en streaming, via un fichier .part pour éviter les fichiers tronqués."""
    if dest.exists() and not force:
        log(f"  = {dest.name} déjà présent")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "pfm-data-download/1.0"})
    with urllib.request.urlopen(req) as resp, open(tmp, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        last = -1
        while chunk := resp.read(1 << 20):
            out.write(chunk)
            done += len(chunk)
            if total:
                pct = done * 100 // total
                if pct // 10 != last:
                    last = pct // 10
                    log(f"    {dest.name}: {pct:3d} % ({done >> 20} / {total >> 20} Mo)")
    if total and done != total:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"{dest.name} : téléchargement incomplet ({done}/{total} octets)")
    tmp.replace(dest)
    log(f"  + {dest.name}")


def download_kaggle(name: str, force: bool) -> None:
    target = RAW_DIR / name
    if is_done(target) and not force:
        log(f"  = {name} déjà présent")
        return
    try:
        import kagglehub
    except ImportError:
        sys.exit("kagglehub manquant : pip install kagglehub")
    if force and target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)
    log(f"  téléchargement Kaggle {KAGGLE_DATASETS[name]} ...")
    kagglehub.dataset_download(KAGGLE_DATASETS[name], output_dir=str(target), force_download=force)
    log(f"  + {name}")


def download_abcd(force: bool) -> None:
    for f in ABCD_FILES:
        fetch(ABCD_BASE + f, RAW_DIR / "abcd" / f, force)


def download_amazon(force: bool) -> None:
    for cat in AMAZON_CATEGORIES:
        fetch(f"{AMAZON_BASE}review_categories/{cat}.jsonl.gz", RAW_DIR / "amazon" / f"{cat}.jsonl.gz", force)
        fetch(f"{AMAZON_BASE}meta_categories/meta_{cat}.jsonl.gz", RAW_DIR / "amazon" / f"meta_{cat}.jsonl.gz", force)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def write_manifest() -> None:
    files = sorted(
        p for p in RAW_DIR.rglob("*")
        if p.is_file()
        and p.name != "MANIFEST.json"
        and not p.name.endswith(".part")
        # ignore les marqueurs internes de kagglehub (.complete/...)
        and not any(part.startswith(".") for part in p.relative_to(RAW_DIR).parts)
    )
    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files": {
            p.relative_to(RAW_DIR).as_posix(): {"bytes": p.stat().st_size, "sha256": sha256(p)}
            for p in files
        },
    }
    (RAW_DIR / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    total = sum(v["bytes"] for v in manifest["files"].values())
    log(f"\nMANIFEST.json : {len(files)} fichiers, {total / 2**20:.0f} Mo au total")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", nargs="+", choices=SOURCES, default=SOURCES)
    parser.add_argument("--force", action="store_true", help="retélécharger même si déjà présent")
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for src in args.only:
        log(f"[{src}]")
        if src in KAGGLE_DATASETS:
            download_kaggle(src, args.force)
        elif src == "abcd":
            download_abcd(args.force)
        elif src == "amazon":
            download_amazon(args.force)
    write_manifest()


if __name__ == "__main__":
    main()
