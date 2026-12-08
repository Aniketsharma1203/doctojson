#!/usr/bin/env python3
"""Unit and mutation tests for validate_labels.py."""

import copy
import json
import unittest
from pathlib import Path

from validate_labels import _extract_unit_from_raw, parse_amount, validate_data


class TestParseAmount(unittest.TestCase):
    def test_examples_and_edge_cases(self) -> None:
        self.assertEqual(parse_amount("2 1/4 cups"), 2.25)
        self.assertEqual(parse_amount("½"), 0.5)
        self.assertEqual(parse_amount("2 and ¾"), 2.75)
        self.assertEqual(parse_amount("2–3"), {"min": 2, "max": 3})
        self.assertEqual(parse_amount("1¼ tsp"), 1.25)
        self.assertEqual(parse_amount("¼ – ½ teaspoon"), {"min": 0.25, "max": 0.5})
        self.assertEqual(parse_amount("1 cup (240 ml)"), 1)
        self.assertEqual(parse_amount("1.5 lb / 750 g"), 1.5)
        self.assertEqual(parse_amount("About 6 tbsp"), 6)
        self.assertEqual(parse_amount("1-1/2 cups"), 1.5)
        self.assertEqual(parse_amount("1\u20442 cup"), 0.5)
        self.assertEqual(parse_amount("1 (14 oz) can"), 1)
        self.assertEqual(_extract_unit_from_raw("1 (14 oz) can"), "can")
        self.assertIsNone(parse_amount("2 x 400g cans"))
        self.assertIsNone(parse_amount("5–2"))
        self.assertIsNone(parse_amount("a pinch"))
        self.assertIsNone(parse_amount("to taste"))
        self.assertIsNone(parse_amount(None))


class TestValidatorMutations(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tests_path = Path(__file__).parent / "tests.json"
        with tests_path.open("r", encoding="utf-8") as f:
            cls.valid_data = json.load(f)

    def _fresh_copy(self) -> dict:
        return copy.deepcopy(self.valid_data)

    def test_valid_data_passes(self) -> None:
        self.assertEqual(validate_data(self._fresh_copy()), [])

    def test_fails_on_secondary_bracketed_unit_for_non_can(self) -> None:
        broken = self._fresh_copy()
        r25 = next(tc for tc in broken["test_cases"] if tc["id"] == "recipe-25")
        milk = next(ing for ing in r25["expected"]["ingredients"] if ing["name"] == "milk")
        # raw is "1 cup (240 ml)"; switching to secondary 240 ml must fail.
        milk["amount"] = 240
        milk["unit"] = "ml"
        errors = validate_data(broken)
        self.assertTrue(any("!= parse_amount" in e for e in errors), errors)
        self.assertTrue(any("unit 'ml' != unit in raw" in e for e in errors), errors)

    def test_fails_on_invalid_unit(self) -> None:
        broken = self._fresh_copy()
        broken["test_cases"][0]["expected"]["ingredients"][0]["unit"] = "gallon"
        errors = validate_data(broken)
        self.assertTrue(any("invalid unit" in e for e in errors), errors)

    def test_fails_on_unit_mismatch_with_raw(self) -> None:
        broken = self._fresh_copy()
        # recipe-01 ing #3 has raw "1 cup"
        broken["test_cases"][0]["expected"]["ingredients"][3]["unit"] = "tsp"
        errors = validate_data(broken)
        self.assertTrue(any("unit 'tsp' != unit in raw" in e for e in errors), errors)

    def test_fails_on_amount_mismatch_with_raw(self) -> None:
        broken = self._fresh_copy()
        # recipe-01 ing #0 has raw "2 1/4 cups" (2.25)
        broken["test_cases"][0]["expected"]["ingredients"][0]["amount"] = 2.5
        errors = validate_data(broken)
        self.assertTrue(any("!= parse_amount" in e for e in errors), errors)

    def test_fails_on_raw_not_in_input(self) -> None:
        broken = self._fresh_copy()
        broken["test_cases"][0]["expected"]["ingredients"][0]["raw"] = "99 cups"
        errors = validate_data(broken)
        self.assertTrue(any("not found verbatim in input" in e for e in errors), errors)

    def test_fails_on_prep_or_size_word_in_name(self) -> None:
        broken = self._fresh_copy()
        broken["test_cases"][0]["expected"]["ingredients"][6]["name"] = "large eggs"
        errors = validate_data(broken)
        self.assertTrue(any("contains prep/size word" in e for e in errors), errors)

    def test_fails_on_uppercase_name(self) -> None:
        broken = self._fresh_copy()
        broken["test_cases"][0]["expected"]["ingredients"][3]["name"] = "Butter"
        errors = validate_data(broken)
        self.assertTrue(any("starts with uppercase letter" in e for e in errors), errors)

    def test_fails_on_missing_ingredient_field(self) -> None:
        broken = self._fresh_copy()
        del broken["test_cases"][0]["expected"]["ingredients"][0]["optional"]
        errors = validate_data(broken)
        self.assertTrue(any("ingredient keys mismatch" in e for e in errors), errors)

    def test_fails_on_missing_expected_field(self) -> None:
        broken = self._fresh_copy()
        del broken["test_cases"][0]["expected"]["servings"]
        errors = validate_data(broken)
        self.assertTrue(any("expected keys mismatch" in e for e in errors), errors)

    def test_fails_on_invalid_optional_and_servings_types(self) -> None:
        broken = self._fresh_copy()
        broken["test_cases"][0]["expected"]["ingredients"][0]["optional"] = "false"
        broken["test_cases"][0]["expected"]["servings"] = "12"
        errors = validate_data(broken)
        self.assertTrue(any("'optional' must be boolean" in e for e in errors), errors)
        self.assertTrue(any("invalid servings" in e for e in errors), errors)

    def test_fails_on_non_recipe_with_non_empty_fields(self) -> None:
        broken = self._fresh_copy()
        non_recipe = next(tc for tc in broken["test_cases"] if not tc["expected"]["is_recipe"])
        non_recipe["expected"]["name"] = "Fresh Mart Receipt"
        non_recipe["expected"]["steps"] = ["Pay total"]
        errors = validate_data(broken)
        self.assertTrue(any("non-recipe must have name=null" in e for e in errors), errors)
        self.assertTrue(any("non-recipe must have steps=[]" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
