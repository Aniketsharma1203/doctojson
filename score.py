#!/usr/bin/env python3
"""Score LLM extraction runs against tests.json."""

import argparse
import difflib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class BucketStats:
    cases: int = 0
    valid_json: int = 0
    is_recipe_ok: int = 0
    name_ok: int = 0
    servings_ok: int = 0
    matched_ings: int = 0
    ing_name_exact: int = 0
    amount_ok: int = 0
    unit_ok: int = 0
    optional_ok: int = 0
    missing_ings: int = 0
    extra_ings: int = 0
    consistency_violations: list[str] = field(default_factory=list)
    zero_for_null_errors: list[tuple[str, str, Any, Any]] = field(default_factory=list)
    severe_amount_errors: list[tuple[str, str, Any, Any]] = field(default_factory=list)


def _norm_str(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, str):
        return val.strip().lower()
    return str(val).strip().lower()


def _amounts_equal(exp_amt: Any, pred_amt: Any, tol: float = 0.01) -> bool:
    if exp_amt is None or pred_amt is None:
        return exp_amt is None and pred_amt is None
    if isinstance(exp_amt, dict) and isinstance(pred_amt, dict):
        return _amounts_equal(exp_amt.get("min"), pred_amt.get("min"), tol) and _amounts_equal(
            exp_amt.get("max"), pred_amt.get("max"), tol
        )
    if (
        isinstance(exp_amt, (int, float))
        and not isinstance(exp_amt, bool)
        and isinstance(pred_amt, (int, float))
        and not isinstance(pred_amt, bool)
    ):
        return math.isclose(float(exp_amt), float(pred_amt), abs_tol=tol)
    return False


def _is_zero_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and val == 0


def _is_zero_amount(val: Any) -> bool:
    """Return True for scalar 0 / 0.0 or a {min: 0, max: 0} range."""
    if _is_zero_number(val):
        return True
    if isinstance(val, dict):
        return _is_zero_number(val.get("min")) and _is_zero_number(val.get("max"))
    return False


def _numeric_rep(val: Any) -> float | None:
    """Return a positive/numeric scalar representative (midpoint for ranges) or None."""
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    if isinstance(val, dict):
        lo = val.get("min")
        hi = val.get("max")
        if (
            isinstance(lo, (int, float))
            and not isinstance(lo, bool)
            and isinstance(hi, (int, float))
            and not isinstance(hi, bool)
        ):
            return (float(lo) + float(hi)) / 2.0
    return None


def _is_severe_amount_error(exp_amt: Any, pred_amt: Any, factor: float = 10.0) -> bool:
    """Return True when both amounts are positive and differ by more than `factor`x."""
    e_val = _numeric_rep(exp_amt)
    p_val = _numeric_rep(pred_amt)
    if e_val is None or p_val is None or e_val <= 0 or p_val <= 0:
        return False
    return (p_val / e_val) > factor or (e_val / p_val) > factor


def _servings_equal(exp_srv: Any, pred_srv: Any) -> bool:
    if exp_srv is None or pred_srv is None:
        return exp_srv is None and pred_srv is None
    if isinstance(exp_srv, dict) and isinstance(pred_srv, dict):
        return exp_srv.get("min") == pred_srv.get("min") and exp_srv.get("max") == pred_srv.get("max")
    if (
        isinstance(exp_srv, int)
        and not isinstance(exp_srv, bool)
        and isinstance(pred_srv, int)
        and not isinstance(pred_srv, bool)
    ):
        return exp_srv == pred_srv
    return False


