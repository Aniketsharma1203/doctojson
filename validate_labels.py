#!/usr/bin/env python3
"""Validate tests.json against the doctojson labeling rules in README.md."""

import json
import math
import re
import sys
from pathlib import Path
from typing import Any

UNIT_MAPPING = {
    "tbsp": "tbsp",
    "tbsp.": "tbsp",
    "tbs": "tbsp",
    "tablespoon": "tbsp",
    "tablespoons": "tbsp",
    "tsp": "tsp",
    "tsp.": "tsp",
    "teaspoon": "tsp",
    "teaspoons": "tsp",
    "cup": "cup",
    "cups": "cup",
    "oz": "oz",
    "oz.": "oz",
    "ounce": "oz",
    "ounces": "oz",
    "lb": "lb",
    "lbs": "lb",
    "lb.": "lb",
    "pound": "lb",
    "pounds": "lb",
    "g": "g",
    "gm": "g",
    "gram": "g",
    "grams": "g",
    "kg": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "ml": "ml",
    "milliliter": "ml",
    "milliliters": "ml",
    "millilitre": "ml",
    "millilitres": "ml",
    "liter": "liter",
    "liters": "liter",
    "litre": "liter",
    "litres": "liter",
    "clove": "clove",
    "cloves": "clove",
    "kaliyan": "clove",
    "slice": "slice",
    "slices": "slice",
    "sprig": "sprig",
    "sprigs": "sprig",
    "can": "can",
    "cans": "can",
}

CANONICAL_UNITS = set(UNIT_MAPPING.values())

ALLOWED_REGIONAL_UNITS = {
    "katori",
    "chammach",
    "bade chammach",
    "chota chammach",
    "knob",
}

ALLOWED_UNITS = CANONICAL_UNITS | ALLOWED_REGIONAL_UNITS

PREP_AND_SIZE_WORDS = {
    "chopped",
    "grated",
    "freshly",
    "minced",
    "diced",
    "sliced",
    "melted",
    "softened",
    "crushed",
    "crumbled",
    "shredded",
    "whipped",
    "trimmed",
    "halved",
    "smashed",
    "peeled",
    "pressed",
    "seeded",
    "rinsed",
    "drained",
    "boiled",
    "toasted",
    "beaten",
    "large",
    "medium",
    "small",
}

# Pantry/canned products where a word like "crushed" or "diced" is part of the
# product identity rather than on-the-spot kitchen prep.
PANTRY_PRODUCT_ALLOWLIST = {
    "crushed tomatoes",
    "diced tomatoes",
    "crushed red pepper flakes",
}

PROPER_NOUN_NAME_ALLOWLIST = {
    "Pecorino Romano",
    "Roma tomatoes",
    "Parmesan",
    "Brussels sprouts",
}

UNICODE_FRACTIONS = {
    "½": 0.5,
    "¼": 0.25,
    "¾": 0.75,
    "⅓": 1 / 3,
    "⅔": 2 / 3,
    "⅛": 0.125,
    "⅜": 0.375,
    "⅝": 0.625,
    "⅞": 0.875,
}

EXPECTED_KEYS = {"is_recipe", "name", "ingredients", "steps", "servings"}
INGREDIENT_KEYS = {"name", "amount", "unit", "raw", "notes", "optional", "section"}


def _parse_single_number(token: str) -> float | None:
    """Parse a single integer, decimal, ASCII fraction, Unicode fraction, or mixed number."""
    s = token.strip()
    if not s:
        return None

    # Handle "2 and ¾" or "2 and 1/4"
    s = re.sub(r"\s+and\s+", " ", s, flags=re.IGNORECASE)

    # Handle attached Unicode fraction like "1¼" -> "1 0.25"
    for uf, val in UNICODE_FRACTIONS.items():
        if uf in s:
            s = s.replace(uf, f" {val} ").strip()

    parts = s.split()
    total = 0.0
    parsed_any = False
    for part in parts:
        if "/" in part:
            frac = part.split("/")
            if len(frac) != 2:
                return None
            try:
                num = float(frac[0])
                den = float(frac[1])
                if den == 0:
                    return None
                total += num / den
                parsed_any = True
            except ValueError:
                return None
        else:
            try:
                total += float(part)
                parsed_any = True
            except ValueError:
                return None

    if not parsed_any:
        return None
    return int(total) if total.is_integer() else total


