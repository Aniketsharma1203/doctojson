#!/usr/bin/env python3
"""Unit tests for score.py using small hand-crafted cases with known scores."""

import unittest

from score import score_data


def _make_ing(
    name: str,
    amount=None,
    unit=None,
    raw=None,
    optional: bool = False,
) -> dict:
    return {
        "name": name,
        "amount": amount,
        "unit": unit,
        "raw": raw,
        "notes": None,
        "optional": optional,
        "section": None,
    }


def _wrap(test_cases: list[dict], results: list[dict]) -> tuple[dict, dict]:
    return {"test_cases": test_cases}, {"results": results}


class TestScore(unittest.TestCase):
    def test_range_zero_for_null_pinch_is_flagged(self) -> None:
        tc = {
            "id": "pinch-case",
            "category": "tricky_confusing_quantity",
            "expected": {
                "is_recipe": True,
                "name": "chai",
                "ingredients": [_make_ing("cardamom", amount=None, unit=None, raw="a pinch")],
                "steps": ["Boil."],
                "servings": 2,
            },
        }
        res = {
            "id": "pinch-case",
            "valid_json": True,
            "parsed": {
                "is_recipe": True,
                "name": "chai",
                "ingredients": [_make_ing("cardamom", amount={"min": 0, "max": 0}, unit=None, raw="a pinch")],
                "steps": ["Boil."],
                "servings": 2,
            },
        }
        buckets = score_data(*_wrap([tc], [res]))
        ov = buckets["overall"]
        self.assertEqual(ov.matched_ings, 1)
        self.assertEqual(ov.amount_ok, 0)
        self.assertEqual(len(ov.zero_for_null_errors), 1)
        self.assertEqual(ov.zero_for_null_errors[0][0], "pinch-case")

    def test_word_subset_matching_pairs_egg_and_lentils(self) -> None:
        tc = {
            "id": "subset-case",
            "category": "standard",
            "expected": {
                "is_recipe": True,
                "name": "lentil bake",
                "ingredients": [
                    _make_ing("egg", amount=2, unit=None, raw="2"),
                    _make_ing("brown or green lentils", amount=1, unit="cup", raw="1 cup"),
                ],
                "steps": ["Bake."],
                "servings": 4,
            },
        }
        res = {
            "id": "subset-case",
            "valid_json": True,
            "parsed": {
                "is_recipe": True,
                "name": "lentil bake",
                "ingredients": [
                    _make_ing("large egg", amount=2, unit=None, raw="2"),
                    _make_ing("lentils", amount=1, unit="cup", raw="1 cup"),
                ],
                "steps": ["Bake."],
                "servings": 4,
            },
        }
        buckets = score_data(*_wrap([tc], [res]))
        std = buckets["standard"]
        self.assertEqual(std.matched_ings, 2)
        self.assertEqual(std.missing_ings, 0)
        self.assertEqual(std.extra_ings, 0)
        self.assertEqual(std.amount_ok, 2)
        self.assertEqual(std.unit_ok, 2)

    def test_consistency_violation_on_non_recipe_with_ingredients(self) -> None:
        tc = {
            "id": "receipt-1",
            "category": "hard_not_a_recipe",
            "expected": {
                "is_recipe": False,
                "name": None,
                "ingredients": [],
                "steps": [],
                "servings": None,
            },
        }
        res = {
            "id": "receipt-1",
            "valid_json": True,
            "parsed": {
                "is_recipe": False,
                "name": None,
                "ingredients": [_make_ing("tomatoes", amount=2, unit="kg")],
                "steps": [],
                "servings": None,
            },
        }
        buckets = score_data(*_wrap([tc], [res]))
        hard = buckets["hard"]
        self.assertEqual(hard.is_recipe_ok, 1)
        self.assertEqual(hard.consistency_violations, ["receipt-1"])

    def test_severe_amount_error_over_10x_is_flagged(self) -> None:
        tc = {
            "id": "severe-amt",
            "category": "standard",
            "expected": {
                "is_recipe": True,
                "name": "soup",
                "ingredients": [_make_ing("tomatoes", amount=500, unit="g")],
                "steps": ["Simmer."],
                "servings": 2,
            },
        }
        res = {
            "id": "severe-amt",
            "valid_json": True,
            "parsed": {
                "is_recipe": True,
                "name": "soup",
                "ingredients": [_make_ing("tomatoes", amount=0.5, unit="g")],
                "steps": ["Simmer."],
                "servings": 2,
            },
        }
        buckets = score_data(*_wrap([tc], [res]))
        ov = buckets["overall"]
        self.assertEqual(ov.amount_ok, 0)
        self.assertEqual(len(ov.severe_amount_errors), 1)
        self.assertEqual(ov.severe_amount_errors[0], ("severe-amt", "tomatoes", 500, 0.5))

    def test_missing_extra_and_optional_counts(self) -> None:
        tc = {
            "id": "counts-case",
            "category": "hard_optional",
            "expected": {
                "is_recipe": True,
                "name": "toast",
                "ingredients": [
                    _make_ing("bread", amount=1, unit="slice", optional=False),
                    _make_ing("chili flakes", amount=0.5, unit="tsp", optional=True),
                ],
                "steps": ["Toast."],
                "servings": 1,
            },
        }
        res = {
            "id": "counts-case",
            "valid_json": True,
            "parsed": {
                "is_recipe": True,
                "name": "toast",
                "ingredients": [
                    _make_ing("bread", amount=1, unit="slice", optional=False),
                    _make_ing("butter", amount=1, unit="tbsp", optional=False),
                ],
                "steps": ["Toast."],
                "servings": 1,
            },
        }
        buckets = score_data(*_wrap([tc], [res]))
        hard = buckets["hard"]
        self.assertEqual(hard.matched_ings, 1)
        self.assertEqual(hard.missing_ings, 1)
        self.assertEqual(hard.extra_ings, 1)
        self.assertEqual(hard.optional_ok, 1)


if __name__ == "__main__":
    unittest.main()
