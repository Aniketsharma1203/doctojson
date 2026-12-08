#!/usr/bin/env python3
"""Run recipe-to-JSON extraction on tests.json using a local Ollama model."""

import argparse
import json
import re
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any

DEFAULT_MODEL = "llama3:latest"
DEFAULT_OLLAMA_URL = "http://localhost:11434/api/chat"

RECIPE_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["is_recipe", "name", "ingredients", "steps", "servings"],
    "properties": {
        "is_recipe": {"type": "boolean"},
        "name": {"type": ["string", "null"]},
        "ingredients": {
            "type": "array",
            "items": {
                "type": "object",
                "required": [
                    "name",
                    "amount",
                    "unit",
                    "raw",
                    "notes",
                    "optional",
                    "section",
                ],
                "properties": {
                    "name": {"type": "string"},
                    "amount": {
                        "type": ["number", "object", "null"],
                        "properties": {
                            "min": {"type": "number"},
                            "max": {"type": "number"},
                        },
                        "required": ["min", "max"],
                    },
                    "unit": {"type": ["string", "null"]},
                    "raw": {"type": ["string", "null"]},
                    "notes": {"type": ["string", "null"]},
                    "optional": {"type": "boolean"},
                    "section": {"type": ["string", "null"]},
                },
            },
        },
        "steps": {
            "type": "array",
            "items": {"type": "string"},
        },
        "servings": {
            "type": ["integer", "object", "null"],
            "properties": {
                "min": {"type": "integer"},
                "max": {"type": "integer"},
            },
            "required": ["min", "max"],
        },
    },
}

SYSTEM_PROMPT = """You extract structured recipe JSON from raw text.
Return ONLY a JSON object matching this exact schema:
{
  "is_recipe": boolean,
  "name": string | null,
  "ingredients": [
    {
      "name": string,
      "amount": number | {"min": number, "max": number} | null,
      "unit": string | null,
      "raw": string | null,
      "notes": string | null,
      "optional": boolean,
      "section": string | null
    }
  ],
  "steps": [string],
  "servings": integer | {"min": integer, "max": integer} | null
}

Rules:
- If the text is NOT a recipe (e.g., receipt, invoice, menu, article), return:
  {"is_recipe": false, "name": null, "ingredients": [], "steps": [], "servings": null}
- name: recipe title without "(Serves ...)", or null if missing.
- ingredients:
  - name: lowercase core ingredient name without quantity, unit, prep/size words, or "(optional)". Keep proper nouns capitalized (e.g., "Pecorino Romano", "Roma tomatoes", "Parmesan", "Brussels sprouts") and pantry products ("unsalted butter", "ground cumin", "dried oregano", canned "crushed tomatoes"/"diced tomatoes", "crushed red pepper flakes").
  - amount: decimal number (e.g., 1/2 -> 0.5, 2 1/4 -> 2.25, ½ -> 0.5, 1¼ -> 1.25), {"min": n, "max": n} for ranges ("2–3"), or null for qualitative phrases ("a pinch", "a splash", "to taste", "handful").
  - unit: canonical lowercase short form ("tbsp", "tsp", "cup", "oz", "lb", "g", "kg", "ml", "liter", "clove", "slice", "sprig", "can"; map "kaliyan" -> "clove"). Keep regional/descriptive units as written ("katori", "chammach", "bade chammach", "chota chammach", "knob"). null for count-only items or qualitative amounts.
  - raw: exact quantity+unit substring from input, or null if none.
  - notes: prep, state, and size words regardless of position ("large", "medium", "small", "chopped", "grated", "freshly grated", "freshly ground", "minced", "diced", "sliced", "melted", "softened", "shredded", "whipped", "trimmed", "halved", "smashed", "peeled", "pressed", "seeded", "rinsed", "drained", "boiled", "heaped", "about"). For "1 large can (28 ounces)", extract amount=28, unit="oz", notes="1 large can".
  - optional: true if marked optional, else false.
  - section: sub-section header without colon (e.g. "For the Dough", "Marinade"), else null.
- steps: ordered instruction strings with leading numbering/bullets stripped.
- servings: integer, {"min": int, "max": int} for ranges ("Serves 4–6"), or null if omitted."""


def sanitize_model_name(model: str) -> str:
    """Turn a model identifier like 'llama3:latest' into a safe filename token."""
    return re.sub(r"[^a-zA-Z0-9._-]+", "_", model).strip("_")


def call_ollama(
    text: str,
    model: str = DEFAULT_MODEL,
    url: str = DEFAULT_OLLAMA_URL,
    timeout: int = 120,
) -> tuple[str | None, str | None]:
    """Call Ollama /api/chat with JSON schema structured output."""
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
        "format": RECIPE_JSON_SCHEMA,
        "stream": False,
        "options": {"temperature": 0},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        content = body.get("message", {}).get("content")
        return content, None
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
        return None, f"{type(exc).__name__}: {exc}"


def run_extraction(
    tests_path: Path,
    out_path: Path,
    model: str,
    url: str,
) -> dict[str, Any]:
    """Run extraction across all test cases and write results to out_path."""
    with tests_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    results: list[dict[str, Any]] = []
    valid_json_count = 0

    for tc in data["test_cases"]:
        tid = tc["id"]
        start = time.monotonic()
        raw_response, req_error = call_ollama(tc["input"], model=model, url=url)
        latency = round(time.monotonic() - start, 3)

        parsed = None
        valid_json = False
        parse_error = req_error

        if raw_response is not None:
            try:
                parsed = json.loads(raw_response)
                valid_json = True
                valid_json_count += 1
            except json.JSONDecodeError as exc:
                parse_error = f"JSONDecodeError: {exc}"

        results.append(
            {
                "id": tid,
                "category": tc.get("category"),
                "raw_response": raw_response,
                "parsed": parsed,
                "valid_json": valid_json,
                "error": parse_error,
                "latency_s": latency,
            }
        )
        status = "OK" if valid_json else f"FAIL ({parse_error})"
        print(f"[{tid}] {status} ({latency:.2f}s)")

    output_doc = {
        "model": model,
        "date": date.today().isoformat(),
        "total": len(results),
        "valid_json_count": valid_json_count,
        "results": results,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(output_doc, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"\nSaved {len(results)} results ({valid_json_count} valid JSON) to {out_path}")
    return output_doc


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract recipe JSON via Ollama.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"Ollama model (default: {DEFAULT_MODEL})")
    parser.add_argument("--url", default=DEFAULT_OLLAMA_URL, help=f"Ollama chat API URL (default: {DEFAULT_OLLAMA_URL})")
    parser.add_argument("--tests", default="tests.json", help="Path to tests.json")
    parser.add_argument("--out", default=None, help="Output path (default: runs/<model>_<date>.json)")
    args = parser.parse_args()

    out_path = (
        Path(args.out)
        if args.out
        else Path("runs") / f"{sanitize_model_name(args.model)}_{date.today().isoformat()}.json"
    )
    run_extraction(Path(args.tests), out_path, model=args.model, url=args.url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