def parse_amount(raw: str | None) -> float | int | dict[str, float | int] | None:
    """Parse a raw quantity string into a number, {min, max} range, or None."""
    if raw is None:
        return None

    text = raw.strip().replace("\u2044", "/")
    if not text:
        return None

    # Use primary measurement before parentheticals or slash alternatives (" / ").
    primary = re.sub(r"\([^)]*\)", " ", text).split(" / ", 1)[0].strip()

    # Do not guess on multiplier expressions like "2 x 400g cans".
    if re.match(r"^\s*\d+\s*[x×]\s*", primary, flags=re.IGNORECASE):
        return None

    # Strip leading measurement qualifiers like "about".
    primary = re.sub(r"^(about|approx\.?)\s+", "", primary, flags=re.IGNORECASE)

    # Handle hyphenated size modifiers attached to a unit (e.g. "1 ½-inch knob" -> count 1).
    primary = re.sub(r"\s+[½¼¾⅓⅔⅛\d./]+-inch\b", "", primary, flags=re.IGNORECASE)

    # Normalize hyphenated mixed numbers like "1-1/2" -> "1 1/2" before range matching.
    primary = re.sub(r"\b(\d+)-(\d+/\d+)\b", r"\1 \2", primary)

    # Extract the leading numeric/range expression before unit/qualifying words.
    num_char = r"(?:[\d./½¼¾⅓⅔⅛]+)"
    mixed = rf"(?:{num_char}(?:\s+(?:and\s+)?{num_char})*)"
    range_match = re.match(
        rf"^\s*({mixed})\s*(?:–|-|\bto\b)\s*({mixed})\b",
        primary,
        flags=re.IGNORECASE,
    )
    if range_match:
        lo = _parse_single_number(range_match.group(1))
        hi = _parse_single_number(range_match.group(2))
        if lo is not None and hi is not None:
            if lo > hi:
                return None
            return {"min": lo, "max": hi}

    single_match = re.match(rf"^\s*({mixed})", primary, flags=re.IGNORECASE)
    if single_match:
        return _parse_single_number(single_match.group(1))

    return None


def _amounts_match(expected_amt: Any, parsed_amt: Any) -> bool:
    """Compare labeled amount with parsed amount, allowing rounding like 1/3 -> 0.33."""
    if expected_amt is None or parsed_amt is None:
        return expected_amt is None and parsed_amt is None
    if isinstance(expected_amt, dict) and isinstance(parsed_amt, dict):
        return _amounts_match(expected_amt.get("min"), parsed_amt.get("min")) and _amounts_match(
            expected_amt.get("max"), parsed_amt.get("max")
        )
    if isinstance(expected_amt, (int, float)) and isinstance(parsed_amt, (int, float)):
        return math.isclose(float(expected_amt), float(parsed_amt), abs_tol=0.005)
    return False


def _extract_unit_from_raw(raw: str | None) -> str | None:
    """Extract and canonicalize the unit word from a raw quantity phrase."""
    if raw is None:
        return None

    primary = re.sub(r"\([^)]*\)", " ", raw).split(" / ", 1)[0].strip().lower()

    # Check multi-word regional units first.
    for multi in sorted(
        (u for u in ALLOWED_REGIONAL_UNITS if " " in u),
        key=len,
        reverse=True,
    ):
        if re.search(rf"\b{re.escape(multi)}\b", primary):
            return multi

    # Tokenize words (strip punctuation and attached numbers like "200g", "345g", "120ml").
    tokens = re.findall(r"[a-z]+", primary)
    for tok in tokens:
        if tok in UNIT_MAPPING:
            return UNIT_MAPPING[tok]
        if tok in ALLOWED_REGIONAL_UNITS:
            return tok

    return None


