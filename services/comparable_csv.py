"""Local-only CSV import with explicit rights confirmation."""
import csv
from io import StringIO
import math

MAX_CSV_BYTES = 1024 * 1024
MAX_CSV_ROWS = 500

CSV_COLUMNS = ["address", "property_type", "sale_date", "sale_price", "living_area", "land_area", "year_built", "units", "bedrooms", "bathrooms", "distance_km", "condition", "source_declared", "reference", "notes", "declared_closed_sale", "usage_right_confirmed"]

def csv_template() -> str:
    return ",".join(CSV_COLUMNS) + "\n"

def parse_comparables_csv(text: str, usage_right_confirmed: bool) -> list[dict]:
    if not usage_right_confirmed: raise ValueError("Confirmez votre droit d'utilisation avant l'import local.")
    if not isinstance(text, str) or len(text) > MAX_CSV_BYTES or len(text.encode("utf-8")) > MAX_CSV_BYTES:
        raise ValueError("Fichier CSV limité à 1 Mo.")
    reader = csv.DictReader(StringIO(text))
    if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)) or set(CSV_COLUMNS) - set(reader.fieldnames):
        raise ValueError("Colonnes CSV invalides ou manquantes.")
    result=[]
    for number, row in enumerate(reader, start=1):
        if number > MAX_CSV_ROWS:
            raise ValueError("Maximum 500 lignes par import CSV.")
        if None in row or any(row.get(key) is None for key in CSV_COLUMNS):
            raise ValueError("Ligne CSV de longueur invalide.")
        if any(len(str(value)) > 4096 for value in row.values()):
            raise ValueError("Une cellule CSV dépasse la taille autorisée.")
        row["usage_right_confirmed"] = True
        row["declared_closed_sale"] = str(row["declared_closed_sale"]).lower() in ("true", "1", "oui")
        for key in ("sale_price", "living_area", "land_area", "year_built", "units", "bedrooms", "bathrooms", "distance_km"):
            if row[key]:
                row[key] = float(row[key])
                if not math.isfinite(row[key]): raise ValueError("Valeur numérique non finie.")
        result.append(row)
    if not result: raise ValueError("Fichier CSV vide.")
    return result

def validate_csv_rows(text: str, usage_right_confirmed: bool, sales_confirmed: bool) -> tuple[list[dict], list[dict]]:
    """Return valid rows and explicit line errors; processing remains entirely local."""
    if not usage_right_confirmed or not sales_confirmed:
        return [], [{"line": 0, "error": "Confirmez les ventes conclues et votre droit d'utilisation."}]
    try: rows = parse_comparables_csv(text, True)
    except (ValueError, csv.Error) as error: return [], [{"line": 0, "error": str(error)}]
    valid, errors, seen = [], [], set()
    for line, row in enumerate(rows, start=2):
        key=(str(row.get("address", "")).strip().lower(), str(row.get("sale_date", "")), row.get("sale_price"))
        if key in seen: errors.append({"line":line,"error":"Doublon détecté dans le fichier."}); continue
        seen.add(key)
        if not row["declared_closed_sale"]: errors.append({"line":line,"error":"Une annonce active ne peut pas être importée."}); continue
        if (row.get("sale_price") or 0)<=0 or (row.get("living_area") or 0)<=0: errors.append({"line":line,"error":"Prix de vente et superficie doivent être supérieurs à zéro."}); continue
        valid.append(row)
    return valid, errors
