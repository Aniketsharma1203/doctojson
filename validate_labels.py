#!/usr/bin/env python3
"""Validate tests.json against the doctojson labeling rules in README.md."""

import json
import sys
from pathlib import Path

CANONICAL_UNITS = {
    "tbsp",
    "tsp",
    "cup",
    "oz",
    "lb",
    "g",
    "kg",
    "ml",
    "clove",
    "slice",
    "sprig",
    "can",
    "liter",
}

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


def validate(tests_path: Path) -> list[str]:
    """Return a list of validation error messages (empty if all checks pass)."""
    with tests_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    errors: list[str] = []

    for tc in data.get("test_cases", []):
        tid = tc.get("id", "<unknown>")
        raw_input = tc.get("input", "")
        exp = tc.get("expected", {})

        for idx, ing in enumerate(exp.get("ingredients", [])):
            name = ing.get("name", "")
            unit = ing.get("unit")
            raw = ing.get("raw")

            # 1. Unit must be in canonical list or allowed regional list.
            if unit is not None and unit not in ALLOWED_UNITS:
                errors.append(
                    f"[{tid} ing #{idx} {name!r}] invalid unit {unit!r}"
                )

            # 2. raw must appear exactly in the input text.
            if raw is not None and raw not in raw_input:
                errors.append(
                    f"[{tid} ing #{idx} {name!r}] raw {raw!r} not found verbatim in input"
                )

            # 3. name must not contain prep or size words (unless allow-listed pantry product).
            if name.lower() not in PANTRY_PRODUCT_ALLOWLIST:
                words = [w.strip(",.()") for w in name.lower().split()]
                bad_words = [w for w in words if w in PREP_AND_SIZE_WORDS]
                if bad_words:
                    errors.append(
                        f"[{tid} ing #{idx} {name!r}] contains prep/size word(s): {bad_words}"
                    )

            # 4. name must not start with an uppercase letter (unless proper-noun allow-list).
            if name and name[0].isupper() and name not in PROPER_NOUN_NAME_ALLOWLIST:
                errors.append(
                    f"[{tid} ing #{idx} {name!r}] starts with uppercase letter"
                )

    return errors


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
