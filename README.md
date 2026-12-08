# doctojson

Benchmark and test suite (`tests.json`) for extracting structured JSON from unstructured and semi-structured **recipe** documents.

## Output Schema

Every test case in `tests.json` expects a JSON object with the following top-level shape:

```json
{
  "is_recipe": true,
  "name": "string | null",
  "ingredients": [
    {
      "name": "string",
      "amount": "number | { \"min\": number, \"max\": number } | null",
      "unit": "string | null",
      "raw": "string | null",
      "notes": "string | null",
      "optional": "boolean",
      "section": "string | null"
    }
  ],
  "steps": ["string"],
  "servings": "integer | { \"min\": integer, \"max\": integer } | null"
}
```

---

## Labeling Rules

### Top-Level Fields

| Field | Type | Rule |
| :--- | :--- | :--- |
| `is_recipe` | `boolean` | `true` if the input describes how to prepare a dish or beverage; `false` if the input is not a recipe (e.g., grocery receipt, menu, article, or email). |
| `name` | `string \| null` | Recipe title with trailing serving annotations (e.g., `(Serves 1)`) stripped. `null` when missing or when `is_recipe` is `false`. |
| `ingredients` | `array<Ingredient>` | Ordered list of ingredients. Empty array `[]` when `is_recipe` is `false`. |
| `steps` | `array<string>` | Ordered preparation instructions with leading numbering or bullet markers (`1.`, `Step 1:`, `-`) stripped. Empty array `[]` when `is_recipe` is `false`. |
| `servings` | `integer \| { "min": integer, "max": integer } \| null` | Exact integer when stated (`"Serves 4"` -> `4`). Range object when a range is stated (`"Serves 4–6"` -> `{"min": 4, "max": 6}`). `null` when omitted or when `is_recipe` is `false`. |

---

### Ingredient Fields

| Field | Type | Rule |
| :--- | :--- | :--- |
| `name` | `string` | Core ingredient name with quantities, units, prep notes, and optional markers removed (e.g., `"all-purpose flour"`, `"garlic"`, `"chili flakes"`). Intrinsic product qualifiers stay in `name` (e.g., `"unsalted butter"`, `"crushed tomatoes"`, `"ground cumin"`, `"fresh cilantro"`). |
| `amount` | `number \| { "min": number, "max": number } \| null` | Numeric quantity converted to decimal (`"1/2"` -> `0.5`, `"2 1/4"` -> `2.25`, `"½"` -> `0.5`, `"1¼"` -> `1.25`). Ranges become `{"min": ..., "max": ...}` (`"2–3"` -> `{"min": 2, "max": 3}`). Qualitative, idiomatic, or missing quantities (`"a pinch"`, `"a splash"`, `"to taste"`, `"handful"`, `"for dusting"`) become `null`. |
| `unit` | `string \| null` | Unit of measurement as written in lowercase (e.g., `"cups"`, `"tsp"`, `"cloves"`, `"g"`, `"ml"`, `"katori"`, `"chammach"`). `null` for count-only items (`"2 large eggs"`) and qualitative/missing quantities (`"a pinch"`, `"to taste"`). |
| `raw` | `string \| null` | Exact quantity/unit/modifier substring as it appeared in the input (e.g., `"2 1/4 cups"`, `"1 cup (240 ml)"`, `"2–3 cloves"`, `"a pinch"`, `"to taste"`). `null` if no quantity phrase appears at all. |
| `notes` | `string \| null` | Preparation, cut, state, temperature, packaging, or measurement qualifiers (see rules below). `null` when none are present. |
| `optional` | `boolean` | `true` if explicitly marked optional (e.g., `"(optional)"`, `"optional"`), else `false`. Strip the optional marker from `name` and `notes`. |
| `section` | `string \| null` | Sub-section header when ingredients are grouped (e.g., `"For the Dough"`, `"Marinade"`, `"Curry Sauce"` with trailing colons stripped). `null` when flat/ungrouped. |

---

### Special Cases & Edge-Case Conventions

1. **Prep Notes (`notes`)**:
   - Post-comma or parenthetical preparation, cut, state, or size-per-piece details go into `notes` rather than `name` (e.g., `"3 cloves garlic, minced"` -> `name: "garlic"`, `notes: "minced"`; `"2 salmon fillets (6 oz each)"` -> `name: "salmon fillets"`, `notes: "6 oz each"`).
   - Measurement qualifiers like `"heaped"`, `"about"`, or `"packed"` are preserved in `raw` and noted in `notes` when helpful (e.g., `"1 heaped tbsp tomato purée"` -> `amount: 1`, `unit: "tbsp"`, `raw: "1 heaped tbsp"`, `notes: "heaped"`).
2. **Ranges**:
   - Ingredient ranges (`"2–3 cloves garlic"`, `"¼ – ½ teaspoon cayenne"`) use `{"min": 2, "max": 3}` or `{"min": 0.25, "max": 0.5}` in `amount`.
   - Serving ranges (`"Serves 4–6"`, `"Yield: 10 to 12 rolls"`) use `{"min": 4, "max": 6}` or `{"min": 10, "max": 12}` in `servings`.
3. **Unicode Fractions**:
   - Unicode vulgar fractions (`½`, `¼`, `¾`, `⅓`, `⅔`, `⅛`) and mixed numbers (`1¼`, `2 and ¾`, `1 ½`) are normalized to decimal numbers in `amount` (`0.5`, `0.25`, `1.25`, `2.75`, `1.5`) while preserving the original characters in `raw`.
4. **Two Units**:
   - When an ingredient specifies two equivalent measurements (e.g., `"1 cup (240 ml) milk"`, `"1.5 lb / 750 g chicken"`), extract the first (primary) `amount` and `unit` (`amount: 1`, `unit: "cup"`) and keep the complete measurement phrase in `raw` (`"1 cup (240 ml)"`).
5. **Sub-Sections**:
   - Group headers like `"For the Dough:"`, `"Marinade:"`, or `"Curry Sauce:"` set `section` on all ingredients under that header (e.g., `"For the Dough"`), without trailing colons.
6. **Multi-Item Lines**:
   - Shared-quantity lines such as `"1 heaping teaspoon each: cumin, coriander, and turmeric"` are split into separate ingredient entries sharing that quantity.
7. **Missing Values**:
   - Missing `servings`, missing numeric `amount`, missing `unit`, missing `raw`, missing `notes`, or missing `section` are always represented as `null` (never omitted or empty string).
8. **Non-Recipes (`is_recipe: false`)**:
   - Documents that are not recipes (e.g., receipts, menus, essays) return `is_recipe: false`, `name: null`, `ingredients: []`, `steps: []`, `servings: null`.

---

## Test Suite Overview (`tests.json`)

`tests.json` contains **25 test cases**:
- **`recipe-01` – `recipe-12`**: Standard recipes covering diverse formatting styles.
- **`recipe-13` – `recipe-15`**: Initial tricky cases (missing field, confusing quantities like `"a pinch"`, non-English culinary terms).
- **`recipe-16` – `recipe-25`**: 10 hard cases including **6 real recipes from public recipe websites** (Simple Veganista, Sally's Baking Addiction, RecipeTin Eats, BBC Good Food, Cookie and Kate), paragraph-embedded ingredients with no headers, a Hinglish recipe, dual-unit + optional + range combinations, and a non-recipe adversarial input.