def _is_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _is_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def validate_data(data: dict[str, Any]) -> list[str]:
    """Return a list of validation error messages (empty if all checks pass)."""
    errors: list[str] = []

    if not isinstance(data, dict) or not isinstance(data.get("test_cases"), list):
        return ["Top-level JSON must be an object with a 'test_cases' list."]

    for tc in data["test_cases"]:
        if not isinstance(tc, dict):
            errors.append("Each test case must be an object.")
            continue

        tid = tc.get("id", "<unknown>")
        raw_input = tc.get("input")
        exp = tc.get("expected")

        if not isinstance(raw_input, str):
            errors.append(f"[{tid}] 'input' must be a string.")
            continue

        if not isinstance(exp, dict):
            errors.append(f"[{tid}] 'expected' must be an object.")
            continue

        # 3a. Top-level schema checks.
        missing_top = EXPECTED_KEYS - set(exp.keys())
        extra_top = set(exp.keys()) - EXPECTED_KEYS
        if missing_top or extra_top:
            errors.append(
                f"[{tid}] expected keys mismatch: missing={sorted(missing_top)}, extra={sorted(extra_top)}"
            )
            continue

        is_recipe = exp["is_recipe"]
        if not isinstance(is_recipe, bool):
            errors.append(f"[{tid}] 'is_recipe' must be boolean, got {is_recipe!r}")
            continue

        if not is_recipe:
            if exp["name"] is not None:
                errors.append(f"[{tid}] non-recipe must have name=null, got {exp['name']!r}")
            if exp["ingredients"] != []:
                errors.append(f"[{tid}] non-recipe must have ingredients=[]")
            if exp["steps"] != []:
                errors.append(f"[{tid}] non-recipe must have steps=[]")
            if exp["servings"] is not None:
                errors.append(f"[{tid}] non-recipe must have servings=null, got {exp['servings']!r}")
            continue

        if exp["name"] is not None and (not isinstance(exp["name"], str) or not exp["name"].strip()):
            errors.append(f"[{tid}] 'name' must be a non-empty string or null")

        if not isinstance(exp["steps"], list) or not exp["steps"] or not all(
            isinstance(s, str) and s.strip() for s in exp["steps"]
        ):
            errors.append(f"[{tid}] 'steps' must be a non-empty list of non-empty strings")

        servings = exp["servings"]
        valid_servings = (
            servings is None
            or _is_int(servings)
            or (
                isinstance(servings, dict)
                and set(servings.keys()) == {"min", "max"}
                and _is_int(servings["min"])
                and _is_int(servings["max"])
                and servings["min"] <= servings["max"]
            )
        )
        if not valid_servings:
            errors.append(f"[{tid}] invalid servings {servings!r}")

        if not isinstance(exp["ingredients"], list):
            errors.append(f"[{tid}] 'ingredients' must be a list")
            continue

        for idx, ing in enumerate(exp["ingredients"]):
            if not isinstance(ing, dict):
                errors.append(f"[{tid} ing #{idx}] ingredient must be an object")
                continue

            # 3b. Ingredient schema checks.
            missing_ing = INGREDIENT_KEYS - set(ing.keys())
            extra_ing = set(ing.keys()) - INGREDIENT_KEYS
            if missing_ing or extra_ing:
                errors.append(
                    f"[{tid} ing #{idx}] ingredient keys mismatch: missing={sorted(missing_ing)}, extra={sorted(extra_ing)}"
                )
                continue

            name = ing["name"]
            amount = ing["amount"]
            unit = ing["unit"]
            raw = ing["raw"]
            notes = ing["notes"]
            optional = ing["optional"]
            section = ing["section"]

            if not isinstance(name, str) or not name.strip():
                errors.append(f"[{tid} ing #{idx}] 'name' must be a non-empty string")
                continue

            if not isinstance(optional, bool):
                errors.append(f"[{tid} ing #{idx} {name!r}] 'optional' must be boolean, got {optional!r}")

            if notes is not None and not isinstance(notes, str):
                errors.append(f"[{tid} ing #{idx} {name!r}] 'notes' must be string or null")

            if section is not None and not isinstance(section, str):
                errors.append(f"[{tid} ing #{idx} {name!r}] 'section' must be string or null")

            valid_amount = (
                amount is None
                or _is_number(amount)
                or (
                    isinstance(amount, dict)
                    and set(amount.keys()) == {"min", "max"}
                    and _is_number(amount["min"])
                    and _is_number(amount["max"])
                    and amount["min"] <= amount["max"]
                )
            )
            if not valid_amount:
                errors.append(f"[{tid} ing #{idx} {name!r}] invalid amount {amount!r}")

            # 1. Unit must be in canonical list or allowed regional list.
            if unit is not None and unit not in ALLOWED_UNITS:
                errors.append(f"[{tid} ing #{idx} {name!r}] invalid unit {unit!r}")

            # 2. raw must appear exactly in the input text.
            if raw is not None and (not isinstance(raw, str) or raw not in raw_input):
                errors.append(
                    f"[{tid} ing #{idx} {name!r}] raw {raw!r} not found verbatim in input"
                )

            # 3. Check amount and unit against raw (only fall back to bracketed weight when primary unit is "can").
            raw_unit = _extract_unit_from_raw(raw)
            paren_match = re.search(r"\(([^)]+)\)", raw) if isinstance(raw, str) else None
            paren_text = paren_match.group(1) if (paren_match and raw_unit == "can") else None

            parsed_amt = parse_amount(raw)
            paren_amt = parse_amount(paren_text) if paren_text else None
            if not _amounts_match(amount, parsed_amt) and not (
                paren_amt is not None and _amounts_match(amount, paren_amt)
            ):
                errors.append(
                    f"[{tid} ing #{idx} {name!r}] amount {amount!r} != parse_amount({raw!r}) ({parsed_amt!r})"
                )

            paren_unit = _extract_unit_from_raw(paren_text) if paren_text else None
            if unit != raw_unit and not (paren_unit is not None and unit == paren_unit):
                errors.append(
                    f"[{tid} ing #{idx} {name!r}] unit {unit!r} != unit in raw {raw!r} ({raw_unit!r})"
                )

            # 4. name must not contain prep or size words (unless allow-listed pantry product).
            if name.lower() not in PANTRY_PRODUCT_ALLOWLIST:
                words = [w.strip(",.()") for w in name.lower().split()]
                bad_words = [w for w in words if w in PREP_AND_SIZE_WORDS]
                if bad_words:
                    errors.append(
                        f"[{tid} ing #{idx} {name!r}] contains prep/size word(s): {bad_words}"
                    )

            # 5. name must not start with an uppercase letter (unless proper-noun allow-list).
            if name[0].isupper() and name not in PROPER_NOUN_NAME_ALLOWLIST:
                errors.append(
                    f"[{tid} ing #{idx} {name!r}] starts with uppercase letter"
                )

    return errors


def validate(tests_path: Path) -> list[str]:
    """Load tests.json and run all validation checks."""
    with tests_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return validate_data(data)


def main() -> int:
    tests_path = Path(__file__).parent / "tests.json"
    errors = validate(tests_path)
    if errors:
        print(f"Validation FAILED with {len(errors)} error(s):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print("Validation PASSED: all test cases satisfy labeling rules.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
