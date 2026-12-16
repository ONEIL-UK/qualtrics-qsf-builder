#!/usr/bin/env python3
"""
Qualtrics .qsf Compiler & Research Design Macro Engine.

Compiles a declarative Study Spec (JSON or optional YAML) into a live-verified,
import-ready Qualtrics .qsf JSON file using Python 3.9+ standard library only.

Public API:
    compile_spec(spec: dict, tier: str = "free", layout: str = "classic") -> dict
    generate_codebook(spec: dict, qsf: dict) -> str
    generate_mermaid(qsf: dict) -> str

CLI:
    python3 scripts/qsf_compiler.py <spec.json|yaml> -o <out.qsf>
        [--tier free|enterprise] [--layout classic|simple]
        [--codebook <out.md>] [--flow <out.mmd>] [--no-lint]
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import html
import itertools
import json
import math
import random
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

try:
    from _qsf_common import (  # type: ignore
        MAX_WALK_DEPTH,
        clean_text,
        generate_codebook as _common_generate_codebook,
        generate_mermaid as _common_generate_mermaid,
        get_element as _common_get_element,
        iter_blocks as _common_iter_blocks,
        validate_http_url,
    )
except ImportError:
    from ._qsf_common import (  # type: ignore
        MAX_WALK_DEPTH,
        clean_text,
        generate_codebook as _common_generate_codebook,
        generate_mermaid as _common_generate_mermaid,
        get_element as _common_get_element,
        iter_blocks as _common_iter_blocks,
        validate_http_url,
    )

try:
    import yaml  # type: ignore
except ImportError:
    yaml = None


# ---------------------------------------------------------------------------
# Constants & Canonical Mappings
# ---------------------------------------------------------------------------

BASE62_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"

OPERATOR_MAP: Dict[str, str] = {
    "selected": "Selected",
    "not_selected": "NotSelected",
    "displayed": "Displayed",
    "not_displayed": "NotDisplayed",
    "eq": "EqualTo",
    "neq": "NotEqualTo",
    "gt": "GreaterThan",
    "gte": "GreaterThanOrEqual",
    "lt": "LessThan",
    "lte": "LessThanOrEqual",
    "contains": "Contains",
    "not_contains": "DoesNotContain",
    "empty": "Empty",
    "not_empty": "NotEmpty",
    "regex": "MatchesRegex",
    "is": "Is",
    "is_not": "IsNot",
    "met": "QuotaMet",
    "not_met": "QuotaNotMet",
}

OPERATOR_LABELS: Dict[str, str] = {
    "Selected": "Is Selected",
    "NotSelected": "Is Not Selected",
    "Displayed": "Is Displayed",
    "NotDisplayed": "Is Not Displayed",
    "EqualTo": "Is Equal to",
    "NotEqualTo": "Is Not Equal to",
    "GreaterThan": "Is Greater Than",
    "GreaterThanOrEqual": "Is Greater Than or Equal to",
    "LessThan": "Is Less Than",
    "LessThanOrEqual": "Is Less Than or Equal to",
    "Contains": "Contains",
    "DoesNotContain": "Does Not Contain",
    "Empty": "Is Empty",
    "NotEmpty": "Is Not Empty",
    "MatchesRegex": "Matches Regex",
    "Is": "Is",
    "IsNot": "Is Not",
    "QuotaMet": "Has Been Met",
    "QuotaNotMet": "Has Not Been Met",
}

CARRY_FORWARD_MODE_MAP: Dict[str, str] = {
    "selected": "SelectedChoices",
    "selected_text": "SelectedChoicesTextEntry",
    "unselected": "UnselectedChoices",
    "displayed": "DisplayedChoices",
    "not_displayed": "NotDisplayedChoices",
    "all": "AllChoices",
    "all_text": "AllChoicesTextEntry",
}

EMBEDDED_VAR_TYPE_MAP: Dict[str, str] = {
    "string": "String",
    "text": "String",
    "nominal": "Nominal",
    "text_set": "Nominal",
    "multi_nominal": "MultiValueNominal",
    "multi_text_set": "MultiValueNominal",
    "ordinal": "Ordinal",
    "number_set": "Ordinal",
    "scale": "Scale",
    "number": "Scale",
    "date": "Date",
    "filter_only": "FilterOnly",
}

QUESTION_TYPE_MAP: Dict[str, Tuple[str, str, Optional[str]]] = {
    "db": ("DB", "TB", None),
    "mc_single": ("MC", "SAVR", "TX"),
    "mc_single_horizontal": ("MC", "SAHR", "TX"),
    "mc_single_columns": ("MC", "SACOL", "TX"),
    "mc_multi": ("MC", "MAVR", "TX"),
    "mc_multi_horizontal": ("MC", "MAHR", "TX"),
    "mc_multi_columns": ("MC", "MACOL", "TX"),
    "mc_dropdown": ("MC", "DL", None),
    "mc_select_box": ("MC", "SB", None),
    "mc_multi_select_box": ("MC", "MSB", None),
    "nps": ("MC", "NPS", None),
    "matrix_likert": ("Matrix", "Likert", "SingleAnswer"),
    "matrix_multi": ("Matrix", "Likert", "MultipleAnswer"),
    "matrix_carousel": ("Matrix", "Likert", "SACV"),
    "matrix_maxdiff": ("Matrix", "MaxDiff", None),
    "matrix_bipolar": ("Matrix", "Bipolar", None),
    "matrix_profile": ("Matrix", "Profile", "SingleAnswer"),
    "matrix_cs": ("Matrix", "CS", "WTB"),
    "matrix_te": ("Matrix", "TE", "Long"),
    "te_single": ("TE", "SL", None),
    "te_multi": ("TE", "ML", None),
    "te_essay": ("TE", "ESTB", None),
    "te_form": ("TE", "FORM", None),
    "te_password": ("TE", "PW", None),
    "rank_order": ("RO", "DND", "TX"),
    "slider": ("Slider", "HSLIDER", None),
    "slider_bars": ("Slider", "HBAR", None),
    "star_rating": ("Slider", "STAR", None),
    "constant_sum": ("CS", "VRTL", "TX"),
    "side_by_side": ("SBS", "SBSMatrix", None),
    "pgr": ("PGR", "DragAndDrop", "NoColumns"),
    "timing": ("Timing", "PageTimer", None),
    "meta": ("Meta", "Browser", None),
    "signature": ("Draw", "Signature", None),
    "captcha": ("Captcha", "V2", None),
}

SUS_ITEMS: List[Tuple[str, bool]] = [
    ("I think that I would like to use {product} frequently.", False),
    ("I found {product} unnecessarily complex.", True),
    ("I thought {product} was easy to use.", False),
    ("I think that I would need the support of a technical person to be able to use {product}.", True),
    ("I found the various functions in {product} were well integrated.", False),
    ("I thought there was too much inconsistency in {product}.", True),
    ("I would imagine that most people would learn to use {product} very quickly.", False),
    ("I found {product} very cumbersome to use.", True),
    ("I felt very confident using {product}.", False),
    ("I needed to learn a lot of things before I could get going with {product}.", True),
]

SUS_SCALE_LABELS: List[Tuple[str, str]] = [
    ("strongly_disagree", "Strongly disagree"),
    ("disagree", "Disagree"),
    ("neutral", "Neither agree nor disagree"),
    ("agree", "Agree"),
    ("strongly_agree", "Strongly agree"),
]

UMUX_SCALE_LABELS: List[Tuple[str, str]] = [
    ("1", "1 - Strongly disagree"),
    ("2", "2"),
    ("3", "3"),
    ("4", "4 - Neither agree nor disagree"),
    ("5", "5"),
    ("6", "6"),
    ("7", "7 - Strongly agree"),
]

SYMBOLIC_PIPE_RE = re.compile(r"\$\{(q|ed|lm|score):([^}]+)\}")


# ---------------------------------------------------------------------------
# Helper Utilities
# ---------------------------------------------------------------------------

def _deterministic_id(prefix: str, seed_key: str, used: set[str]) -> str:
    """Generate a deterministic, neutral 15-char alphanumeric Qualtrics ID."""
    attempt = 0
    while True:
        digest = hashlib.sha256(f"{prefix}:{seed_key}:{attempt}".encode("utf-8")).digest()
        chars: List[str] = []
        val = int.from_bytes(digest[:16], "big")
        for _ in range(15):
            val, rem = divmod(val, 62)
            chars.append(BASE62_ALPHABET[rem])
        candidate = f"{prefix}_{''.join(chars)}"
        if candidate not in used:
            used.add(candidate)
            return candidate
        attempt += 1


def _truncate_description(text: str, fallback: str = "Question", max_len: int = 80) -> str:
    """Produce a plain-text description strictly <= max_len characters."""
    plain = clean_text(text, max_len=max_len)
    if not plain:
        return clean_text(fallback, max_len=max_len)
    return plain


def _require_item_label(item: Any, *, context: str) -> str:
    """Extract a choice/row/answer display label cleanly, raising ValueError if absent."""
    if not isinstance(item, dict):
        return str(item)
    for key in ("label", "text", "id"):
        if key in item and item[key] is not None:
            return str(item[key])
    raise ValueError(f"{context} is missing required 'label' field: {item!r}.")


def _normalize_question_ids(blocks: Dict[str, Dict[str, Any]]) -> None:
    """Assign deterministic fallback IDs to any questions that omit 'id'."""
    used_ids: set[str] = set()
    for blk in blocks.values():
        if not isinstance(blk, dict):
            continue
        for q in blk.get("questions") or []:
            if isinstance(q, dict) and q.get("type") != "page_break" and q.get("id"):
                used_ids.add(str(q["id"]))

    for blk_slug, blk in blocks.items():
        if not isinstance(blk, dict):
            continue
        safe_blk = _sanitize_slug(blk_slug)
        for q_idx, q in enumerate(blk.get("questions") or [], start=1):
            if not isinstance(q, dict) or q.get("type") == "page_break":
                continue
            if not q.get("id"):
                base = f"_q_{safe_blk}_{q_idx}"
                cand = base
                suffix = 2
                while cand in used_ids:
                    cand = f"{base}_{suffix}"
                    suffix += 1
                q["id"] = cand
                used_ids.add(cand)


def _sanitize_slug(raw: str) -> str:
    """Convert arbitrary text into a clean identifier slug."""
    s = re.sub(r"[^A-Za-z0-9_]+", "_", str(raw).strip()).strip("_")
    return s or "item"


def _bool_str(val: bool) -> str:
    return "true" if val else "false"


def _yes_no(val: bool) -> str:
    return "Yes" if val else "No"


def _deep_substitute_templates(
    obj: Any, replacements: Dict[str, str], depth: int = 0
) -> Any:
    """Recursively replace {{key}} placeholders in strings throughout a structure."""
    if depth > MAX_WALK_DEPTH:
        raise ValueError(f"Template nesting depth exceeds maximum allowed ({MAX_WALK_DEPTH}).")
    if isinstance(obj, str):
        out = obj
        for k, v in replacements.items():
            out = out.replace("{{" + k + "}}", v)
        return out
    if isinstance(obj, list):
        return [_deep_substitute_templates(item, replacements, depth + 1) for item in obj]
    if isinstance(obj, dict):
        return {k: _deep_substitute_templates(v, replacements, depth + 1) for k, v in obj.items()}
    return obj


def _rewrite_question_refs(obj: Any, id_map: Dict[str, str], depth: int = 0) -> Any:
    """Rewrite symbolic question slug references inside cloned template questions."""
    if depth > MAX_WALK_DEPTH:
        raise ValueError(f"Template reference nesting depth exceeds maximum allowed ({MAX_WALK_DEPTH}).")
    if isinstance(obj, str):
        def _repl(match: re.Match[str]) -> str:
            kind, body = match.group(1), match.group(2)
            if kind == "q":
                parts = body.split(":")
                if parts[0] in id_map:
                    parts[0] = id_map[parts[0]]
                return "${q:" + ":".join(parts) + "}"
            return match.group(0)
        return SYMBOLIC_PIPE_RE.sub(_repl, obj)
    if isinstance(obj, list):
        return [_rewrite_question_refs(item, id_map, depth + 1) for item in obj]
    if isinstance(obj, dict):
        out: Dict[str, Any] = {}
        for k, v in obj.items():
            if k in ("q", "from") and isinstance(v, str) and v in id_map:
                out[k] = id_map[v]
            elif k == "to" and isinstance(v, str) and v in id_map:
                out[k] = id_map[v]
            else:
                out[k] = _rewrite_question_refs(v, id_map, depth + 1)
        return out
    return obj


def _ensure_embedded_declared(
    embedded_list: List[Dict[str, Any]],
    name: str,
    var_type: str = "string",
    value: str = "",
) -> None:
    """Register an embedded data field in the spec if not already declared."""
    if not name:
        return
    for item in embedded_list:
        if item.get("name") == name:
            return
    embedded_list.append({"name": name, "type": var_type, "value": value})


def _ensure_scoring_category(
    categories: List[Dict[str, Any]],
    cat_id: str,
    name: Optional[str] = None,
    description: str = "",
) -> None:
    """Register a scoring category in the spec if not already declared."""
    for cat in categories:
        if cat.get("id") == cat_id:
            return
    categories.append(
        {
            "id": cat_id,
            "name": name or cat_id,
            "description": description or f"Auto-registered scoring category {cat_id}",
        }
    )


# ---------------------------------------------------------------------------
# Experimental Design Algorithms (Williams Latin Square, BIBD, MaxDiff)
# ---------------------------------------------------------------------------

def generate_williams_latin_square(n: int) -> List[List[int]]:
    """
    Construct a Williams (1949) balanced Latin Square for n treatments (0..n-1).
    - Even n: returns n rows; every ordered adjacent pair (a, b) occurs once.
    - Odd  n: returns 2n rows (cyclic shifts of seed + its reverse); every
              ordered adjacent pair (a, b) occurs exactly twice.
    """
    if n <= 0:
        return []
    if n == 1:
        return [[0]]

    # Canonical Williams first row: [0, 1, n-1, 2, n-2, 3, ...]
    first_row: List[int] = [0]
    low = 1
    high = n - 1
    take_low = True
    while len(first_row) < n:
        if take_low:
            first_row.append(low)
            low += 1
        else:
            first_row.append(high)
            high -= 1
        take_low = not take_low

    rows: List[List[int]] = [[(x + shift) % n for x in first_row] for shift in range(n)]
    if n % 2 == 1:
        rev_first = list(reversed(first_row))
        rows.extend([[(x + shift) % n for x in rev_first] for shift in range(n)])
    return rows


# Known small exact cyclic BIBD base blocks: (v, k) -> list of base blocks
_CYCLIC_BIBD_BASES: Dict[Tuple[int, int], List[Tuple[int, ...]]] = {
    (7, 3): [(0, 1, 3)],
    (7, 4): [(0, 1, 2, 4)],
    (11, 5): [(0, 1, 3, 4, 8)],
    (13, 4): [(0, 1, 3, 9)],
}


def generate_bibd_batches(
    n: int,
    k: int,
    num_batches: Optional[int] = None,
    seed: str = "bibd",
) -> List[List[int]]:
    """
    Generate balanced incomplete block subsets of size k from n items (0..n-1)
    with balanced marginal frequencies, near-equal pairwise co-occurrence,
    and balanced presentation positions within each batch.
    """
    if n <= 0:
        return []
    k = max(1, min(k, n))
    if k == n:
        return generate_williams_latin_square(n)
    if k == 1:
        return [[i] for i in range(n)]

    raw_blocks: List[List[int]] = []

    if num_batches is None and (n, k) in _CYCLIC_BIBD_BASES:
        for base in _CYCLIC_BIBD_BASES[(n, k)]:
            for shift in range(n):
                raw_blocks.append([(x + shift) % n for x in base])
    else:
        total_combos = math.comb(n, k)
        if num_batches is None and total_combos <= 15:
            raw_blocks = [list(c) for c in itertools.combinations(range(n), k)]
        else:
            if num_batches is None:
                # Standard lower bound for pairwise balance: ceil(n*(n-1)/(k*(k-1))), at least n
                target = max(n, math.ceil(n * (n - 1) / max(1, k * (k - 1))))
                # Round up to a multiple of n / gcd(n, k) when modest so marginal counts are exact
                step = n // math.gcd(n, k)
                target = math.ceil(target / step) * step
                target = min(target, 24)
            else:
                target = max(1, num_batches)

            rng = random.Random(int.from_bytes(hashlib.sha256(seed.encode("utf-8")).digest()[:8], "big"))
            item_counts = [0] * n
            pair_counts: Dict[Tuple[int, int], int] = {}
            seen_sets: set[Tuple[int, ...]] = set()

            for _ in range(target):
                chosen: List[int] = []
                for _pos in range(k):
                    candidates = [i for i in range(n) if i not in chosen]
                    rng.shuffle(candidates)
                    best_item = min(
                        candidates,
                        key=lambda i: (
                            item_counts[i],
                            sum(pair_counts.get((min(i, c), max(i, c)), 0) for c in chosen),
                        ),
                    )
                    chosen.append(best_item)
                key = tuple(sorted(chosen))
                # If duplicate block and other combos exist, pick the unseen combo minimizing balance score
                if key in seen_sets and len(seen_sets) < total_combos:
                    best_alt: Optional[Tuple[int, ...]] = None
                    best_score: Optional[Tuple[int, int]] = None
                    if total_combos <= 50000:
                        candidates_iter = itertools.combinations(range(n), k)
                    else:
                        candidates_iter = (
                            tuple(sorted(rng.sample(range(n), k)))
                            for _ in range(2000)
                        )
                    for alt in candidates_iter:
                        if alt in seen_sets:
                            continue
                        alt_score = (
                            sum(item_counts[i] for i in alt),
                            sum(
                                pair_counts.get((a, b), 0)
                                for a, b in itertools.combinations(alt, 2)
                            ),
                        )
                        if best_score is None or alt_score < best_score:
                            best_score = alt_score
                            best_alt = alt
                    if best_alt is None:
                        for alt in itertools.combinations(range(n), k):
                            if alt not in seen_sets:
                                best_alt = alt
                                break
                    if best_alt is not None:
                        chosen = list(best_alt)
                        key = best_alt
                seen_sets.add(key)
                raw_blocks.append(list(chosen))
                for i in chosen:
                    item_counts[i] += 1
                for a, b in itertools.combinations(sorted(chosen), 2):
                    pair_counts[(a, b)] = pair_counts.get((a, b), 0) + 1

    # Balance within-batch presentation positions across batches
    pos_counts: List[List[int]] = [[0] * k for _ in range(n)]
    ordered_blocks: List[List[int]] = []
    for b_idx, blk in enumerate(raw_blocks):
        remaining = list(blk)
        ordered: List[int] = []
        for pos in range(k):
            best = min(
                remaining,
                key=lambda item: (pos_counts[item][pos], (item + b_idx + pos) % n),
            )
            ordered.append(best)
            remaining.remove(best)
            pos_counts[best][pos] += 1
        ordered_blocks.append(ordered)

    return ordered_blocks


def generate_maxdiff_design(
    num_items: int,
    items_per_set: int,
    tasks_per_respondent: int,
    versions: int,
    seed: str = "maxdiff",
) -> List[List[List[int]]]:
    """
    Generate a balanced versioned MaxDiff design:
    returns design[version_idx][task_idx] = list of item indices (0..num_items-1).

    Balances:
      1. Per-version item frequency
      2. Global item frequency across all versions
      3. Global pairwise item co-occurrence
      4. Within-task row position frequency
    """
    if num_items < 2:
        raise ValueError("MaxDiff requires at least 2 items.")
    k = max(2, min(items_per_set, num_items))
    versions = max(1, versions)
    tasks_per_respondent = max(1, tasks_per_respondent)

    rng = random.Random(int.from_bytes(hashlib.sha256(seed.encode("utf-8")).digest()[:8], "big"))
    global_counts = [0] * num_items
    pair_counts: Dict[Tuple[int, int], int] = {}
    pos_counts: List[List[int]] = [[0] * k for _ in range(num_items)]

    design: List[List[List[int]]] = []
    for _v in range(versions):
        ver_counts = [0] * num_items
        ver_sets: set[Tuple[int, ...]] = set()
        ver_tasks: List[List[int]] = []

        for _t in range(tasks_per_respondent):
            chosen: List[int] = []
            for _slot in range(k):
                candidates = [i for i in range(num_items) if i not in chosen]
                rng.shuffle(candidates)
                best_item = min(
                    candidates,
                    key=lambda i: (
                        ver_counts[i],
                        sum(pair_counts.get((min(i, c), max(i, c)), 0) for c in chosen),
                        global_counts[i],
                    ),
                )
                chosen.append(best_item)

            # Avoid repeating an identical task set within the same version if possible
            set_key = tuple(sorted(chosen))
            if set_key in ver_sets and math.comb(num_items, k) > len(ver_sets):
                # Swap the highest-count item in chosen with best unchosen item
                unchosen = [i for i in range(num_items) if i not in chosen]
                unchosen.sort(key=lambda i: (ver_counts[i], global_counts[i]))
                for swap_out_idx in range(k - 1, -1, -1):
                    replaced = False
                    for cand in unchosen:
                        trial = list(chosen)
                        trial[swap_out_idx] = cand
                        tkey = tuple(sorted(trial))
                        if tkey not in ver_sets:
                            chosen = trial
                            set_key = tkey
                            replaced = True
                            break
                    if replaced:
                        break
            ver_sets.add(set_key)

            # Order rows to balance row positions
            remaining = list(chosen)
            ordered: List[int] = []
            for pos in range(k):
                best = min(remaining, key=lambda i: (pos_counts[i][pos], i))
                ordered.append(best)
                remaining.remove(best)
                pos_counts[best][pos] += 1

            for i in ordered:
                ver_counts[i] += 1
                global_counts[i] += 1
            for a, b in itertools.combinations(sorted(ordered), 2):
                pair_counts[(a, b)] = pair_counts.get((a, b), 0) + 1

            ver_tasks.append(ordered)
        design.append(ver_tasks)

    return design


# ---------------------------------------------------------------------------
# Macro Expansion Stage
# ---------------------------------------------------------------------------

def _expand_macros(spec: Dict[str, Any]) -> Dict[str, Any]:
    """
    Expand all high-level research design macros in spec["macros"] into standard
    blocks, questions, embedded_data declarations, scoring_categories, and flow
    subtrees. Returns a new expanded copy of the spec.
    """
    expanded = copy.deepcopy(spec)
    blocks: Dict[str, Dict[str, Any]] = expanded.setdefault("blocks", {})
    if not isinstance(blocks, dict):
        raise ValueError("Study spec 'blocks' must be a JSON/YAML object mapping block slugs to block specs.")
    _normalize_question_ids(blocks)

    embedded_data: List[Dict[str, Any]] = expanded.setdefault("embedded_data", [])
    scoring_categories: List[Dict[str, Any]] = expanded.setdefault("scoring_categories", [])
    macros: List[Dict[str, Any]] = expanded.get("macros") or []

    pre_macro_block_slugs: set[str] = set(blocks.keys())
    macro_flow_map: Dict[str, List[Dict[str, Any]]] = {}
    used_export_tags: set[str] = set()
    for blk in blocks.values():
        for q in blk.get("questions", []):
            if q.get("type") != "page_break":
                tag = q.get("export_tag") or q.get("id")
                if tag:
                    used_export_tags.add(str(tag))

    maxdiff_macro_count = sum(1 for m in macros if m.get("type") == "maxdiff")

    for macro in macros:
        mtype = macro.get("type")
        mid = macro.get("id")
        if not mid:
            raise ValueError(f"Macro of type {mtype!r} is missing required 'id'.")

        if mtype == "concept_batcher":
            macro_flow_map[mid] = _expand_concept_batcher(
                macro, blocks, embedded_data, used_export_tags
            )
        elif mtype == "maxdiff":
            macro_flow_map[mid] = _expand_maxdiff(
                macro, blocks, embedded_data, used_export_tags, multi_maxdiff=(maxdiff_macro_count > 1)
            )
        elif mtype == "ab_factorial":
            macro_flow_map[mid] = _expand_ab_factorial(
                macro, blocks, embedded_data, used_export_tags
            )
        elif mtype == "ux_scale":
            macro_flow_map[mid] = _expand_ux_scale(
                macro, blocks, scoring_categories, used_export_tags
            )
        else:
            raise ValueError(f"Unsupported macro type: {mtype!r} (id={mid!r}).")

    if len(blocks) == 0:
        raise ValueError(
            "Study spec must define at least one block (either in 'blocks' or generated by 'macros')."
        )

    macro_block_slugs: set[str] = set(blocks.keys()) - pre_macro_block_slugs

    def _replace_macro_nodes(flow_nodes: List[Dict[str, Any]], depth: int = 0) -> List[Dict[str, Any]]:
        if depth > MAX_WALK_DEPTH:
            raise ValueError(f"Survey Flow nesting depth exceeds maximum allowed ({MAX_WALK_DEPTH}).")
        out: List[Dict[str, Any]] = []
        for node in flow_nodes:
            if "macro" in node:
                mid = node["macro"]
                if mid not in macro_flow_map:
                    raise ValueError(f"Flow references unknown macro id: {mid!r}.")
                out.extend(copy.deepcopy(macro_flow_map[mid]))
            elif "branch" in node:
                n = copy.deepcopy(node)
                n["branch"]["then"] = _replace_macro_nodes(n["branch"].get("then", []), depth + 1)
                out.append(n)
            elif "randomize" in node:
                n = copy.deepcopy(node)
                n["randomize"]["children"] = _replace_macro_nodes(
                    n["randomize"].get("children", []), depth + 1
                )
                out.append(n)
            elif "group" in node:
                n = copy.deepcopy(node)
                n["group"]["children"] = _replace_macro_nodes(n["group"].get("children", []), depth + 1)
                out.append(n)
            elif "toc" in node:
                n = copy.deepcopy(node)
                n["toc"]["children"] = _replace_macro_nodes(n["toc"].get("children", []), depth + 1)
                out.append(n)
            else:
                out.append(node)
        return out

    if "flow" in expanded and expanded["flow"] is not None:
        expanded["flow"] = _replace_macro_nodes(expanded["flow"])
    else:
        # Auto-build linear flow if omitted: emit non-macro blocks only, then macro flow subtrees
        auto_flow: List[Dict[str, Any]] = [
            {"block": slug} for slug in blocks.keys() if slug not in macro_block_slugs
        ]
        for mid in macro_flow_map:
            auto_flow.extend(copy.deepcopy(macro_flow_map[mid]))
        expanded["flow"] = auto_flow

    return expanded


def _alloc_unique_tag(candidate: str, used_tags: set[str]) -> str:
    tag = _sanitize_slug(candidate)
    if tag not in used_tags:
        used_tags.add(tag)
        return tag
    i = 2
    while f"{tag}_{i}" in used_tags:
        i += 1
    final = f"{tag}_{i}"
    used_tags.add(final)
    return final


def _expand_concept_batcher(
    macro: Dict[str, Any],
    blocks: Dict[str, Dict[str, Any]],
    embedded_data: List[Dict[str, Any]],
    used_export_tags: set[str],
) -> List[Dict[str, Any]]:
    mid = macro["id"]
    mode = str(macro.get("mode", "flat_k_of_n")).lower()
    concepts: List[Dict[str, Any]] = macro.get("concepts") or []
    if not concepts:
        raise ValueError(f"concept_batcher macro {mid!r} requires at least one concept.")

    n = len(concepts)
    batch_size = int(macro.get("batch_size", n))
    batch_size = max(1, min(batch_size, n))
    even_presentation = bool(macro.get("even_presentation", True))
    batch_field = macro.get("batch_field")
    order_field = macro.get("order_field")
    include_timing = bool(macro.get("include_timing", False))
    include_stimulus_db = macro.get("include_stimulus_db", True)
    eval_template: List[Dict[str, Any]] = macro.get("evaluation_questions") or []

    if batch_field:
        _ensure_embedded_declared(embedded_data, batch_field, "nominal", "")
    if order_field:
        _ensure_embedded_declared(embedded_data, order_field, "string", "")

    # Build one reusable Standard block per concept
    concept_block_slugs: List[str] = []
    concept_ids: List[str] = []

    for c_idx, c in enumerate(concepts, start=1):
        if not isinstance(c, dict) or not c.get("id"):
            raise ValueError(
                f"concept_batcher macro {mid!r} concept at index {c_idx} is missing required 'id'."
            )
        cid = _sanitize_slug(c["id"])
        concept_ids.append(cid)
        title = str(c.get("title", cid))
        desc = str(c.get("description", ""))
        raw_image_url = c.get("image_url")
        image_url: Optional[str] = None
        if raw_image_url is not None and str(raw_image_url).strip() != "":
            image_url = validate_http_url(
                str(raw_image_url),
                field_name=f"concept_batcher[{mid!r}].concepts[{cid!r}].image_url",
            )
        blk_slug = f"{mid}_{cid}"
        while blk_slug in blocks:
            blk_slug = f"{blk_slug}_b"
        concept_block_slugs.append(blk_slug)

        replacements = {
            "concept.id": cid,
            "concept.title": title,
            "concept.description": desc,
            "concept.image_url": str(image_url or ""),
            "id": cid,
            "title": title,
            "description": desc,
            "image_url": str(image_url or ""),
        }
        # Support arbitrary extra keys on concept dict
        for k, v in c.items():
            if isinstance(v, (str, int, float)):
                replacements[f"concept.{k}"] = str(v)
                replacements.setdefault(k, str(v))

        qs: List[Dict[str, Any]] = []
        if include_timing:
            qs.append(
                {
                    "id": f"{blk_slug}_timing",
                    "export_tag": _alloc_unique_tag(f"{cid}_timing", used_export_tags),
                    "type": "timing",
                    "text": f"Timing ({title})",
                    "min_seconds": macro.get("timing_min_seconds", 0),
                    "max_seconds": macro.get("timing_max_seconds", 0),
                }
            )

        if include_stimulus_db and (title or desc or image_url):
            parts = [f"<p><strong>{html.escape(title)}</strong></p>"]
            if image_url:
                parts.append(
                    f'<p><img src="{html.escape(str(image_url))}" alt="{html.escape(title)}" style="max-width:100%;" /></p>'
                )
            if desc:
                parts.append(f"<p>{desc}</p>")
            qs.append(
                {
                    "id": f"{blk_slug}_stimulus",
                    "export_tag": _alloc_unique_tag(f"{cid}_stimulus", used_export_tags),
                    "type": "db",
                    "text": "".join(parts),
                }
            )

        # Build local id_map for template evaluation questions
        id_map: Dict[str, str] = {}
        for idx, tq in enumerate(eval_template, start=1):
            if tq.get("type") == "page_break":
                continue
            orig_id = str(tq.get("id") or f"q{idx}")
            id_map[orig_id] = f"{blk_slug}_{orig_id}"

        for idx, tq in enumerate(eval_template, start=1):
            if tq.get("type") == "page_break":
                qs.append({"type": "page_break"})
                continue
            cloned = copy.deepcopy(tq)
            cloned = _deep_substitute_templates(cloned, replacements)
            cloned = _rewrite_question_refs(cloned, id_map)
            orig_id = str(tq.get("id") or f"q{idx}")
            orig_tag = str(tq.get("export_tag") or orig_id)
            cloned["id"] = id_map[orig_id]
            cloned["export_tag"] = _alloc_unique_tag(f"{cid}_{orig_tag}", used_export_tags)
            qs.append(cloned)

        blocks[blk_slug] = {
            "title": title,
            "questions": qs,
            "randomize_questions": macro.get("randomize_questions"),
            "loop_and_merge": None,
        }

    # Build flow structure according to mode
    if mode == "flat_k_of_n":
        children = [{"block": slug} for slug in concept_block_slugs]
        return [
            {
                "randomize": {
                    "subset": batch_size,
                    "even_presentation": even_presentation,
                    "children": children,
                }
            }
        ]

    if mode == "grouped_batches":
        groups: List[Dict[str, Any]] = []
        for g_idx, start in enumerate(range(0, n, batch_size), start=1):
            chunk_indices = list(range(start, min(start + batch_size, n)))
            chunk_blocks = [{"block": concept_block_slugs[i]} for i in chunk_indices]
            chunk_cids = [concept_ids[i] for i in chunk_indices]
            g_children: List[Dict[str, Any]] = []
            ed_updates: Dict[str, Any] = {}
            if batch_field:
                ed_updates[batch_field] = f"{mid}_batch_{g_idx}"
            if order_field:
                ed_updates[order_field] = f"shuffled:{','.join(chunk_cids)}"
            if ed_updates:
                g_children.append({"set_embedded": ed_updates})
            if len(chunk_blocks) > 1:
                g_children.append(
                    {
                        "randomize": {
                            "subset": len(chunk_blocks),
                            "even_presentation": False,
                            "children": chunk_blocks,
                        }
                    }
                )
            else:
                g_children.extend(chunk_blocks)
            groups.append(
                {
                    "group": {
                        "description": f"{mid}: Batch {g_idx} ({', '.join(chunk_cids)})",
                        "children": g_children,
                    }
                }
            )
        return [
            {
                "randomize": {
                    "subset": 1,
                    "even_presentation": even_presentation,
                    "children": groups,
                }
            }
        ]

    if mode == "williams_latin_square":
        # Williams Latin Squares always order all N concepts for full carryover balance
        rows = generate_williams_latin_square(n)
        groups = []
        for r_idx, row in enumerate(rows, start=1):
            row_cids = [concept_ids[i] for i in row]
            g_children = []
            ed_updates = {}
            if batch_field:
                ed_updates[batch_field] = f"{mid}_wls_{r_idx}"
            if order_field:
                ed_updates[order_field] = ",".join(row_cids)
            if ed_updates:
                g_children.append({"set_embedded": ed_updates})
            for i in row:
                g_children.append({"block": concept_block_slugs[i]})
            groups.append(
                {
                    "group": {
                        "description": f"{mid}: Williams Row {r_idx} ({' -> '.join(row_cids)})",
                        "children": g_children,
                    }
                }
            )
        return [
            {
                "randomize": {
                    "subset": 1,
                    "even_presentation": even_presentation,
                    "children": groups,
                }
            }
        ]

    if mode == "bibd":
        num_batches = macro.get("num_batches")
        batches = generate_bibd_batches(
            n=n,
            k=batch_size,
            num_batches=int(num_batches) if num_batches is not None else None,
            seed=f"bibd:{mid}:{n}:{batch_size}",
        )
        groups = []
        for b_idx, batch in enumerate(batches, start=1):
            batch_cids = [concept_ids[i] for i in batch]
            g_children = []
            ed_updates = {}
            if batch_field:
                ed_updates[batch_field] = f"{mid}_bibd_{b_idx}"
            if order_field:
                ed_updates[order_field] = ",".join(batch_cids)
            if ed_updates:
                g_children.append({"set_embedded": ed_updates})
            for i in batch:
                g_children.append({"block": concept_block_slugs[i]})
            groups.append(
                {
                    "group": {
                        "description": f"{mid}: BIBD Batch {b_idx} ({' -> '.join(batch_cids)})",
                        "children": g_children,
                    }
                }
            )
        return [
            {
                "randomize": {
                    "subset": 1,
                    "even_presentation": even_presentation,
                    "children": groups,
                }
            }
        ]

    raise ValueError(
        f"Unknown concept_batcher mode {mode!r}. Expected one of: "
        "'flat_k_of_n', 'grouped_batches', 'williams_latin_square', 'bibd'."
    )


def _expand_maxdiff(
    macro: Dict[str, Any],
    blocks: Dict[str, Dict[str, Any]],
    embedded_data: List[Dict[str, Any]],
    used_export_tags: set[str],
    multi_maxdiff: bool = False,
) -> List[Dict[str, Any]]:
    mid = macro["id"]
    items: List[Dict[str, Any]] = macro.get("items") or []
    if len(items) < 2:
        raise ValueError(f"maxdiff macro {mid!r} requires at least 2 items.")

    items_per_set = int(macro.get("items_per_set", min(4, len(items))))
    tasks_per_respondent = int(macro.get("tasks_per_respondent", 6))
    versions = int(macro.get("versions", 4))
    best_label = str(macro.get("best_label", "Most important"))
    worst_label = str(macro.get("worst_label", "Least important"))
    prompt = str(macro.get("prompt", "Which item is most important and least important to you?"))
    version_field = str(macro.get("version_field", "maxdiff_version"))
    force_response = bool(macro.get("force_response", True))

    _ensure_embedded_declared(embedded_data, version_field, "nominal", "")

    design = generate_maxdiff_design(
        num_items=len(items),
        items_per_set=items_per_set,
        tasks_per_respondent=tasks_per_respondent,
        versions=versions,
        seed=f"maxdiff:{mid}:{len(items)}:{items_per_set}:{tasks_per_respondent}:{versions}",
    )

    version_groups: List[Dict[str, Any]] = []
    for v_idx, v_tasks in enumerate(design, start=1):
        blk_slug = f"{mid}_v{v_idx}"
        while blk_slug in blocks:
            blk_slug = f"{blk_slug}_b"

        qs: List[Dict[str, Any]] = []
        for t_idx, item_indices in enumerate(v_tasks, start=1):
            base_tag = f"{mid}_v{v_idx}_t{t_idx}" if multi_maxdiff else f"md_v{v_idx}_t{t_idx}"
            export_tag = _alloc_unique_tag(base_tag, used_export_tags)
            rows = []
            for ii in item_indices:
                it = items[ii]
                if isinstance(it, dict):
                    raw_id = it.get("id") or f"item_{ii + 1}"
                    it_id = _sanitize_slug(str(raw_id))
                    it_label = _require_item_label(
                        it, context=f"maxdiff macro {mid!r} item {ii + 1}"
                    )
                else:
                    it_id = _sanitize_slug(f"item_{ii + 1}")
                    it_label = str(it)
                rows.append(
                    {
                        "id": it_id,
                        "label": it_label,
                        "export_tag": it_id,
                        "exclusive": True,
                    }
                )
            qs.append(
                {
                    "id": f"{mid}_v{v_idx}_t{t_idx}",
                    "export_tag": export_tag,
                    "type": "matrix_maxdiff",
                    "text": f"Task {t_idx} of {tasks_per_respondent}: {prompt}",
                    "rows": rows,
                    "answers": [
                        {"id": "best", "label": best_label, "exclusive": True},
                        {"id": "worst", "label": worst_label, "exclusive": True},
                    ],
                    "required": "force" if force_response else "none",
                }
            )
            if t_idx < len(v_tasks):
                qs.append({"type": "page_break"})

        blocks[blk_slug] = {
            "title": f"MaxDiff ({mid}) - Version {v_idx}",
            "questions": qs,
            "randomize_questions": None,
            "loop_and_merge": None,
        }

        version_groups.append(
            {
                "group": {
                    "description": f"MaxDiff {mid}: Version {v_idx}",
                    "children": [
                        {"set_embedded": {version_field: f"v{v_idx}"}},
                        {"block": blk_slug},
                    ],
                }
            }
        )

    return [
        {
            "randomize": {
                "subset": 1,
                "even_presentation": True,
                "children": version_groups,
            }
        }
    ]


def _expand_ab_factorial(
    macro: Dict[str, Any],
    blocks: Dict[str, Dict[str, Any]],
    embedded_data: List[Dict[str, Any]],
    used_export_tags: set[str],
) -> List[Dict[str, Any]]:
    mid = macro["id"]
    factors: Dict[str, List[Any]] = macro.get("factors") or {}
    if not isinstance(factors, dict) or not factors:
        raise ValueError(f"ab_factorial macro {mid!r} requires a non-empty 'factors' dict.")

    factor_names = list(factors.keys())
    for fname in factor_names:
        levels = factors[fname]
        if not isinstance(levels, (list, tuple)) or len(levels) == 0:
            raise ValueError(
                f"ab_factorial macro {mid!r} factor {fname!r} must have at least one level."
            )
        _ensure_embedded_declared(embedded_data, fname, "nominal", "")

    cell_field = macro.get("cell_field")
    if cell_field:
        _ensure_embedded_declared(embedded_data, str(cell_field), "nominal", "")

    template = macro.get("cell_template") or {}
    title_tpl = str(template.get("title", "Cell " + " / ".join("{{" + f + "}}" for f in factor_names)))
    q_templates: List[Dict[str, Any]] = template.get("questions") or []

    cell_groups: List[Dict[str, Any]] = []
    for combo in itertools.product(*(factors[f] for f in factor_names)):
        replacements = {fname: str(val) for fname, val in zip(factor_names, combo)}
        cell_label = "_".join(_sanitize_slug(str(val)) for val in combo)
        blk_slug = f"{mid}_{cell_label}"
        while blk_slug in blocks:
            blk_slug = f"{blk_slug}_c"

        id_map: Dict[str, str] = {}
        for idx, tq in enumerate(q_templates, start=1):
            if tq.get("type") == "page_break":
                continue
            orig_id = str(tq.get("id") or f"q{idx}")
            id_map[orig_id] = f"{blk_slug}_{orig_id}"

        qs: List[Dict[str, Any]] = []
        for idx, tq in enumerate(q_templates, start=1):
            if tq.get("type") == "page_break":
                qs.append({"type": "page_break"})
                continue
            cloned = copy.deepcopy(tq)
            cloned = _deep_substitute_templates(cloned, replacements)
            cloned = _rewrite_question_refs(cloned, id_map)
            orig_id = str(tq.get("id") or f"q{idx}")
            orig_tag = str(tq.get("export_tag") or orig_id)
            cloned["id"] = id_map[orig_id]
            cloned["export_tag"] = _alloc_unique_tag(f"{cell_label}_{orig_tag}", used_export_tags)
            qs.append(cloned)

        cell_title = _deep_substitute_templates(title_tpl, replacements)
        blocks[blk_slug] = {
            "title": cell_title,
            "questions": qs,
            "randomize_questions": template.get("randomize_questions"),
            "loop_and_merge": None,
        }

        ed_map = dict(replacements)
        if cell_field:
            ed_map[str(cell_field)] = cell_label

        cell_groups.append(
            {
                "group": {
                    "description": cell_title,
                    "children": [
                        {"set_embedded": ed_map},
                        {"block": blk_slug},
                    ],
                }
            }
        )

    return [
        {
            "randomize": {
                "subset": 1,
                "even_presentation": bool(macro.get("even_presentation", True)),
                "children": cell_groups,
            }
        }
    ]


def _expand_ux_scale(
    macro: Dict[str, Any],
    blocks: Dict[str, Dict[str, Any]],
    scoring_categories: List[Dict[str, Any]],
    used_export_tags: set[str],
) -> List[Dict[str, Any]]:
    mid = macro["id"]
    scale = str(macro.get("scale", "SUS")).upper().replace("-", "_")
    product = str(macro.get("product_name", "this product"))
    scoring_cat = macro.get("scoring_category")
    required = macro.get("required", "force")

    blk_slug = mid
    if blk_slug in blocks:
        blk_slug = f"{mid}_scale"
        suffix_i = 2
        while blk_slug in blocks:
            blk_slug = f"{mid}_scale_{suffix_i}"
            suffix_i += 1

    qs: List[Dict[str, Any]] = []

    if scale == "SUS":
        if scoring_cat:
            _ensure_scoring_category(
                scoring_categories,
                cat_id=str(scoring_cat),
                name=str(macro.get("scoring_name") or "SUS_Raw_Score"),
                description=f"System Usability Scale (0-40 raw; multiply by 2.5 for 0-100) for {product}",
            )
        for idx, (stmt_tpl, is_reverse) in enumerate(SUS_ITEMS, start=1):
            choices: List[Dict[str, Any]] = []
            for pt_idx, (c_slug, c_label) in enumerate(SUS_SCALE_LABELS):
                points = (4 - pt_idx) if is_reverse else pt_idx
                choice_def: Dict[str, Any] = {
                    "id": c_slug,
                    "label": c_label,
                    "recode": points,
                }
                if scoring_cat:
                    choice_def["score"] = {str(scoring_cat): points}
                choices.append(choice_def)
            qs.append(
                {
                    "id": f"{mid}_sus_{idx:02d}",
                    "export_tag": _alloc_unique_tag(f"sus_{idx:02d}", used_export_tags),
                    "type": "mc_single_horizontal",
                    "text": stmt_tpl.format(product=product),
                    "choices": choices,
                    "required": required,
                }
            )
        title = f"System Usability Scale (SUS) - {product}"

    elif scale == "UMUX_LITE":
        if scoring_cat:
            _ensure_scoring_category(
                scoring_categories,
                cat_id=str(scoring_cat),
                name=str(macro.get("scoring_name") or "UMUX_Lite_Raw"),
                description=f"UMUX-Lite (0-12 raw sum across 2 items) for {product}",
            )
        items = [
            ("capabilities", f"{product}'s capabilities meet my requirements."),
            ("ease", f"{product} is easy to use."),
        ]
        for slug, text in items:
            choices = []
            for pt_idx, (c_slug, c_label) in enumerate(UMUX_SCALE_LABELS):
                choice_def = {"id": c_slug, "label": c_label, "recode": pt_idx + 1}
                if scoring_cat:
                    choice_def["score"] = {str(scoring_cat): pt_idx}
                choices.append(choice_def)
            qs.append(
                {
                    "id": f"{mid}_umux_{slug}",
                    "export_tag": _alloc_unique_tag(f"umux_{slug}", used_export_tags),
                    "type": "mc_single_horizontal",
                    "text": text,
                    "choices": choices,
                    "required": required,
                }
            )
        title = f"UMUX-Lite - {product}"

    elif scale == "CSAT":
        csat_choices = [
            {"id": "very_dissatisfied", "label": "Very dissatisfied", "recode": 1},
            {"id": "somewhat_dissatisfied", "label": "Somewhat dissatisfied", "recode": 2},
            {"id": "neutral", "label": "Neither satisfied nor dissatisfied", "recode": 3},
            {"id": "somewhat_satisfied", "label": "Somewhat satisfied", "recode": 4},
            {"id": "very_satisfied", "label": "Very satisfied", "recode": 5},
        ]
        if scoring_cat:
            _ensure_scoring_category(
                scoring_categories,
                cat_id=str(scoring_cat),
                name=str(macro.get("scoring_name") or "CSAT_Score"),
                description=f"Customer Satisfaction (1-5) for {product}",
            )
            for c in csat_choices:
                c["score"] = {str(scoring_cat): c["recode"]}
        qs.append(
            {
                "id": f"{mid}_csat",
                "export_tag": _alloc_unique_tag("csat_overall", used_export_tags),
                "type": "mc_single_horizontal",
                "text": f"Overall, how satisfied are you with {product}?",
                "choices": csat_choices,
                "required": required,
            }
        )
        title = f"Customer Satisfaction (CSAT) - {product}"

    elif scale == "NPS":
        qs.append(
            {
                "id": f"{mid}_nps",
                "export_tag": _alloc_unique_tag("nps_recommend", used_export_tags),
                "type": "nps",
                "text": f"How likely are you to recommend {product} to a friend or colleague?",
                "low_label": str(macro.get("low_label", "Not at all likely")),
                "high_label": str(macro.get("high_label", "Extremely likely")),
                "required": required,
            }
        )
        title = f"Net Promoter Score (NPS) - {product}"

    elif scale == "HEART":
        if scoring_cat:
            _ensure_scoring_category(
                scoring_categories,
                cat_id=str(scoring_cat),
                name=str(macro.get("scoring_name") or "HEART_Score"),
                description=f"HEART UX Metrics (5 dimensions, 1-5 points each) for {product}",
            )
        heart_specs: List[Tuple[str, str, List[Tuple[str, str]]]] = [
            (
                "happiness",
                f"Overall, how satisfied are you with your experience using {product}?",
                [
                    ("1", "Very dissatisfied"),
                    ("2", "Somewhat dissatisfied"),
                    ("3", "Neither satisfied nor dissatisfied"),
                    ("4", "Somewhat satisfied"),
                    ("5", "Very satisfied"),
                ],
            ),
            (
                "engagement",
                f"How frequently do you actively use {product}?",
                [
                    ("1", "Less than once a month"),
                    ("2", "Once or twice a month"),
                    ("3", "Weekly"),
                    ("4", "Several times a week"),
                    ("5", "Daily"),
                ],
            ),
            (
                "adoption",
                f"How extensively have you adopted {product}'s core features in your workflow?",
                [
                    ("1", "Not at all — just trying it"),
                    ("2", "Slightly — using 1–2 basic features"),
                    ("3", "Moderately — using several features"),
                    ("4", "Very extensively — using most core features"),
                    ("5", "Completely — integrated across my workflow"),
                ],
            ),
            (
                "retention",
                f"How likely are you to continue using {product} over the next 3 months?",
                [
                    ("1", "Not at all likely"),
                    ("2", "Slightly likely"),
                    ("3", "Moderately likely"),
                    ("4", "Very likely"),
                    ("5", "Extremely likely"),
                ],
            ),
            (
                "task_success",
                f"How easy or difficult was it to accomplish your primary goal in {product}?",
                [
                    ("1", "Very difficult"),
                    ("2", "Somewhat difficult"),
                    ("3", "Neither easy nor difficult"),
                    ("4", "Somewhat easy"),
                    ("5", "Very easy"),
                ],
            ),
        ]
        for dim_slug, dim_text, dim_choices in heart_specs:
            choices = []
            for pt_idx, (c_slug, c_label) in enumerate(dim_choices, start=1):
                c_def: Dict[str, Any] = {"id": c_slug, "label": c_label, "recode": pt_idx}
                if scoring_cat:
                    c_def["score"] = {str(scoring_cat): pt_idx}
                choices.append(c_def)
            qs.append(
                {
                    "id": f"{mid}_heart_{dim_slug}",
                    "export_tag": _alloc_unique_tag(f"heart_{dim_slug}", used_export_tags),
                    "type": "mc_single_horizontal",
                    "text": dim_text,
                    "choices": choices,
                    "required": required,
                }
            )
        title = f"HEART UX Metrics - {product}"

    else:
        raise ValueError(
            f"Unsupported ux_scale {scale!r}. Expected one of: SUS, UMUX_LITE, CSAT, NPS, HEART."
        )

    blocks[blk_slug] = {
        "title": title,
        "questions": qs,
        "randomize_questions": None,
        "loop_and_merge": None,
    }
    return [{"block": blk_slug}]


# ---------------------------------------------------------------------------
# Compiler Context & Lowering Engine
# ---------------------------------------------------------------------------

class _FlowAllocator:
    def __init__(self) -> None:
        self.counter = 1  # FL_1 is reserved for Root

    def next_id(self) -> str:
        self.counter += 1
        return f"FL_{self.counter}"


class _CompilerContext:
    def __init__(self, spec: Dict[str, Any], layout: str) -> None:
        self.spec = spec
        self.layout = layout
        self.survey_cfg: Dict[str, Any] = spec.get("survey") or {}
        self.title: str = str(self.survey_cfg.get("title") or "Untitled Qualtrics Study")
        self.primary_lang: str = str(self.survey_cfg.get("language") or "EN").upper()

        self.used_ids: set[str] = set()
        self.survey_id = _deterministic_id("SV", f"survey:{self.title}", self.used_ids)
        self.owner_id = _deterministic_id("UR", f"owner:{self.title}", self.used_ids)
        self.response_set_id = _deterministic_id("RS", f"rs:{self.title}", self.used_ids)

        # Symbol tables populated in Pass 1
        self.block_ids: Dict[str, str] = {}            # block_slug -> BL_...
        self.block_is_default: Dict[str, bool] = {}    # block_slug -> True for first block
        self.trash_block_id = _deterministic_id("BL", f"trash:{self.title}", self.used_ids)

        self.q_ids: Dict[str, str] = {}                # q_slug -> QIDn
        self.q_desc: Dict[str, str] = {}               # q_slug -> short plain desc
        self.q_type: Dict[str, str] = {}               # q_slug -> spec question type
        self.q_choice_ids: Dict[str, Dict[str, str]] = {}      # q_slug -> {choice_slug: "1"}
        self.q_choice_labels: Dict[str, Dict[str, str]] = {}   # q_slug -> {"1": label}
        self.q_answer_ids: Dict[str, Dict[str, str]] = {}      # q_slug -> {ans_slug: "1"}
        self.q_answer_labels: Dict[str, Dict[str, str]] = {}   # q_slug -> {"1": label}
        self.q_row_answer_ids: Dict[str, Dict[str, Dict[str, str]]] = {}     # q_slug -> row_num -> {ans_slug: "1"}
        self.q_row_answer_labels: Dict[str, Dict[str, Dict[str, str]]] = {}  # q_slug -> row_num -> {"1": label}

        self.score_cat_ids: Dict[str, str] = {}        # cat_slug -> SC_...
        self.embedded_var_types: Dict[str, str] = {}   # field_name -> Qualtrics VariableType

        self.languages: List[str] = [self.primary_lang]
        self.screenout_flow_ids: List[str] = []
        self.flow_alloc = _FlowAllocator()
        self.max_qid_num: int = 0

    def register_language(self, lang: str) -> None:
        code = str(lang).upper()
        if code and code not in self.languages:
            self.languages.append(code)

    # ---- Pass 1: Pre-allocate all IDs and symbol tables ----

    def index_symbols(self) -> None:
        for lang in self.survey_cfg.get("languages") or []:
            self.register_language(lang)

        # Scoring categories
        for cat in self.spec.get("scoring_categories") or []:
            cid = str(cat["id"])
            if cid not in self.score_cat_ids:
                self.score_cat_ids[cid] = _deterministic_id("SC", f"sc:{self.title}:{cid}", self.used_ids)

        # Embedded data variable types
        for ed in self.spec.get("embedded_data") or []:
            if not isinstance(ed, dict) or not ed.get("name"):
                raise ValueError(f"embedded_data entry is missing required 'name': {ed!r}.")
            fname = str(ed["name"])
            raw_type_val = ed.get("type")
            raw_type = "string" if raw_type_val is None else str(raw_type_val).lower()
            if raw_type not in EMBEDDED_VAR_TYPE_MAP:
                valid = ", ".join(sorted(EMBEDDED_VAR_TYPE_MAP.keys()))
                raise ValueError(
                    f"Unsupported embedded_data type {raw_type_val!r} for field {fname!r}. "
                    f"Expected one of: {valid}."
                )
            self.embedded_var_types[fname] = EMBEDDED_VAR_TYPE_MAP[raw_type]

        # Determine block order (prefer order in spec["blocks"])
        blocks: Dict[str, Dict[str, Any]] = self.spec.get("blocks") or {}
        if not isinstance(blocks, dict) or len(blocks) == 0:
            raise ValueError(
                "Study spec must define at least one block (either in 'blocks' or generated by 'macros')."
            )
        _normalize_question_ids(blocks)

        qid_counter = 0

        for idx, (blk_slug, blk) in enumerate(blocks.items()):
            self.block_ids[blk_slug] = _deterministic_id("BL", f"bl:{self.title}:{blk_slug}", self.used_ids)
            self.block_is_default[blk_slug] = (idx == 0)

            for q in blk.get("questions") or []:
                if q.get("type") == "page_break":
                    continue
                qid_counter += 1
                qid = f"QID{qid_counter}"
                q_slug = str(q["id"])
                if q_slug in self.q_ids:
                    raise ValueError(f"Duplicate question id {q_slug!r} in block {blk_slug!r}.")

                self.q_ids[q_slug] = qid
                self.q_type[q_slug] = str(q.get("type", "mc_single"))
                self.q_desc[q_slug] = _truncate_description(str(q.get("text", "")), fallback=q_slug)

                # Translations register languages
                for lang_code in (q.get("translations") or {}).keys():
                    self.register_language(lang_code)

                # Index choices / rows / fields / items
                self._index_question_choices_and_answers(q_slug, q)

        self.max_qid_num = qid_counter

    def _index_question_choices_and_answers(self, q_slug: str, q: Dict[str, Any]) -> None:
        qtype = str(q.get("type", "mc_single"))
        c_map: Dict[str, str] = {}
        c_labels: Dict[str, str] = {}
        a_map: Dict[str, str] = {}
        a_labels: Dict[str, str] = {}

        if qtype == "nps":
            for i in range(11):
                s = str(i)
                c_map[s] = s
                c_labels[s] = s
        elif qtype == "te_form":
            for i, f in enumerate(q.get("fields") or q.get("choices") or [], start=1):
                num = str(i)
                if isinstance(f, dict):
                    f_slug = str(f.get("id", num))
                    label = _require_item_label(f, context=f"Question {q_slug!r} field {i}")
                else:
                    f_slug = str(i)
                    label = str(f)
                c_map[f_slug] = num
                c_map[num] = num
                c_labels[num] = label
        elif qtype == "pgr":
            for i, it in enumerate(q.get("items") or q.get("choices") or [], start=1):
                num = str(i)
                if isinstance(it, dict):
                    it_slug = str(it.get("id", num))
                    label = _require_item_label(it, context=f"Question {q_slug!r} item {i}")
                else:
                    it_slug = str(i)
                    label = str(it)
                c_map[it_slug] = num
                c_map[num] = num
                c_labels[num] = label
        elif qtype in ("slider", "slider_bars", "star_rating"):
            for i, c in enumerate(q.get("rows") or q.get("choices") or [], start=1):
                num = str(i)
                if isinstance(c, dict):
                    c_slug = str(c.get("id", num))
                    label = _require_item_label(c, context=f"Question {q_slug!r} row/choice {i}")
                else:
                    c_slug = str(i)
                    label = str(c)
                c_map[c_slug] = num
                c_map[num] = num
                c_labels[num] = label
        elif qtype.startswith("matrix_") or qtype == "side_by_side":
            rows = q.get("rows") or q.get("choices") or []
            for i, r in enumerate(rows, start=1):
                num = str(i)
                if isinstance(r, dict):
                    r_slug = str(r.get("id", num))
                    if qtype == "matrix_bipolar":
                        label = f"{r.get('left', '')}:{r.get('right', '')}"
                    else:
                        label = _require_item_label(r, context=f"Question {q_slug!r} row {i}")
                else:
                    r_slug = str(i)
                    label = str(r)
                c_map[r_slug] = num
                c_map[num] = num
                c_labels[num] = label

            if qtype == "matrix_profile":
                row_a_ids: Dict[str, Dict[str, str]] = {}
                row_a_labels: Dict[str, Dict[str, str]] = {}
                for r_idx, r in enumerate(rows, start=1):
                    r_num = str(r_idx)
                    r_slug = str(r.get("id", r_num)) if isinstance(r, dict) else r_num
                    row_ans = (r.get("answers") if isinstance(r, dict) else None) or q.get("answers") or []
                    ra_map: Dict[str, str] = {}
                    ra_labels: Dict[str, str] = {}
                    for j, a in enumerate(row_ans, start=1):
                        anum = str(j)
                        if isinstance(a, dict):
                            a_slug = str(a.get("id", anum))
                            albl = _require_item_label(
                                a, context=f"Question {q_slug!r} row {r_idx} answer {j}"
                            )
                        else:
                            a_slug = anum
                            albl = str(a)
                        ra_map[a_slug] = anum
                        ra_map[anum] = anum
                        ra_labels[anum] = albl
                        a_map.setdefault(a_slug, anum)
                        a_map.setdefault(anum, anum)
                        a_labels.setdefault(anum, albl)
                        a_map[f"{r_slug}:{a_slug}"] = anum
                        a_map[f"{r_num}:{a_slug}"] = anum
                    row_a_ids[r_num] = ra_map
                    row_a_labels[r_num] = ra_labels
                self.q_row_answer_ids[q_slug] = row_a_ids
                self.q_row_answer_labels[q_slug] = row_a_labels
            else:
                answers = q.get("answers") or []
                if qtype == "matrix_bipolar" and not answers:
                    n_pts = int(q.get("scale_points", 5))
                    answers = [{"id": str(i), "label": str(i)} for i in range(1, n_pts + 1)]
                for i, a in enumerate(answers, start=1):
                    num = str(i)
                    if isinstance(a, dict):
                        a_slug = str(a.get("id", num))
                        label = _require_item_label(a, context=f"Question {q_slug!r} answer {i}")
                    else:
                        a_slug = str(i)
                        label = str(a)
                    a_map[a_slug] = num
                    a_map[num] = num
                    a_labels[num] = label
        else:
            for i, c in enumerate(q.get("choices") or [], start=1):
                num = str(i)
                if isinstance(c, dict):
                    c_slug = str(c.get("id", num))
                    label = _require_item_label(c, context=f"Question {q_slug!r} choice {i}")
                else:
                    c_slug = str(i)
                    label = str(c)
                c_map[c_slug] = num
                c_map[num] = num
                c_labels[num] = label

        self.q_choice_ids[q_slug] = c_map
        self.q_choice_labels[q_slug] = c_labels
        self.q_answer_ids[q_slug] = a_map
        self.q_answer_labels[q_slug] = a_labels

    # ---- Pipe & Math Resolution ----

    def resolve_qid(self, q_ref: str) -> str:
        if q_ref in self.q_ids:
            return self.q_ids[q_ref]
        if re.fullmatch(r"QID\d+", q_ref):
            return q_ref
        raise ValueError(f"Unknown question reference: {q_ref!r}.")

    def resolve_choice_id(self, q_ref: str, choice_ref: Any) -> Tuple[str, str]:
        c_str = str(choice_ref)
        c_map = self.q_choice_ids.get(q_ref, {})
        c_labels = self.q_choice_labels.get(q_ref, {})
        if c_str in c_map:
            num = c_map[c_str]
            return num, c_labels.get(num, c_str)
        if c_str.isdigit():
            return c_str, c_labels.get(c_str, c_str)
        raise ValueError(f"Unknown choice {choice_ref!r} on question {q_ref!r}.")

    def resolve_answer_id(
        self, q_ref: str, ans_ref: Any, row_num: Optional[str] = None
    ) -> Tuple[str, str]:
        a_str = str(ans_ref)
        if row_num is not None:
            row_map = self.q_row_answer_ids.get(q_ref, {}).get(row_num, {})
            row_labels = self.q_row_answer_labels.get(q_ref, {}).get(row_num, {})
            if a_str in row_map:
                num = row_map[a_str]
                return num, row_labels.get(num, a_str)
        a_map = self.q_answer_ids.get(q_ref, {})
        a_labels = self.q_answer_labels.get(q_ref, {})
        if a_str in a_map:
            num = a_map[a_str]
            return num, a_labels.get(num, a_str)
        if a_str.isdigit():
            return a_str, a_labels.get(a_str, a_str)
        raise ValueError(f"Unknown answer/column {ans_ref!r} on question {q_ref!r}.")

    def _resolve_bare_pipe(self, kind: str, body: str) -> str:
        """Convert symbolic pipe body into bare Qualtrics pipe (without ${...})."""
        if kind == "ed":
            return f"e://Field/{body}"
        if kind == "lm":
            if body == "current":
                return "lm://CurrentLoopNumber"
            if body == "total":
                return "lm://TotalLoops"
            return f"lm://Field/{body}"
        if kind == "score":
            parts = body.split(":")
            cat_slug = parts[0]
            sc_id = self.score_cat_ids.get(cat_slug, cat_slug)
            suffix = "Items" if (len(parts) > 1 and parts[1].lower() == "items") else "Score"
            return f"gr://{sc_id}/{suffix}"
        if kind == "q":
            parts = body.split(":")
            q_slug = parts[0]
            qid = self.resolve_qid(q_slug)
            prop = parts[1] if len(parts) > 1 else "selected"
            if prop == "selected":
                return f"q://{qid}/ChoiceGroup/SelectedChoices"
            if prop == "selected_text":
                return f"q://{qid}/ChoiceGroup/SelectedChoicesTextEntry"
            if prop == "unselected":
                return f"q://{qid}/ChoiceGroup/UnselectedChoices"
            if prop == "displayed":
                return f"q://{qid}/ChoiceGroup/DisplayedChoices"
            if prop == "recode":
                return f"q://{qid}/SelectedChoicesRecode"
            if prop == "text":
                if len(parts) > 2:
                    c_num, _ = self.resolve_choice_id(q_slug, parts[2])
                    return f"q://{qid}/ChoiceTextEntryValue/{c_num}"
                return f"q://{qid}/ChoiceTextEntryValue"
            if prop == "count":
                return f"q://{qid}/SelectedChoicesCount"
            if prop == "numeric" and len(parts) > 2:
                c_num, _ = self.resolve_choice_id(q_slug, parts[2])
                return f"q://{qid}/ChoiceNumericEntryValue/{c_num}"
            if prop == "row_answer" and len(parts) > 2:
                r_num, _ = self.resolve_choice_id(q_slug, parts[2])
                return f"q://{qid}/ChoiceGroup/SelectedAnswers/{r_num}"
            raise ValueError(f"Unsupported question pipe property {prop!r} in q:{body}.")
        raise ValueError(f"Unsupported symbolic pipe kind: {kind!r}.")

    def resolve_pipes(self, text: str) -> str:
        """Resolve all symbolic ${q:...}, ${ed:...}, ${lm:...}, ${score:...} pipes."""
        if not text or "${" not in text:
            return text

        def _repl(match: re.Match[str]) -> str:
            bare = self._resolve_bare_pipe(match.group(1), match.group(2))
            return "${" + bare + "}"

        return SYMBOLIC_PIPE_RE.sub(_repl, text)

    def resolve_math(self, expr: str) -> str:
        """
        Convert a math expression into a properly space-tokenized Qualtrics
        $e{ ... } string, stripping outer ${...} from all nested pipes.
        Example:
            "q:q_role:recode * 10" -> "$e{ q://QID2/SelectedChoicesRecode * 10 }"
        """
        s = expr.strip()
        if s.startswith("$e{") and s.endswith("}"):
            s = s[3:-1].strip()

        # First replace any ${kind:body} wrapped symbolic pipes -> bare pipe
        s = SYMBOLIC_PIPE_RE.sub(lambda m: self._resolve_bare_pipe(m.group(1), m.group(2)), s)
        # Strip ${...} around raw Qualtrics pipes inside math
        s = re.sub(r"\$\{([a-zA-Z]+://[^}]+)\}", r"\1", s)
        # Replace bare symbolic tokens like q:q_role:recode, ed:foo, score:sus, lm:1
        s = re.sub(
            r"\b(q|ed|lm|score):([A-Za-z0-9_]+(?::[A-Za-z0-9_]+)*)",
            lambda m: self._resolve_bare_pipe(m.group(1), m.group(2)),
            s,
        )

        # Tokenize carefully so URLs/pipes (q://QID1/...) stay intact while
        # operators and delimiters get exact single ASCII spaces.
        token_re = re.compile(
            r"""
            [a-zA-Z]+://[^\s(),+\-*^]+   | # Qualtrics pipe (contains slashes, keep whole)
            [A-Za-z_][A-Za-z0-9_]*\(     | # Function call like round(
            \d+(?:\.\d+)?                | # Numeric literal
            [+\-*/^(),]                  | # Operator or delimiter
            [A-Za-z_][A-Za-z0-9_]*         # Bare identifier
            """,
            re.VERBOSE,
        )
        tokens = token_re.findall(s)
        if not tokens:
            return "$e{ 0 }"
        return "$e{ " + " ".join(tokens) + " }"

    # ---- Logic AST Compiler ----

    def compile_logic(
        self,
        ast: Dict[str, Any],
        *,
        include_in_page: bool = False,
        in_page_value: bool = False,
        depth: int = 0,
    ) -> Dict[str, Any]:
        """Compile a LogicAST into a Qualtrics BooleanExpression dict."""
        if depth > MAX_WALK_DEPTH:
            raise ValueError(f"Logic AST nesting depth exceeds maximum allowed ({MAX_WALK_DEPTH}).")
        if not isinstance(ast, dict):
            raise ValueError(f"Logic AST must be a dict, got {type(ast).__name__}.")

        if "sets" in ast:
            sets = ast["sets"]
            if not isinstance(sets, list) or not sets:
                raise ValueError("Logic 'sets' must be a non-empty list.")
        else:
            sets = [ast]

        expr_tree: Dict[str, Any] = {}
        for s_idx, cond_set in enumerate(sets):
            if not isinstance(cond_set, dict):
                raise ValueError(f"Logic condition set at index {s_idx} must be a dict.")
            if s_idx == 0:
                set_type = "If"
            else:
                join = str(cond_set.get("join", "or")).lower()
                set_type = "AndIf" if join == "and" else "ElseIf"

            if "all" in cond_set:
                leaves = cond_set["all"]
                conj = "And"
            elif "any" in cond_set:
                leaves = cond_set["any"]
                conj = "Or"
            else:
                leaves = [cond_set]
                conj = "And"

            if not leaves:
                raise ValueError("Logic condition set cannot be empty.")

            set_obj: Dict[str, Any] = {}
            for l_idx, leaf in enumerate(leaves):
                leaf_conj = None if l_idx == 0 else conj
                set_obj[str(l_idx)] = self._compile_leaf(leaf, conjunction=leaf_conj, depth=depth + 1)
            set_obj["Type"] = set_type
            expr_tree[str(s_idx)] = set_obj

        expr_tree["Type"] = "BooleanExpression"
        if include_in_page:
            expr_tree["inPage"] = bool(in_page_value)
        return expr_tree

    def _compile_leaf(
        self, leaf: Dict[str, Any], conjunction: Optional[str], depth: int = 0
    ) -> Dict[str, Any]:
        if depth > MAX_WALK_DEPTH:
            raise ValueError(f"Logic AST nesting depth exceeds maximum allowed ({MAX_WALK_DEPTH}).")
        if not isinstance(leaf, dict):
            raise ValueError(f"Logic leaf must be a dict, got {type(leaf).__name__}.")
        conj_word = conjunction if conjunction else "If"
        raw_op = str(leaf.get("op", "selected")).lower()
        op = OPERATOR_MAP.get(raw_op)
        if not op:
            raise ValueError(f"Unsupported logic operator: {raw_op!r}.")
        op_label = OPERATOR_LABELS.get(op, op)

        # 1. Embedded Data condition
        if "ed" in leaf:
            field_name = str(leaf["ed"])
            exp: Dict[str, Any] = {
                "LogicType": "EmbeddedField",
                "LeftOperand": field_name,
                "Operator": op,
                "_HiddenExpression": False,
                "Type": "Expression",
            }
            right_desc = ""
            if "value" in leaf and leaf["value"] is not None and op not in ("Empty", "NotEmpty"):
                val_str = self.resolve_pipes(str(leaf["value"]))
                exp["RightOperand"] = val_str
                right_desc = f' <span class="RightOpDesc"> {html.escape(val_str)} </span>'
            exp["Description"] = (
                f'<span class="ConjDesc">{conj_word}</span> '
                f'<span class="LeftOpDesc">{html.escape(field_name)}</span> '
                f'<span class="OpDesc">{op_label}</span>{right_desc}'
            )
            if conjunction:
                exp["Conjuction"] = conjunction  # Mandatory Qualtrics typo!
            return exp

        # 2. DeviceType condition
        if "device" in leaf:
            dev = str(leaf["device"]).lower()
            exp = {
                "LogicType": "DeviceType",
                "LeftOperand": dev,
                "Operator": op,
                "Type": "Expression",
                "Description": (
                    f'<span class="ConjDesc">{conj_word}</span> '
                    f'<span class="LeftOpDesc">Device Type</span> '
                    f'<span class="OpDesc">{op_label}</span> '
                    f'<span class="RightOpDesc"> {html.escape(dev)} </span>'
                ),
            }
            if conjunction:
                exp["Conjuction"] = conjunction
            return exp

        # 3. Quota condition
        if "quota" in leaf:
            q_id = str(leaf["quota"])
            q_name = str(leaf.get("quota_name", q_id))
            suffix = "QuotaNotMet" if op == "QuotaNotMet" else "QuotaMet"
            exp = {
                "LogicType": "Quota",
                "QuotaID": q_id,
                "QuotaName": q_name,
                "QuotaType": str(leaf.get("quota_type", "Simple")),
                "LeftOperand": f"qo://{q_id}/{suffix}",
                "Operator": op,
                "Type": "Expression",
                "Description": (
                    f'<span class="ConjDesc">{conj_word}</span> '
                    f'<span class="LeftOpDesc">{html.escape(q_name)}</span> '
                    f'<span class="OpDesc">{op_label}</span>'
                ),
            }
            if conjunction:
                exp["Conjuction"] = conjunction
            return exp

        # 4. Question condition
        if "q" in leaf:
            q_slug = str(leaf["q"])
            qid = self.resolve_qid(q_slug)
            q_desc = self.q_desc.get(q_slug, qid)
            locator, left_label = self._build_question_locator(q_slug, qid, leaf)

            exp = {
                "LogicType": "Question",
                "QuestionID": qid,
                "QuestionIsInLoop": "yes" if leaf.get("in_loop") else "no",
                "ChoiceLocator": locator,
                "Operator": op,
                "QuestionIDFromLocator": qid,
                "LeftOperand": locator,
                "Type": "Expression",
            }
            right_desc = ""
            if "value" in leaf and leaf["value"] is not None and op not in (
                "Selected",
                "NotSelected",
                "Displayed",
                "NotDisplayed",
                "Empty",
                "NotEmpty",
            ):
                val_str = self.resolve_pipes(str(leaf["value"]))
                exp["RightOperand"] = val_str
                right_desc = f' <span class="RightOpDesc"> {html.escape(val_str)} </span>'

            exp["Description"] = (
                f'<span class="ConjDesc">{conj_word}</span> '
                f'<span class="QuestionDesc">{html.escape(q_desc)}</span> '
                f'<span class="LeftOpDesc">{html.escape(left_label)}</span> '
                f'<span class="OpDesc">{op_label}</span>{right_desc}'
            )
            if conjunction:
                exp["Conjuction"] = conjunction  # Mandatory Qualtrics typo!
            return exp

        raise ValueError(f"Unrecognized logic leaf condition: {leaf!r}.")

    def _build_question_locator(
        self, q_slug: str, qid: str, leaf: Dict[str, Any]
    ) -> Tuple[str, str]:
        if "field" in leaf:
            field = str(leaf["field"]).lower()
            if field == "text":
                return f"q://{qid}/ChoiceTextEntryValue", "Text Response"
            if field == "choice_text":
                c_num, c_label = self.resolve_choice_id(q_slug, leaf["choice"])
                return f"q://{qid}/ChoiceTextEntryValue/{c_num}", f"{c_label} (Text)"
            if field == "count":
                return f"q://{qid}/SelectedChoicesCount", "Selected Count"
            raise ValueError(f"Unsupported question logic field: {field!r}.")

        if "row" in leaf and "col" in leaf:
            r_num, r_label = self.resolve_choice_id(q_slug, leaf["row"])
            a_num, a_label = self.resolve_answer_id(q_slug, leaf["col"], row_num=r_num)
            return f"q://{qid}/SelectableChoice/{r_num}/{a_num}", f"{r_label} - {a_label}"

        if "choice" in leaf:
            c_num, c_label = self.resolve_choice_id(q_slug, leaf["choice"])
            return f"q://{qid}/SelectableChoice/{c_num}", c_label

        raise ValueError(f"Question logic leaf requires 'choice', 'row'+'col', or 'field': {leaf!r}.")

    # ---- Question (SQ) Lowering ----

    def compile_all_questions(self) -> List[Dict[str, Any]]:
        sq_elements: List[Dict[str, Any]] = []
        blocks: Dict[str, Dict[str, Any]] = self.spec.get("blocks") or {}
        for blk in blocks.values():
            for q in blk.get("questions") or []:
                if q.get("type") == "page_break":
                    continue
                sq_elements.append(self._compile_question(q))
        return sq_elements

    def _compile_validation(self, q: Dict[str, Any]) -> Dict[str, Any]:
        qtype = str(q.get("type", "mc_single"))
        if qtype == "db":
            return {"Settings": {"Type": "None"}}

        req = q.get("required", "none")
        if req is True or str(req).lower() == "force":
            force_resp, force_type = "ON", "ON"
        elif str(req).lower() == "request":
            force_resp, force_type = "RequestResponse", "RequestResponse"
        else:
            force_resp, force_type = "OFF", "ON"

        settings: Dict[str, Any] = {
            "ForceResponse": force_resp,
            "ForceResponseType": force_type,
            "Type": "None",
        }

        val = q.get("validation")
        if not val and qtype == "constant_sum" and q.get("total") is not None:
            val = {"type": "total", "total": q["total"]}

        if isinstance(val, dict):
            vtype = str(val.get("type", "none")).lower()
            if vtype == "number":
                settings["Type"] = "ContentType"
                settings["ContentType"] = "ValidNumber"
                settings["ValidDateType"] = "DateWithFormat"
                settings["ValidPhoneType"] = "ValidUSPhone"
                settings["ValidZipType"] = "ValidUSZip"
                settings["ValidNumber"] = {
                    "Min": "" if val.get("min") is None else str(val["min"]),
                    "Max": "" if val.get("max") is None else str(val["max"]),
                    "NumDecimals": "" if val.get("decimals") is None else str(val["decimals"]),
                }
            elif vtype == "email":
                settings["Type"] = "ContentType"
                settings["ContentType"] = "ValidEmail"
                settings["ValidDateType"] = "DateWithFormat"
                settings["ValidPhoneType"] = "ValidUSPhone"
                settings["ValidZipType"] = "ValidUSZip"
                settings["ValidNumber"] = {"Min": "", "Max": "", "NumDecimals": ""}
            elif vtype == "min_chars":
                settings["Type"] = "MinChar"
                settings["MinChars"] = str(val.get("min", 1))
            elif vtype == "choice_range":
                settings["Type"] = "ChoiceRange"
                if val.get("min") is not None:
                    settings["MinChoices"] = str(val["min"])
                if val.get("max") is not None:
                    settings["MaxChoices"] = str(val["max"])
            elif vtype == "total":
                settings["Type"] = "ChoicesTotal"
                settings["ChoiceTotal"] = str(val.get("total", 100))
                settings["EnforceRange"] = "ON"
            elif vtype == "custom":
                settings["Type"] = "CustomValidation"
                settings["CustomValidation"] = {
                    "Logic": self.compile_logic(val["logic"], include_in_page=False),
                    "Message": {
                        "description": str(val.get("message") or "Please answer this question."),
                        "libraryID": None,
                        "messageID": None,
                        "subMessageID": "VE_FORCE_RESPONSE",
                    },
                }
            elif vtype != "none":
                raise ValueError(f"Unsupported validation type: {vtype!r}.")

        if qtype == "matrix_cs" and "EnforceRange" not in settings:
            settings["EnforceRange"] = "OFF"

        return {"Settings": settings}

    def _compile_choice_randomization(
        self, q_slug: str, rc: Any, all_choice_ids: List[str]
    ) -> Optional[Dict[str, Any]]:
        if not rc:
            return None
        if rc is True or (isinstance(rc, dict) and str(rc.get("type", "all")).lower() == "all"):
            return {
                "Advanced": None,
                "ConsistentScaleReversal": False,
                "EvenPresentation": False,
                "TotalRandSubset": "",
                "Type": "All",
            }
        if isinstance(rc, dict):
            anchor_first = [self.resolve_choice_id(q_slug, x)[0] for x in rc.get("anchor_first") or []]
            anchor_last = [self.resolve_choice_id(q_slug, x)[0] for x in rc.get("anchor_last") or []]
            undisplayed = [self.resolve_choice_id(q_slug, x)[0] for x in rc.get("undisplayed") or []]
            pinned = set(anchor_first) | set(anchor_last) | set(undisplayed)
            pool = [cid for cid in all_choice_ids if cid not in pinned]

            subset = rc.get("subset")
            if subset is not None and int(subset) > 0:
                subset_count = min(int(subset), len(pool))
                rand_all: List[str] = []
                rand_subset = pool
                middle_markers = ["{~SubSet~}"] * subset_count
                total_subset: Any = subset_count
            else:
                subset_count = 0
                rand_all = pool
                rand_subset = []
                middle_markers = ["{~Randomized~}"] * len(rand_all)
                total_subset = 0

            fixed_order = anchor_first + middle_markers + anchor_last
            return {
                "Type": "Advanced",
                "Advanced": {
                    "FixedOrder": fixed_order,
                    "RandomizeAll": rand_all,
                    "RandomSubSet": rand_subset,
                    "ScaleReversal": [],
                    "TotalRandSubset": total_subset,
                    "Undisplayed": undisplayed,
                },
                "ConsistentScaleReversal": bool(rc.get("consistent_scale_reversal", False)),
                "EvenPresentation": bool(rc.get("even_presentation", False)),
                "TotalRandSubset": "" if subset_count == 0 else str(subset_count),
            }
        return None

    def _compile_language(self, q_slug: str, q: Dict[str, Any]) -> Any:
        translations: Dict[str, Any] = q.get("translations") or {}
        if not translations:
            return []  # Mandatory empty list (NEVER {}!)

        lang_obj: Dict[str, Any] = {}
        for lang_code, tdata in translations.items():
            code = str(lang_code).upper()
            self.register_language(code)
            entry: Dict[str, Any] = {}
            if "text" in tdata:
                entry["QuestionText"] = self.resolve_pipes(str(tdata["text"]))
            if "choices" in tdata and isinstance(tdata["choices"], dict):
                t_choices: Dict[str, Dict[str, str]] = {}
                for c_slug, c_text in tdata["choices"].items():
                    c_num, _ = self.resolve_choice_id(q_slug, c_slug)
                    t_choices[c_num] = {"Display": self.resolve_pipes(str(c_text))}
                entry["Choices"] = t_choices
            if "answers" in tdata and isinstance(tdata["answers"], dict):
                t_answers: Dict[str, Any] = {}
                for a_slug, a_val in tdata["answers"].items():
                    if isinstance(a_val, dict):
                        r_num, _ = self.resolve_choice_id(q_slug, a_slug)
                        row_t: Dict[str, Dict[str, str]] = {}
                        for sub_slug, sub_text in a_val.items():
                            a_num, _ = self.resolve_answer_id(q_slug, sub_slug, row_num=r_num)
                            row_t[a_num] = {"Display": self.resolve_pipes(str(sub_text))}
                        t_answers[r_num] = row_t
                    else:
                        a_num, _ = self.resolve_answer_id(q_slug, a_slug)
                        t_answers[a_num] = {"Display": self.resolve_pipes(str(a_val))}
                entry["Answers"] = t_answers
            lang_obj[code] = entry
        return lang_obj

    def _apply_carry_forward(self, payload: Dict[str, Any], cf: Any, q_slug: str) -> None:
        if not isinstance(cf, dict) or not cf.get("from"):
            raise ValueError(f"Question {q_slug!r} carry_forward must be a dict with 'from'.")
        src_qid = self.resolve_qid(str(cf["from"]))
        cf_mode = str(cf.get("mode", "selected")).lower()
        suffix = CARRY_FORWARD_MODE_MAP.get(cf_mode)
        if not suffix:
            raise ValueError(f"Unsupported carry_forward mode: {cf_mode!r} on question {q_slug!r}.")
        payload["DynamicChoices"] = {
            "DynamicType": "ChoiceGroup",
            "Locator": f"q://{src_qid}/ChoiceGroup/{suffix}",
            "Type": "Dynamic",
        }
        payload["DynamicChoicesData"] = []

    def _compile_question(self, q: Dict[str, Any]) -> Dict[str, Any]:
        qtype = str(q.get("type", "mc_single"))
        if qtype not in QUESTION_TYPE_MAP:
            raise ValueError(f"Unsupported question type: {qtype!r} (id={q.get('id')!r}).")

        q_slug = str(q.get("id") or "")
        qid = self.q_ids[q_slug]
        qual_type, selector, sub_selector = QUESTION_TYPE_MAP[qtype]

        raw_text = str(q.get("text", ""))
        resolved_text = self.resolve_pipes(raw_text)
        desc = _truncate_description(
            str(q.get("description") or raw_text),
            fallback=q_slug,
            max_len=80,
        )
        export_tag = str(q.get("export_tag") or q_slug)

        payload: Dict[str, Any] = {
            "QuestionText": resolved_text,
            "DefaultChoices": False,
            "DataExportTag": export_tag,
            "QuestionType": qual_type,
            "Selector": selector,
            "DataVisibility": {"Private": False, "Hidden": False},
            "Configuration": {"QuestionDescriptionOption": "UseText"},
            "QuestionDescription": desc,
        }
        # NEVER emit SubSelector on TE (or when None)
        if sub_selector is not None and qual_type != "TE":
            payload["SubSelector"] = sub_selector

        grading_data: List[Dict[str, Any]] = []
        recode_values: Dict[str, str] = {}
        choice_export_tags: Dict[str, str] = {}
        next_choice_id = 1
        next_answer_id = 1
        choice_order_ids: List[str] = []

        # ---- Per-type specialized payload construction ----

        if qtype == "db":
            payload["ChoiceOrder"] = []

        elif qtype == "nps":
            payload["Choices"] = [{"Display": str(i)} for i in range(11)]
            payload["ChoiceOrder"] = [str(i) for i in range(11)]
            payload["ColumnLabels"] = [
                {"Display": str(q.get("low_label", "Not at all likely"))},
                {"Display": str(q.get("high_label", "Extremely likely"))},
            ]
            next_choice_id = 11

        elif qtype == "timing":
            payload["Configuration"]["MinSeconds"] = str(q.get("min_seconds", 0))
            payload["Configuration"]["MaxSeconds"] = str(q.get("max_seconds", 0))
            payload["Choices"] = {
                "1": {"Display": "First Click"},
                "2": {"Display": "Last Click"},
                "3": {"Display": "Page Submit"},
                "4": {"Display": "Click Count"},
            }
            next_choice_id = 5

        elif qtype == "meta":
            payload["Choices"] = {
                "1": {"Display": "Browser", "TextEntry": 1},
                "2": {"Display": "Version", "TextEntry": 1},
                "3": {"Display": "Operating System", "TextEntry": 1},
                "4": {"Display": "Screen Resolution", "TextEntry": 1},
                "5": {"Display": "Flash Version", "TextEntry": 1},
                "6": {"Display": "Java Support", "TextEntry": 1},
                "7": {"Display": "User Agent", "TextEntry": 1},
            }
            next_choice_id = 8

        elif qtype == "signature":
            payload["Configuration"]["ShowBackgroundText"] = bool(q.get("show_background_text", True))
            payload["Configuration"]["BoxSize"] = str(q.get("box_size", "Medium"))

        elif qtype == "captcha":
            payload["Configuration"]["Align"] = str(q.get("align", "left"))
            payload["Configuration"]["Theme"] = str(q.get("theme", "light"))

        elif qual_type == "TE":
            if qtype == "te_form":
                fields = q.get("fields") or q.get("choices") or []
                choices_obj: Dict[str, Dict[str, Any]] = {}
                for i, f in enumerate(fields, start=1):
                    k = str(i)
                    if isinstance(f, dict):
                        f_label = _require_item_label(f, context=f"Question {q_slug!r} field {i}")
                        entry: Dict[str, Any] = {
                            "Display": self.resolve_pipes(f_label),
                            "TextEntry": "on",
                            "TextEntryLength": str(f.get("length", "Medium")),
                        }
                        fval = f.get("validation")
                        if fval:
                            fval_map = {"email": "ValidEmail", "number": "ValidNumber"}
                            entry["TextEntryValidation"] = fval_map.get(str(fval).lower(), str(fval))
                    else:
                        entry = {
                            "Display": self.resolve_pipes(str(f)),
                            "TextEntry": "on",
                            "TextEntryLength": "Medium",
                        }
                    choices_obj[k] = entry
                    choice_order_ids.append(k)
                payload["Choices"] = choices_obj
                payload["ChoiceOrder"] = choice_order_ids
                next_choice_id = len(choice_order_ids) + 1
            elif qtype in ("te_single", "te_password"):
                payload["SearchSource"] = {"AllowFreeResponse": "false"}

        elif qtype == "pgr":
            payload["Configuration"]["Stack"] = bool(q.get("stack", False))
            payload["Configuration"]["StackItemsInGroups"] = bool(q.get("stack_items_in_groups", False))
            items = q.get("items") or q.get("choices") or []
            choices_obj = {}
            for i, it in enumerate(items, start=1):
                k = str(i)
                label = _require_item_label(it, context=f"Question {q_slug!r} item {i}")
                choices_obj[k] = {"Display": self.resolve_pipes(label)}
                choice_order_ids.append(k)
            groups = [self.resolve_pipes(str(g)) for g in (q.get("groups") or ["Group 1", "Group 2"])]
            payload["Choices"] = choices_obj
            payload["ChoiceOrder"] = choice_order_ids
            payload["Groups"] = groups
            payload["NumberOfGroups"] = len(groups)
            next_choice_id = len(choice_order_ids) + 1
            next_answer_id = len(groups) + 1

        elif qual_type == "Slider":
            is_star = (qtype == "star_rating")
            is_bar = (qtype == "slider_bars")
            s_min = q.get("min", 0)
            if is_star:
                star_opt = q.get("stars", q.get("star_count"))
                s_max = q.get("max", int(star_opt) if star_opt is not None else 5)
                resolved_stars = int(q.get("stars", q.get("star_count", s_max)))
                grid_lines = q.get("grid_lines", resolved_stars)
            else:
                s_max = q.get("max", 100)
                resolved_stars = 5
                grid_lines = q.get("grid_lines", 10)
            cfg = payload["Configuration"]
            cfg["TextPosition"] = "above" if is_bar else "inline"
            cfg["CSSliderMin"] = s_min
            cfg["CSSliderMax"] = s_max
            cfg["GridLines"] = grid_lines
            cfg["NumDecimals"] = str(q.get("decimals", 0))
            cfg["ShowValue"] = bool(q.get("show_value", True))
            cfg["MobileFirst"] = True
            if is_star:
                cfg["StarCount"] = resolved_stars
                cfg["StarType"] = str(q.get("star_type", "discrete"))
            else:
                cfg["CustomStart"] = bool(q.get("custom_start", False))
                cfg["NotApplicable"] = bool(q.get("not_applicable", False))
                if qtype == "slider":
                    cfg["SnapToGrid"] = bool(q.get("snap_to_grid", False))

            cf = q.get("carry_forward")
            raw_choices = q.get("rows") or q.get("choices") or ([] if cf else [{"id": "1", "label": desc}])
            if cf and not raw_choices:
                payload["Choices"] = []
                payload["ChoiceOrder"] = []
                next_choice_id = 1
            else:
                choices_obj = {}
                for i, c in enumerate(raw_choices, start=1):
                    k = str(i)
                    label = _require_item_label(c, context=f"Question {q_slug!r} row/choice {i}")
                    choices_obj[k] = {"Display": self.resolve_pipes(label)}
                    choice_order_ids.append(k)
                payload["Choices"] = choices_obj
                payload["ChoiceOrder"] = choice_order_ids
                next_choice_id = len(choice_order_ids) + 1

            if cf:
                self._apply_carry_forward(payload, cf, q_slug)

            raw_labels = q.get("labels")
            if isinstance(raw_labels, list) and raw_labels:
                payload["Labels"] = {
                    str(i): {"Display": self.resolve_pipes(str(lbl))}
                    for i, lbl in enumerate(raw_labels, start=1)
                }
                next_answer_id = len(raw_labels) + 1
            else:
                payload["Labels"] = []

        elif qtype == "constant_sum":
            payload["Configuration"]["CSSliderMin"] = q.get("min", 0)
            payload["Configuration"]["CSSliderMax"] = q.get("max", q.get("total", 100))
            cf = q.get("carry_forward")
            raw_choices = q.get("choices") or []
            if cf and not raw_choices:
                payload["Choices"] = []
                payload["ChoiceOrder"] = []
                next_choice_id = 1
            else:
                choices_obj = {}
                for i, c in enumerate(raw_choices, start=1):
                    k = str(i)
                    label = _require_item_label(c, context=f"Question {q_slug!r} choice {i}")
                    choices_obj[k] = {"Display": self.resolve_pipes(label)}
                    choice_order_ids.append(k)
                payload["Choices"] = choices_obj
                payload["ChoiceOrder"] = choice_order_ids
                next_choice_id = len(choice_order_ids) + 1
            if cf:
                self._apply_carry_forward(payload, cf, q_slug)
            payload["Labels"] = []
            payload["ClarifyingSymbolType"] = "None"

        elif qtype == "side_by_side":
            payload["Configuration"]["RepeatHeaders"] = "none"
            rows = q.get("rows") or q.get("choices") or []
            choices_obj = {}
            for i, r in enumerate(rows, start=1):
                k = str(i)
                label = _require_item_label(r, context=f"Question {q_slug!r} row {i}")
                choices_obj[k] = {"Display": self.resolve_pipes(label)}
                choice_order_ids.append(k)
            payload["Choices"] = choices_obj
            payload["ChoiceOrder"] = choice_order_ids
            payload["ChoiceDataExportTags"] = False
            next_choice_id = len(choice_order_ids) + 1

            cols = q.get("columns") or []
            payload["NumberOfQuestions"] = len(cols)
            addl: Dict[str, Any] = {}
            max_ans = 0
            for c_idx, col in enumerate(cols, start=1):
                ck = str(c_idx)
                col_title = self.resolve_pipes(str(col.get("title", f"Column {c_idx}")))
                col_answers: Dict[str, Dict[str, str]] = {}
                for a_idx, ans in enumerate(col.get("answers") or [], start=1):
                    albl = _require_item_label(
                        ans, context=f"Question {q_slug!r} column {c_idx} answer {a_idx}"
                    )
                    col_answers[str(a_idx)] = {"Display": self.resolve_pipes(albl)}
                max_ans = max(max_ans, len(col_answers))
                col_sub = "MultipleAnswer" if col.get("multi") else "SingleAnswer"
                addl[ck] = {
                    "QuestionText": col_title,
                    "Answers": col_answers,
                    "RecodeValues": [],
                    "VariableNaming": [],
                    "AnalyzeChoices": [],
                    "QuestionType": "Matrix",
                    "Selector": "Likert",
                    "SubSelector": col_sub,
                    "ChoiceColumnWidthPixels": None,
                    "DataExportTag": f"{export_tag}#{ck}",
                    "Choices": copy.deepcopy(choices_obj),
                    "ChoiceDataExportTags": False,
                    "Validation": {"Settings": {"ForceResponse": "OFF", "Type": "None"}},
                    "QuestionDescription": _truncate_description(col_title, fallback=f"Col {ck}"),
                    "Configuration": {"QuestionDescriptionOption": "UseText"},
                    "QuestionID": f"{qid}#{ck}",
                }
            payload["AdditionalQuestions"] = addl
            next_answer_id = max_ans + 1

        elif qual_type == "Matrix":
            cfg = payload["Configuration"]
            cfg["TextPosition"] = "inline"
            cfg["ChoiceColumnWidth"] = int(q.get("choice_column_width", 25))
            cfg["RepeatHeaders"] = str(q.get("repeat_headers", "none"))
            if qtype != "matrix_cs":
                cfg["WhiteSpace"] = "OFF"
            cfg["MobileFirst"] = True

            is_maxdiff = (qtype == "matrix_maxdiff")
            is_bipolar = (qtype == "matrix_bipolar")
            is_profile = (qtype == "matrix_profile")

            cf = q.get("carry_forward")
            rows = q.get("rows") or q.get("choices") or []
            if cf and not rows:
                payload["Choices"] = []
                payload["ChoiceOrder"] = []
                next_choice_id = 1
            else:
                choices_obj = {}
                for i, r in enumerate(rows, start=1):
                    k = str(i)
                    if isinstance(r, dict):
                        if is_bipolar:
                            disp = f"{self.resolve_pipes(str(r.get('left', '')))}:{self.resolve_pipes(str(r.get('right', '')))}"
                        else:
                            r_label = _require_item_label(r, context=f"Question {q_slug!r} row {i}")
                            disp = self.resolve_pipes(r_label)
                        c_entry: Dict[str, Any] = {"Display": disp}
                        if is_maxdiff or r.get("exclusive"):
                            c_entry["ExclusiveAnswer"] = True
                        if r.get("display_if"):
                            c_entry["DisplayLogic"] = self.compile_logic(
                                r["display_if"], include_in_page=True, in_page_value=False
                            )
                        if r.get("export_tag"):
                            choice_export_tags[k] = str(r["export_tag"])
                    else:
                        c_entry = {"Display": self.resolve_pipes(str(r))}
                        if is_maxdiff:
                            c_entry["ExclusiveAnswer"] = True
                    choices_obj[k] = c_entry
                    choice_order_ids.append(k)

                payload["Choices"] = choices_obj
                payload["ChoiceOrder"] = choice_order_ids
                next_choice_id = len(choice_order_ids) + 1

            if cf:
                self._apply_carry_forward(payload, cf, q_slug)

            if is_profile:
                answers_2d: Dict[str, Dict[str, Dict[str, Any]]] = {}
                max_cols = 0
                for i, r in enumerate(rows, start=1):
                    rk = str(i)
                    row_ans = (r.get("answers") if isinstance(r, dict) else None) or q.get("answers") or []
                    row_map: Dict[str, Dict[str, Any]] = {}
                    for j, a in enumerate(row_ans, start=1):
                        albl = _require_item_label(
                            a, context=f"Question {q_slug!r} row {i} answer {j}"
                        )
                        row_map[str(j)] = {"Display": self.resolve_pipes(albl)}
                    answers_2d[rk] = row_map
                    max_cols = max(max_cols, len(row_map))
                payload["Answers"] = answers_2d
                payload["AnswerOrder"] = [str(j) for j in range(1, max_cols + 1)]
                payload["AnswerColumns"] = max_cols
                payload["ClarifyingSymbolType"] = "None"
                next_answer_id = max_cols + 1
            else:
                raw_answers = q.get("answers") or []
                if is_bipolar and not raw_answers:
                    n_pts = int(q.get("scale_points", 5))
                    raw_answers = [{"id": str(i), "label": str(i)} for i in range(1, n_pts + 1)]
                answers_obj: Dict[str, Dict[str, Any]] = {}
                answer_order: List[str] = []
                for j, a in enumerate(raw_answers, start=1):
                    ak = str(j)
                    if isinstance(a, dict):
                        a_label = _require_item_label(a, context=f"Question {q_slug!r} answer {j}")
                        a_entry: Dict[str, Any] = {"Display": self.resolve_pipes(a_label)}
                        if is_maxdiff or a.get("exclusive"):
                            a_entry["ExclusiveAnswer"] = True
                        if a.get("display_if"):
                            a_entry["DisplayLogic"] = self.compile_logic(
                                a["display_if"], include_in_page=True, in_page_value=False
                            )
                        if a.get("recode") is not None:
                            recode_values[ak] = str(a["recode"])
                    else:
                        a_entry = {"Display": self.resolve_pipes(str(a))}
                        if is_maxdiff:
                            a_entry["ExclusiveAnswer"] = True
                    answers_obj[ak] = a_entry
                    answer_order.append(ak)

                payload["Answers"] = answers_obj
                payload["AnswerOrder"] = answer_order
                next_answer_id = len(answer_order) + 1
                if is_bipolar:
                    payload["AnswerColumns"] = len(answer_order)
                if qtype == "matrix_cs":
                    payload["ClarifyingSymbolType"] = "None"

            payload["ChoiceDataExportTags"] = choice_export_tags if choice_export_tags else False

        else:
            # MC (SAVR/SAHR/SACOL/MAVR/MAHR/MACOL/DL/SB/MSB) and RO (DND/TX)
            if selector in ("SACOL", "MACOL"):
                payload["Configuration"]["NumColumns"] = int(q.get("columns", 2))

            cf = q.get("carry_forward")
            raw_choices = q.get("choices") or []

            if cf and not raw_choices:
                payload["Choices"] = []
                payload["ChoiceOrder"] = []
                next_choice_id = 1
            else:
                choices_obj = {}
                for i, c in enumerate(raw_choices, start=1):
                    k = str(i)
                    if isinstance(c, dict):
                        c_label = _require_item_label(c, context=f"Question {q_slug!r} choice {i}")
                        c_entry = {"Display": self.resolve_pipes(c_label)}
                        if c.get("text_entry_required"):
                            c_entry["TextEntry"] = "true"
                            c_entry["TextEntryForceResponse"] = True
                        elif c.get("text_entry"):
                            c_entry["TextEntry"] = "true"
                        if c.get("exclusive"):
                            c_entry["ExclusiveAnswer"] = True
                        if c.get("display_if"):
                            c_entry["DisplayLogic"] = self.compile_logic(
                                c["display_if"], include_in_page=True, in_page_value=False
                            )
                        if c.get("recode") is not None:
                            recode_values[k] = str(c["recode"])
                        if c.get("export_tag"):
                            choice_export_tags[k] = str(c["export_tag"])
                        if isinstance(c.get("score"), dict) and c["score"]:
                            grades: Dict[str, str] = {}
                            for cat_slug, pts in c["score"].items():
                                if cat_slug not in self.score_cat_ids:
                                    self.score_cat_ids[cat_slug] = _deterministic_id(
                                        "SC", f"sc:{self.title}:{cat_slug}", self.used_ids
                                    )
                                grades[self.score_cat_ids[cat_slug]] = str(pts)
                            grading_data.append(
                                {"ChoiceID": k, "Grades": grades, "index": len(grading_data)}
                            )
                    else:
                        c_entry = {"Display": self.resolve_pipes(str(c))}
                    choices_obj[k] = c_entry
                    choice_order_ids.append(k)

                payload["Choices"] = choices_obj
                payload["ChoiceOrder"] = choice_order_ids
                next_choice_id = len(choice_order_ids) + 1
                if choice_export_tags:
                    payload["ChoiceDataExportTags"] = choice_export_tags

            if cf:
                self._apply_carry_forward(payload, cf, q_slug)

        # RecodeValues (only if specified)
        if recode_values:
            payload["RecodeValues"] = recode_values

        # Choice/Statement Randomization
        if q.get("randomize_choices") and choice_order_ids:
            rand_obj = self._compile_choice_randomization(q_slug, q["randomize_choices"], choice_order_ids)
            if rand_obj:
                payload["Randomization"] = rand_obj

        # DisplayLogic vs InPageDisplayLogic (CRITICAL LIVE-VERIFIED RULE)
        if q.get("in_page_if"):
            payload["InPageDisplayLogic"] = self.compile_logic(
                q["in_page_if"], include_in_page=True, in_page_value=True
            )
        if q.get("display_if"):
            payload["DisplayLogic"] = self.compile_logic(
                q["display_if"], include_in_page=True, in_page_value=False
            )

        # Validation
        if qtype not in ("timing", "meta", "captcha"):
            payload["Validation"] = self._compile_validation(q)

        # GradingData, Language, Counters, QuestionID
        if qtype != "db":
            payload["GradingData"] = grading_data
        payload["Language"] = self._compile_language(q_slug, q)
        if qtype != "db":
            payload["NextChoiceId"] = next_choice_id
            payload["NextAnswerId"] = next_answer_id
        payload["QuestionID"] = qid

        # QuestionJS (gated by linter in free tier; emitted verbatim when present)
        if q.get("js"):
            payload["QuestionJS"] = str(q["js"])

        return {
            "SurveyID": self.survey_id,
            "Element": "SQ",
            "PrimaryAttribute": qid,
            "SecondaryAttribute": desc,
            "TertiaryAttribute": None,
            "Payload": payload,
        }

    # ---- Blocks (BL) Lowering ----

    def compile_blocks(self) -> Dict[str, Any]:
        blocks: Dict[str, Dict[str, Any]] = self.spec.get("blocks") or {}
        bl_payload: Dict[str, Any] = {}

        for idx, (blk_slug, blk) in enumerate(blocks.items()):
            bl_id = self.block_ids[blk_slug]
            is_default = self.block_is_default[blk_slug]
            block_elements: List[Dict[str, Any]] = []

            for q in blk.get("questions") or []:
                if q.get("type") == "page_break":
                    block_elements.append({"Type": "Page Break"})
                    continue

                q_slug = str(q.get("id"))
                qid = self.q_ids[q_slug]
                el: Dict[str, Any] = {"Type": "Question", "QuestionID": qid}

                if q.get("skip_logic"):
                    el["SkipLogic"] = self._compile_skip_logic(q_slug, qid, q["skip_logic"])

                block_elements.append(el)

                if q.get("page_break_after"):
                    block_elements.append({"Type": "Page Break"})

            options: Dict[str, Any] = {
                "BlockLocking": "false",
                "RandomizeQuestions": "false",
                "BlockVisibility": "Expanded",
            }
            if blk.get("randomize_questions"):
                self._apply_block_randomization(options, blk["randomize_questions"])
            if blk.get("loop_and_merge"):
                self._apply_loop_and_merge(options, blk["loop_and_merge"])

            blk_obj: Dict[str, Any] = {
                "Type": "Default" if is_default else "Standard",
                "Description": str(blk.get("title") or blk_slug),
                "ID": bl_id,
                "BlockElements": block_elements,
                "Options": options,
            }
            if not is_default:
                blk_obj["SubType"] = ""

            bl_payload[str(idx)] = blk_obj

        # Always emit empty Trash block last (never referenced in FL)
        bl_payload[str(len(blocks))] = {
            "Type": "Trash",
            "Description": "Trash / Unused Questions",
            "ID": self.trash_block_id,
            "BlockElements": [],
            "Options": {
                "BlockLocking": "false",
                "RandomizeQuestions": "false",
                "BlockVisibility": "Collapsed",
            },
        }

        return {
            "SurveyID": self.survey_id,
            "Element": "BL",
            "PrimaryAttribute": "Survey Blocks",
            "SecondaryAttribute": None,
            "TertiaryAttribute": None,
            "Payload": bl_payload,
        }

    def _compile_skip_logic(
        self, q_slug: str, qid: str, rules: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for r_idx, rule in enumerate(rules, start=1):
            when = dict(rule["when"])
            if "q" not in when:
                when["q"] = q_slug
            src_slug = str(when["q"])
            src_qid = self.resolve_qid(src_slug)
            locator, left_label = self._build_question_locator(src_slug, src_qid, when)

            raw_op = str(when.get("op", "selected")).lower()
            cond = OPERATOR_MAP.get(raw_op)
            if not cond:
                raise ValueError(f"Unsupported skip_logic operator: {raw_op!r}.")
            op_label = OPERATOR_LABELS.get(cond, cond)

            raw_to = str(rule["to"])
            if raw_to.lower() == "end_of_block":
                dest = "ENDOFBLOCK"
            elif raw_to.lower() == "end_of_survey":
                dest = "ENDOFSURVEY"
            else:
                dest = self.resolve_qid(raw_to)

            skip_entry: Dict[str, Any] = {
                "SkipLogicID": r_idx,
                "QuestionID": qid,  # Strictly required by Qualtrics import!
                "ChoiceLocator": locator,
                "Locator": locator,
                "Condition": cond,
                "SkipToDestination": dest,
            }
            skip_desc = f"{left_label} {op_label}"
            if when.get("value") is not None:
                val_str = self.resolve_pipes(str(when["value"]))
                skip_entry["RightOperand"] = val_str
                skip_desc = f"{skip_desc} {val_str}"
            skip_entry["SkipToDescription"] = skip_desc
            skip_entry["Description"] = f"Condition: {skip_desc}"
            out.append(skip_entry)
        return out

    def _apply_block_randomization(self, options: Dict[str, Any], cfg: Dict[str, Any]) -> None:
        mode = str(cfg.get("mode", "all")).lower()
        per_page = cfg.get("per_page", 0)

        if mode == "all":
            options["RandomizeQuestions"] = "RandomWithXPerPage"
            options["Randomization"] = {
                "Advanced": {
                    "QuestionsPerPage": 0 if int(per_page) == 0 else str(per_page),
                }
            }
        elif mode == "subset":
            count = int(cfg.get("count", 1))
            options["RandomizeQuestions"] = "RandomWithOnlyX"
            options["Randomization"] = {
                "Advanced": {
                    "TotalRandSubset": str(count),
                    "QuestionsPerPage": 0 if int(per_page) == 0 else str(per_page),
                }
            }
        elif mode == "advanced":
            rand_all = [self.resolve_qid(x) for x in cfg.get("randomize_all") or []]
            rand_subset = [self.resolve_qid(x) for x in cfg.get("random_subset") or []]
            undisplayed = [self.resolve_qid(x) for x in cfg.get("undisplayed") or []]
            subset_count = int(cfg.get("subset_count", len(rand_subset) if rand_subset else 0))

            raw_fixed = list(cfg.get("fixed_order") or [])
            rand_marker_count = sum(1 for x in raw_fixed if x == "$randomized")
            sub_marker_count = sum(1 for x in raw_fixed if x == "$subset")

            fixed_order: List[str] = []
            for item in raw_fixed:
                if item == "$randomized":
                    if rand_marker_count == 1 and len(rand_all) > 1:
                        fixed_order.extend(["{~Randomized~}"] * len(rand_all))
                    else:
                        fixed_order.append("{~Randomized~}")
                elif item == "$subset":
                    if sub_marker_count == 1 and subset_count > 1:
                        fixed_order.extend(["{~SubSet~}"] * subset_count)
                    else:
                        fixed_order.append("{~SubSet~}")
                else:
                    fixed_order.append(self.resolve_qid(str(item)))

            options["RandomizeQuestions"] = "Advanced"
            options["Randomization"] = {
                "Advanced": {
                    "FixedOrder": fixed_order,
                    "RandomizeAll": rand_all,
                    "RandomSubSet": rand_subset,
                    "Undisplayed": undisplayed,
                    "TotalRandSubset": subset_count,
                    "QuestionsPerPage": 0 if int(per_page) == 0 else str(per_page),
                },
                "EvenPresentation": bool(cfg.get("even_presentation", False)),
            }
        else:
            raise ValueError(f"Unsupported block randomize_questions mode: {mode!r}.")

    def _apply_loop_and_merge(self, options: Dict[str, Any], cfg: Dict[str, Any]) -> None:
        mode = str(cfg.get("mode", "static")).lower()
        raw_rand = cfg.get("randomize")
        rand_raw = "none" if raw_rand is None else str(raw_rand).lower()
        rand_map = {"none": "None", "all": "All", "subset": "Subset"}
        if rand_raw not in rand_map:
            raise ValueError(
                f"Unsupported loop_and_merge randomize value {raw_rand!r}. "
                "Expected one of: 'none', 'all', 'subset'."
            )
        rand_val = rand_map[rand_raw]

        if mode == "static":
            static_rows: Dict[str, Dict[str, str]] = {}
            for r_idx, row in enumerate(cfg.get("rows") or [], start=1):
                static_rows[str(r_idx)] = {
                    str(c_idx): self.resolve_pipes(str(val))
                    for c_idx, val in enumerate(row, start=1)
                }
            loop_opts: Dict[str, Any] = {
                "Static": static_rows,
                "Randomization": rand_val,
            }
            if rand_val == "Subset" and cfg.get("subset_count") is not None:
                loop_opts["TotalRandSubset"] = str(cfg["subset_count"])
            options["Looping"] = "Static"
            options["LoopingOptions"] = loop_opts

        elif mode == "question":
            src_slug = str(cfg["from"])
            src_qid = self.resolve_qid(src_slug)
            src_mode = str(cfg.get("source_mode", "selected")).lower()
            suffix = CARRY_FORWARD_MODE_MAP.get(src_mode)
            if not suffix:
                raise ValueError(f"Unsupported loop_and_merge source_mode: {src_mode!r}.")
            locator = f"q://{src_qid}/ChoiceGroup/{suffix}"

            extra_fields: Dict[str, List[Any]] = cfg.get("extra_fields") or {}
            static_extra: Dict[str, Dict[str, str]] = {}
            src_labels = self.q_choice_labels.get(src_slug, {})

            # Populate extra field columns (starting at field 2) for each source choice
            for num in sorted(src_labels.keys(), key=lambda x: int(x) if x.isdigit() else 9999):
                static_extra[num] = {"2": ""}
            for c_slug, vals in extra_fields.items():
                c_num, _ = self.resolve_choice_id(src_slug, c_slug)
                if isinstance(vals, list):
                    static_extra[c_num] = {
                        str(col_idx): self.resolve_pipes(str(v))
                        for col_idx, v in enumerate(vals, start=2)
                    }
                else:
                    static_extra[c_num] = {"2": self.resolve_pipes(str(vals))}

            loop_opts = {
                "QID": src_qid,
                "Locator": locator,
                "ChoiceGroupLocator": locator,
                "Static": static_extra,
                "Randomization": rand_val,
            }
            if rand_val == "Subset" and cfg.get("subset_count") is not None:
                loop_opts["TotalRandSubset"] = str(cfg["subset_count"])
            options["Looping"] = "Question"
            options["LoopingOptions"] = loop_opts

        else:
            raise ValueError(f"Unsupported loop_and_merge mode: {mode!r}.")

    # ---- Survey Flow (FL) Lowering ----

    def compile_flow(self) -> Dict[str, Any]:
        root_children: List[Dict[str, Any]] = []

        # 1. Top-level EmbeddedData declarations at index 0
        ed_defs: List[Dict[str, Any]] = self.spec.get("embedded_data") or []
        if ed_defs:
            ed_entries: List[Dict[str, Any]] = []
            for ed in ed_defs:
                fname = str(ed["name"])
                vtype = self.embedded_var_types.get(fname, "String")
                source = str(ed.get("source", "")).lower()
                if source == "url":
                    # URL / Recipient parameter: omit Value key!
                    ed_entries.append(
                        {
                            "Description": fname,
                            "Type": "Recipient",
                            "Field": fname,
                            "VariableType": vtype,
                            "DataVisibility": [],
                            "AnalyzeText": False,
                        }
                    )
                else:
                    raw_val = ed.get("value", "")
                    if isinstance(raw_val, dict) and "math" in raw_val:
                        val_str = self.resolve_math(str(raw_val["math"]))
                    else:
                        val_str = self.resolve_pipes(str(raw_val if raw_val is not None else ""))
                    ed_entries.append(
                        {
                            "Description": fname,
                            "Type": "Custom",
                            "Field": fname,
                            "VariableType": vtype,
                            "DataVisibility": [],
                            "AnalyzeText": False,
                            "Value": val_str,
                        }
                    )
            root_children.append(
                {
                    "Type": "EmbeddedData",
                    "FlowID": self.flow_alloc.next_id(),
                    "EmbeddedData": ed_entries,
                }
            )

        # 2. User / macro-expanded flow tree
        spec_flow = self.spec.get("flow")
        if spec_flow is None:
            spec_flow = [{"block": slug} for slug in (self.spec.get("blocks") or {}).keys()]
        root_children.extend(self._compile_flow_nodes(spec_flow))

        return {
            "SurveyID": self.survey_id,
            "Element": "FL",
            "PrimaryAttribute": "Survey Flow",
            "SecondaryAttribute": None,
            "TertiaryAttribute": None,
            "Payload": {
                "Type": "Root",
                "FlowID": "FL_1",
                "Flow": root_children,
                "Properties": {
                    "Count": self.flow_alloc.counter,
                    "RemovedFieldsets": [],
                },
            },
        }

    def _compile_flow_nodes(self, nodes: List[Dict[str, Any]], depth: int = 0) -> List[Dict[str, Any]]:
        if depth > MAX_WALK_DEPTH:
            raise ValueError(f"Survey Flow nesting depth exceeds maximum allowed ({MAX_WALK_DEPTH}).")
        out: List[Dict[str, Any]] = []
        for node in nodes:
            if "block" in node:
                blk_slug = str(node["block"])
                if blk_slug not in self.block_ids:
                    raise ValueError(f"Survey Flow references unknown block: {blk_slug!r}.")
                is_default = self.block_is_default[blk_slug]
                out.append(
                    {
                        "Type": "Block" if is_default else "Standard",
                        "ID": self.block_ids[blk_slug],
                        "FlowID": self.flow_alloc.next_id(),
                        "Autofill": [],
                    }
                )

            elif "branch" in node:
                b = node["branch"]
                fl_id = self.flow_alloc.next_id()
                out.append(
                    {
                        "Type": "Branch",
                        "FlowID": fl_id,
                        "Description": str(b.get("description") or "Branch"),
                        "BranchLogic": self.compile_logic(b["if"], include_in_page=False),
                        "Flow": self._compile_flow_nodes(b.get("then") or [], depth + 1),
                    }
                )

            elif "set_embedded" in node:
                mapping: Dict[str, Any] = node["set_embedded"] or {}
                entries: List[Dict[str, Any]] = []
                for fname, raw_val in mapping.items():
                    is_math = isinstance(raw_val, dict) and "math" in raw_val
                    val_str = (
                        self.resolve_math(str(raw_val["math"]))
                        if is_math
                        else self.resolve_pipes(str(raw_val if raw_val is not None else ""))
                    )
                    default_vt = "Scale" if is_math else "String"
                    vtype = self.embedded_var_types.get(fname, default_vt)
                    entries.append(
                        {
                            "Description": fname,
                            "Type": "Custom",
                            "Field": fname,
                            "VariableType": vtype,
                            "DataVisibility": [],
                            "AnalyzeText": False,
                            "Value": val_str,
                        }
                    )
                out.append(
                    {
                        "Type": "EmbeddedData",
                        "FlowID": self.flow_alloc.next_id(),
                        "EmbeddedData": entries,
                    }
                )

            elif "randomize" in node:
                r = node["randomize"]
                fl_id = self.flow_alloc.next_id()
                children = self._compile_flow_nodes(r.get("children") or [], depth + 1)
                subset = int(r.get("subset", len(children)))
                out.append(
                    {
                        "Type": "BlockRandomizer",
                        "FlowID": fl_id,
                        "SubSet": subset,
                        "EvenPresentation": bool(r.get("even_presentation", True)),
                        "Flow": children,
                    }
                )

            elif "group" in node:
                g = node["group"]
                fl_id = self.flow_alloc.next_id()
                out.append(
                    {
                        "Type": "Group",
                        "FlowID": fl_id,
                        "Description": str(g.get("description") or "Group"),
                        "Flow": self._compile_flow_nodes(g.get("children") or [], depth + 1),
                    }
                )

            elif "toc" in node:
                t = node["toc"]
                fl_id = self.flow_alloc.next_id()
                toc_node: Dict[str, Any] = {
                    "Type": "TableOfContents",
                    "FlowID": fl_id,
                    "Options": {
                        "ShowSidebar": _yes_no(bool(t.get("show_sidebar", True))),
                        "TocConclusion": _yes_no(bool(t.get("conclusion", False))),
                    },
                    "Flow": self._compile_flow_nodes(t.get("children") or [], depth + 1),
                }
                out.append(toc_node)

            elif "end_survey" in node:
                eos = node["end_survey"] or {}
                fl_id = self.flow_alloc.next_id()
                is_screenout = bool(eos.get("screenout", False))
                raw_redirect = eos.get("redirect_url")
                redirect_url: Optional[str] = None
                if raw_redirect is not None and str(raw_redirect).strip() != "":
                    redirect_url = validate_http_url(
                        str(raw_redirect), field_name="end_survey.redirect_url"
                    )
                ignore_response = bool(eos.get("ignore_response", False))
                has_advanced = bool(
                    is_screenout
                    or redirect_url
                    or ignore_response
                    or ("count_quotas" in eos)
                    or eos.get("screenout_name")
                )
                if not has_advanced:
                    out.append({"Type": "EndSurvey", "FlowID": fl_id})
                else:
                    eos_opts: Dict[str, Any] = {
                        "Advanced": "true",  # String "true" required by Qualtrics!
                        "SurveyTermination": "Redirect" if redirect_url else "DefaultMessage",
                    }
                    if redirect_url:
                        eos_opts["EOSRedirectURL"] = self.resolve_pipes(redirect_url)
                    if is_screenout:
                        eos_opts["CountQuotas"] = _yes_no(bool(eos.get("count_quotas", False)))
                        eos_opts["Screenout"] = "Yes"
                        eos_opts["ScreenOutName"] = str(eos.get("screenout_name") or "Screen-Out")
                        self.screenout_flow_ids.append(fl_id)
                    elif "count_quotas" in eos:
                        eos_opts["CountQuotas"] = _yes_no(bool(eos["count_quotas"]))
                    if ignore_response:
                        eos_opts["IgnoreResponse"] = "true"
                    out.append(
                        {
                            "Type": "EndSurvey",
                            "FlowID": fl_id,
                            "EndingType": "Advanced",
                            "Options": eos_opts,
                        }
                    )
            else:
                raise ValueError(f"Unrecognized Survey Flow node: {node!r}.")

        return out

    # ---- Top-Level Assembly ----

    def build_qsf(self) -> Dict[str, Any]:
        self.index_symbols()

        sq_elements = self.compile_all_questions()
        bl_element = self.compile_blocks()
        fl_element = self.compile_flow()

        # SurveyEntry (exact 17 PascalCase keys)
        survey_entry: Dict[str, Any] = {
            "SurveyID": self.survey_id,
            "SurveyName": self.title,
            "SurveyDescription": self.survey_cfg.get("description", None),
            "SurveyOwnerID": self.owner_id,
            "SurveyBrandID": "qualtrics",
            "DivisionID": None,
            "SurveyLanguage": self.primary_lang,
            "SurveyActiveResponseSet": self.response_set_id,
            "SurveyStatus": "Inactive",
            "SurveyStartDate": "0000-00-00 00:00:00",
            "SurveyExpirationDate": "0000-00-00 00:00:00",
            "SurveyCreationDate": "2026-01-01 00:00:00",
            "CreatorID": self.owner_id,
            "LastModified": "2026-01-01 00:00:00",
            "LastAccessed": "0000-00-00 00:00:00",
            "LastActivated": "0000-00-00 00:00:00",
            "Deleted": None,
        }

        # PROJ
        proj_element: Dict[str, Any] = {
            "SurveyID": self.survey_id,
            "Element": "PROJ",
            "PrimaryAttribute": "CORE",
            "SecondaryAttribute": None,
            "TertiaryAttribute": "1.1.0",
            "Payload": {"ProjectCategory": "CORE", "SchemaVersion": "1.1.0"},
        }

        # QC
        qc_element: Dict[str, Any] = {
            "SurveyID": self.survey_id,
            "Element": "QC",
            "PrimaryAttribute": "Survey Question Count",
            "SecondaryAttribute": str(self.max_qid_num),
            "TertiaryAttribute": None,
            "Payload": None,
        }

        # RS
        rs_element: Dict[str, Any] = {
            "SurveyID": self.survey_id,
            "Element": "RS",
            "PrimaryAttribute": self.response_set_id,
            "SecondaryAttribute": "Default Response Set",
            "TertiaryAttribute": None,
            "Payload": None,
        }

        # Optional SC (Screen-Out Counts)
        sc_element: Optional[Dict[str, Any]] = None
        if self.screenout_flow_ids:
            sc_payload: Dict[str, Any] = {fl_id: 0 for fl_id in self.screenout_flow_ids}
            sc_payload["ID"] = "Screen-Out"
            sc_element = {
                "SurveyID": self.survey_id,
                "Element": "SC",
                "PrimaryAttribute": "Screen-Out",
                "SecondaryAttribute": None,
                "TertiaryAttribute": None,
                "Payload": sc_payload,
            }

        # SCO (Scoring)
        spec_cats_by_id = {str(c["id"]): c for c in (self.spec.get("scoring_categories") or [])}
        sco_cats: List[Dict[str, Any]] = []
        for cat_slug, sc_id in self.score_cat_ids.items():
            meta = spec_cats_by_id.get(cat_slug, {})
            sco_cats.append(
                {
                    "ID": sc_id,
                    "Name": str(meta.get("name") or cat_slug),
                    "Description": str(meta.get("description") or ""),
                }
            )
        sco_element: Dict[str, Any] = {
            "SurveyID": self.survey_id,
            "Element": "SCO",
            "PrimaryAttribute": "Scoring",
            "SecondaryAttribute": None,
            "TertiaryAttribute": None,
            "Payload": {
                "ScoringCategories": sco_cats,
                "ScoringCategoryGroups": [],
                "ScoringSummaryCategory": None,
                "ScoringSummaryAfterQuestions": 0,
                "ScoringSummaryAfterSurvey": 0,
                "DefaultScoringCategory": sco_cats[0]["ID"] if sco_cats else None,
                "AutoScoringCategory": None,
            },
        }

        # SO (Survey Options) - preserves all 4 Qualtrics boolean encodings!
        opts = self.survey_cfg.get("options") or {}
        skin_type = "component" if self.layout == "simple" else "templated"
        template_id = "*simple" if self.layout == "simple" else "*base"

        so_payload: Dict[str, Any] = {
            "BackButton": _bool_str(bool(opts.get("back_button", True))),
            "SaveAndContinue": _bool_str(bool(opts.get("save_and_continue", True))),
            "SurveyProtection": "PublicSurvey",
            "BallotBoxStuffingPrevention": _bool_str(bool(opts.get("ballot_box_stuffing", False))),
            "NoIndex": "Yes",
            "SecureResponseFiles": "true",
            "SurveyExpiration": "None",
            "SurveyTermination": "DefaultMessage",
            "Header": self.resolve_pipes(str(opts.get("header_html", ""))),
            "Footer": self.resolve_pipes(str(opts.get("footer_html", ""))),
            "ProgressBarDisplay": str(opts.get("progress_bar", "Text")),
            "PartialData": "+1 week",
            "ValidationMessage": "",
            "PreviousButton": str(opts.get("previous_button", "")),
            "NextButton": str(opts.get("next_button", "")),
            "SurveyTitle": self.title,
            "SkinLibrary": "qualtrics",
            "SkinType": skin_type,
            "Skin": {"brandingId": None, "templateId": template_id, "overrides": None},
            "NewScoring": 1,
            "SurveyMetaDescription": "",
            "AnonymizeResponse": _yes_no(bool(opts.get("anonymize_responses", False))),
        }
        if opts.get("recaptcha_v3"):
            so_payload["RecaptchaV3"] = "true"
        if len(self.languages) > 1:
            so_payload["AvailableLanguages"] = {lang: [] for lang in self.languages}

        so_element: Dict[str, Any] = {
            "SurveyID": self.survey_id,
            "Element": "SO",
            "PrimaryAttribute": "Survey Options",
            "SecondaryAttribute": None,
            "TertiaryAttribute": None,
            "Payload": so_payload,
        }

        # STAT (MUST BE LAST)
        stat_element: Dict[str, Any] = {
            "SurveyID": self.survey_id,
            "Element": "STAT",
            "PrimaryAttribute": "Survey Statistics",
            "SecondaryAttribute": None,
            "TertiaryAttribute": None,
            "Payload": {"MobileCompatible": True, "ID": "Survey Statistics"},
        }

        elements: List[Dict[str, Any]] = [
            bl_element,
            fl_element,
            proj_element,
            qc_element,
            rs_element,
        ]
        if sc_element is not None:
            elements.append(sc_element)
        elements.extend([sco_element, so_element])
        elements.extend(sq_elements)
        elements.append(stat_element)

        return {
            "SurveyEntry": survey_entry,
            "SurveyElements": elements,
        }


# ---------------------------------------------------------------------------
# Public API: compile_spec, generate_codebook, generate_mermaid
# ---------------------------------------------------------------------------

def compile_spec(spec: dict, tier: str = "free", layout: str = "classic") -> dict:
    """
    Compile a Study Spec dict into a live-verified Qualtrics .qsf dict.

    Args:
        spec: Study Spec dictionary (see references/spec-format.md).
        tier: Target Qualtrics account tier ("free" or "enterprise").
        layout: Target Look & Feel layout ("classic" or "simple").
    """
    tier_norm = str(tier or "free").lower()
    layout_norm = str(layout or "classic").lower()
    if tier_norm not in ("free", "enterprise"):
        raise ValueError(f"Unsupported tier {tier!r}. Expected 'free' or 'enterprise'.")
    if layout_norm not in ("classic", "simple"):
        raise ValueError(f"Unsupported layout {layout!r}. Expected 'classic' or 'simple'.")

    expanded = _expand_macros(spec)
    ctx = _CompilerContext(expanded, layout=layout_norm)
    return ctx.build_qsf()


def generate_codebook(spec: dict, qsf: dict) -> str:
    """
    Generate a Markdown Data Dictionary / Codebook from a compiled QSF
    (optionally enriched with source Study Spec metadata).
    """
    return _common_generate_codebook(qsf, spec)


def generate_mermaid(qsf: dict) -> str:
    """Generate a Mermaid flowchart TD diagram of the QSF Survey Flow."""
    return _common_generate_mermaid(qsf)


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def _load_spec_file(path: Path) -> Dict[str, Any]:
    raw_text = path.read_text(encoding="utf-8")
    suffix = path.suffix.lower()
    if suffix in (".yaml", ".yml"):
        if yaml is None:
            raise RuntimeError(
                "PyYAML is not installed, so .yaml/.yml specs cannot be parsed. "
                "Install PyYAML (`pip install pyyaml`) or convert the spec to .json."
            )
        data = yaml.safe_load(raw_text)
    else:
        data = json.loads(raw_text)
    if not isinstance(data, dict):
        raise ValueError(f"Study spec root must be a JSON/YAML object, got {type(data).__name__}.")
    return data


def _count_flow_nodes(fl_payload: Dict[str, Any], depth: int = 0) -> int:
    if depth > MAX_WALK_DEPTH:
        raise ValueError(f"Survey Flow nesting depth exceeds maximum allowed ({MAX_WALK_DEPTH}).")
    count = 1
    for child in fl_payload.get("Flow") or []:
        count += _count_flow_nodes(child, depth + 1)
    return count


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compile a Study Spec (JSON/YAML) into a Qualtrics .qsf file."
    )
    parser.add_argument("spec", help="Path to Study Spec (.json, .yaml, or .yml)")
    parser.add_argument("-o", "--output", required=True, help="Output .qsf path")
    parser.add_argument(
        "--tier",
        choices=["free", "enterprise"],
        default=None,
        help="Target Qualtrics tier (overrides survey.tier in spec; default: free)",
    )
    parser.add_argument(
        "--layout",
        choices=["classic", "simple"],
        default=None,
        help="Target Qualtrics Look & Feel layout (overrides survey.layout in spec; default: classic)",
    )
    parser.add_argument("--codebook", default=None, help="Optional path to write Markdown codebook (.md)")
    parser.add_argument("--flow", default=None, help="Optional path to write Mermaid flow diagram (.mmd)")
    parser.add_argument(
        "--no-lint",
        action="store_true",
        help="Skip running qsf_linter.lint_qsf before writing output",
    )
    args = parser.parse_args(argv)

    spec_path = Path(args.spec)
    if not spec_path.exists():
        print(f"Error: Spec file not found: {spec_path}", file=sys.stderr)
        return 1

    try:
        spec = _load_spec_file(spec_path)
    except Exception as exc:
        print(f"Error parsing spec {spec_path}: {exc}", file=sys.stderr)
        return 1

    survey_meta = spec.get("survey") or {}
    tier = args.tier or str(survey_meta.get("tier") or "free").lower()
    layout = args.layout or str(survey_meta.get("layout") or "classic").lower()

    try:
        qsf = compile_spec(spec, tier=tier, layout=layout)
    except Exception as exc:
        print(f"Compilation error: {exc}", file=sys.stderr)
        return 1

    warnings_count = 0
    if not args.no_lint:
        scripts_dir = str(Path(__file__).resolve().parent)
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        try:
            import qsf_linter  # type: ignore
        except ImportError as exc:
            print(
                f"Error: Unable to import qsf_linter ({exc}). "
                "Output .qsf was NOT written. Re-run with --no-lint to bypass linting.",
                file=sys.stderr,
            )
            return 1
        issues = qsf_linter.lint_qsf(qsf, tier=tier, layout=layout)
        fatals = [i for i in issues if i.severity == "FATAL"]
        warnings = [i for i in issues if i.severity != "FATAL"]
        warnings_count = len(warnings)
        for w in warnings:
            print(f"[WARNING {w.code}] {w.path}: {w.message}", file=sys.stderr)
        if fatals:
            for f in fatals:
                print(f"[FATAL {f.code}] {f.path}: {f.message}", file=sys.stderr)
            print(
                f"Aborted: {len(fatals)} FATAL lint issue(s) found. Output .qsf was NOT written.",
                file=sys.stderr,
            )
            return 1

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(qsf, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.codebook:
        cb_path = Path(args.codebook)
        cb_path.parent.mkdir(parents=True, exist_ok=True)
        cb_path.write_text(generate_codebook(spec, qsf), encoding="utf-8")

    if args.flow:
        fl_path = Path(args.flow)
        fl_path.parent.mkdir(parents=True, exist_ok=True)
        fl_path.write_text(generate_mermaid(qsf), encoding="utf-8")

    sq_count = sum(1 for el in qsf["SurveyElements"] if el["Element"] == "SQ")
    bl_el = _common_get_element(qsf, "BL")
    bl_count = sum(1 for _ in _common_iter_blocks(bl_el.get("Payload") if bl_el else None))
    fl_payload = next(el["Payload"] for el in qsf["SurveyElements"] if el["Element"] == "FL")
    fl_nodes = _count_flow_nodes(fl_payload)

    print(
        f"Compiled {out_path} | tier={tier} layout={layout} | "
        f"{sq_count} questions, {bl_count} blocks (incl. Trash), "
        f"{fl_nodes} flow nodes (Count={fl_payload['Properties']['Count']}), "
        f"{warnings_count} warning(s)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
