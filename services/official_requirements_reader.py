"""Local, bounded hints from authoritative documents, never an exhaustive checklist."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from unicodedata import normalize, combining, category

from services.official_dossiers import valid_file
from services.document_import import LOCK

MAX_SOURCES = 5
MAX_HINTS = 20
MAX_SECONDS = 30
_CUE = re.compile(r"\b(?:doit|doivent|devra|devront|obligatoire|obligatoires|exig[eé](?:es|s|e)?|requis(?:e|es)?|joindre|joignez|fournir|fournissez|soumettre|transmettre|complete[rz]|remplir|remplissez|must|required|shall|attach|provide|submit|complete|include)\b", re.I)
_FILE = re.compile(r"\b(?:fichier|document|piece|copie|annexe|formulaire|preuve|attestation|signature|signe|certificate|document|file|proof|copy|form|signed|signature|attachment)\b", re.I)


def _fold(text):
    return "".join(c for c in normalize("NFD", text) if not combining(c)).casefold()


def hints_from_blocks(name, blocks):
    """Literal line excerpts with explicit page/paragraph provenance; no inference of applicability."""
    out = []
    for b in blocks:
        if b.get("ocr"):
            continue  # OCR is not verbatim evidence; manually inspect the page.
        location = str(b.get("location", "")).strip()
        if not location:
            continue
        for n, original in enumerate(str(b.get("text", "")).splitlines(), 1):
            raw_excerpt = original.strip()
            # Some PDF text layers emit nonprinting control characters for
            # bullets. Remove only these from the display suggestion, retain
            # the exact page/line and mark the change for manual comparison.
            excerpt = "".join(c for c in raw_excerpt if not category(c).startswith("C")).strip()
            cleaned = excerpt != raw_excerpt
            if not excerpt or not _CUE.search(_fold(excerpt)):
                continue
            # Long lines may be partial and must not be described as a complete obligation.
            clipped = len(excerpt) > 500
            excerpt = excerpt[:500]
            ref = location + (f", ligne de texte extrait {n}" if location.startswith("p.") else "")
            identifier = sha256((name + "\0" + ref + "\0" + excerpt).encode()).hexdigest()[:20]
            out.append({"id": identifier, "source": name, "locator": ref, "excerpt": excerpt,
                        "truncated": clipped, "cleaned": cleaned, "kind_hint": "file" if _FILE.search(_fold(excerpt)) else "value"})
            if len(out) >= MAX_HINTS:
                return out
    return out


def read_source_hints(files, source_names):
    """The existing reader isolates parsers in a subprocess with memory/CPU limits.

    No AI, no network; only the user's explicitly selected source documents are
    parsed. A missing line or zero hints does not indicate zero requirements.
    """
    warnings = ["Suggestions partielles (FR/EN, indices de formulation). Revoyez toutes les pages, tableaux, annexes, addendas et conditions; les indices peuvent manquer ou être hors contexte."]
    candidates = []
    if not LOCK.acquire(blocking=False):
        return {"hints": [], "warnings": warnings + ["Une lecture documentaire est en cours. Réessayez plus tard."]}
    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="cenlio-official-") as tmp:
            for idx, name in enumerate(source_names):
                if idx >= MAX_SOURCES:
                    warnings.append("Lecture limitée aux cinq premières sources; vérifiez les autres manuellement.")
                    break
                remaining = MAX_SECONDS - (time.monotonic() - started)
                if remaining < 1 or len(candidates) >= MAX_HINTS:
                    warnings.append("Limite de temps ou de propositions atteinte; vérifiez les documents restants.")
                    break
                data = files.get(name)
                ext = name.rsplit(".", 1)[-1].lower()
                if ext not in {"pdf", "docx", "txt"} or not valid_file(name, data, lock_held=True):
                    warnings.append(f"Source {idx + 1} : lecture textuelle non disponible ou format invalide; vérification manuelle.")
                    continue
                path = Path(tmp) / f"source-{idx}.{ext}"
                path.write_bytes(data)
                allowed = {"PATH", "LANG", "LC_ALL", "LC_CTYPE", "SYSTEMROOT", "SystemRoot", "WINDIR", "TEMP", "TMP", "TMPDIR", "PYTHONPATH", "TESSDATA_PREFIX"}
                env = {k: v for k, v in os.environ.items() if k in allowed}
                env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1", OMP_THREAD_LIMIT="1")
                try:
                    p = subprocess.run([sys.executable, "-m", "services.document_reader", str(path)],
                                       cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True,
                                       timeout=remaining, check=True)
                    result = json.loads(p.stdout.decode("utf-8"))
                    if "error" in result or not isinstance(result.get("blocks"), list):
                        raise ValueError
                except (subprocess.SubprocessError, ValueError, UnicodeError, OSError):
                    warnings.append(f"Source {idx + 1} : lecture interrompue ou incomplète; aucune exigence inventée.")
                    continue
                blocks = result["blocks"]
                if result.get("warnings") or any(b.get("ocr") for b in blocks):
                    warnings.append(f"Source {idx + 1} : lecture partielle ou pages scannées; vérifier les pages originales.")
                hints = hints_from_blocks(name, blocks)
                if not hints:
                    warnings.append(f"Source {idx + 1} : aucune formulation repérée; cela ne signifie pas qu’aucune exigence n’existe.")
                candidates.extend(hints[:MAX_HINTS-len(candidates)])
        if len(candidates) >= MAX_HINTS:
            warnings.append("Vingt pistes au maximum; vérifiez les autres exigences manuellement.")
        return {"hints": candidates, "warnings": warnings}
    finally:
        LOCK.release()