def match_ingredients(
    exp_ings: list[dict[str, Any]],
    pred_ings: list[dict[str, Any]],
    threshold: float = 0.55,
) -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Greedily match expected and predicted ingredients by difflib or word-subset overlap."""
    candidates: list[tuple[float, int, int]] = []
    for ei, e_ing in enumerate(exp_ings):
        e_name = _norm_str(e_ing.get("name")) or ""
        e_words = set(e_name.split())
        for pi, p_ing in enumerate(pred_ings):
            p_name = _norm_str(p_ing.get("name")) or ""
            p_words = set(p_name.split())
            if not e_name or not p_name:
                continue
            ratio = difflib.SequenceMatcher(None, e_name, p_name).ratio()
            is_subset = bool(e_words and p_words and (e_words <= p_words or p_words <= e_words))
            if is_subset:
                score = max(ratio, 0.90)
                candidates.append((score, ei, pi))
            elif ratio >= threshold:
                candidates.append((ratio, ei, pi))

    candidates.sort(key=lambda x: x[0], reverse=True)
    used_exp: set[int] = set()
    used_pred: set[int] = set()
    matched: list[tuple[dict[str, Any], dict[str, Any]]] = []

    for _, ei, pi in candidates:
        if ei not in used_exp and pi not in used_pred:
            used_exp.add(ei)
            used_pred.add(pi)
            matched.append((exp_ings[ei], pred_ings[pi]))

    missing = [e for i, e in enumerate(exp_ings) if i not in used_exp]
    extra = [p for i, p in enumerate(pred_ings) if i not in used_pred]
    return matched, missing, extra


def score_data(tests_data: dict[str, Any], run_data: dict[str, Any]) -> dict[str, BucketStats]:
    """Compute BucketStats for overall, standard, and hard categories."""
    expected_by_id = {tc["id"]: tc for tc in tests_data["test_cases"]}
    buckets = {
        "overall": BucketStats(),
        "standard": BucketStats(),
        "hard": BucketStats(),
    }

    for res in run_data["results"]:
        tid = res["id"]
        tc = expected_by_id[tid]
        exp = tc["expected"]
        pred = res.get("parsed")
        cat_bucket = "standard" if tc.get("category") == "standard" else "hard"

        for b in (buckets["overall"], buckets[cat_bucket]):
            b.cases += 1
            if res.get("valid_json") and isinstance(pred, dict):
                b.valid_json += 1
            else:
                b.missing_ings += len(exp.get("ingredients", []))
                continue

            if pred.get("is_recipe") == exp.get("is_recipe"):
                b.is_recipe_ok += 1

            pred_ings = pred.get("ingredients") if isinstance(pred.get("ingredients"), list) else []
            if pred.get("is_recipe") is False and len(pred_ings) > 0:
                b.consistency_violations.append(tid)

            if _norm_str(pred.get("name")) == _norm_str(exp.get("name")):
                b.name_ok += 1

            if _servings_equal(exp.get("servings"), pred.get("servings")):
                b.servings_ok += 1

            exp_ings = exp.get("ingredients") or []
            matched, missing, extra = match_ingredients(exp_ings, pred_ings)

            b.matched_ings += len(matched)
            b.missing_ings += len(missing)
            b.extra_ings += len(extra)

            for e_ing, p_ing in matched:
                if _norm_str(e_ing.get("name")) == _norm_str(p_ing.get("name")):
                    b.ing_name_exact += 1

                exp_amt = e_ing.get("amount")
                pred_amt = p_ing.get("amount")
                if _amounts_equal(exp_amt, pred_amt):
                    b.amount_ok += 1
                else:
                    if exp_amt is None and _is_zero_amount(pred_amt):
                        b.zero_for_null_errors.append(
                            (tid, e_ing.get("name", ""), e_ing.get("raw"), pred_amt)
                        )
                    if _is_severe_amount_error(exp_amt, pred_amt):
                        b.severe_amount_errors.append(
                            (tid, e_ing.get("name", ""), exp_amt, pred_amt)
                        )

                if _norm_str(e_ing.get("unit")) == _norm_str(p_ing.get("unit")):
                    b.unit_ok += 1

                if p_ing.get("optional") is e_ing.get("optional"):
                    b.optional_ok += 1

    return buckets


def _pct(num: int, den: int) -> str:
    if den == 0:
        return "n/a"
    return f"{(num / den) * 100:5.1f}% ({num}/{den})"


def _print_bucket(label: str, s: BucketStats) -> None:
    print(f"=== {label} ({s.cases} cases) ===")
    print(f"  valid_json            : {_pct(s.valid_json, s.cases)}")
    print(f"  is_recipe             : {_pct(s.is_recipe_ok, s.cases)}")
    print(f"  consistency_violations: {len(s.consistency_violations)}")
    print(f"  name                  : {_pct(s.name_ok, s.cases)}")
    print(f"  servings              : {_pct(s.servings_ok, s.cases)}")
    print(f"  ing_name              : {_pct(s.ing_name_exact, s.matched_ings)} (exact on matched)")
    print(f"  amount                : {_pct(s.amount_ok, s.matched_ings)}")
    print(f"  unit                  : {_pct(s.unit_ok, s.matched_ings)}")
    print(f"  optional              : {_pct(s.optional_ok, s.matched_ings)}")
    print(f"  missing_ing           : {s.missing_ings}")
    print(f"  extra_ing             : {s.extra_ings}")
    print(f"  amt_0_null            : {len(s.zero_for_null_errors)}")
    print(f"  amt_off_gt_10x        : {len(s.severe_amount_errors)}")


def score_run(tests_path: Path, run_path: Path) -> dict[str, BucketStats]:
    with tests_path.open("r", encoding="utf-8") as f:
        tests_data = json.load(f)
    with run_path.open("r", encoding="utf-8") as f:
        run_data = json.load(f)

    buckets = score_data(tests_data, run_data)

    print(f"Run: {run_path} (model={run_data.get('model')}, date={run_data.get('date')})\n")
    _print_bucket("OVERALL", buckets["overall"])
    print()
    _print_bucket("STANDARD", buckets["standard"])
    print()
    _print_bucket("HARD (tricky + hard)", buckets["hard"])

    ov = buckets["overall"]
    if ov.consistency_violations:
        print("\nConsistency violations (is_recipe=false with non-empty ingredients):")
        for tid in ov.consistency_violations:
            print(f"  - [{tid}]")

    if ov.zero_for_null_errors:
        print("\nFlagged amount=0 (or {min:0, max:0}) where expected is null:")
        for tid, ing_name, raw, pred_amt in ov.zero_for_null_errors:
            print(f"  - [{tid}] {ing_name!r} (raw={raw!r}, pred={pred_amt!r})")

    if ov.severe_amount_errors:
        print("\nSevere amount errors (>10x off):")
        for tid, ing_name, exp_amt, pred_amt in ov.severe_amount_errors:
            print(f"  - [{tid}] {ing_name!r} (expected={exp_amt!r}, pred={pred_amt!r})")

    return buckets


def _latest_run() -> Path:
    runs = sorted(Path("runs").glob("*.json"))
    if not runs:
        raise FileNotFoundError("No run files found in runs/.")
    return runs[-1]


def main() -> int:
    parser = argparse.ArgumentParser(description="Score an extraction run against tests.json.")
    parser.add_argument("--tests", default="tests.json", help="Path to tests.json")
    parser.add_argument("--run", default=None, help="Path to runs/<model>_<date>.json (defaults to latest)")
    args = parser.parse_args()

    run_path = Path(args.run) if args.run else _latest_run()
    score_run(Path(args.tests), run_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
