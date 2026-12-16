#!/usr/bin/env python3
"""Offline symbolic & Monte Carlo respondent simulator for Qualtrics .qsf files.

Zero-dependency Python 3.9+ standard library implementation.
Walks Survey Flow (FL) and Blocks (BL) across synthetic respondents to verify:
  - Block and question reachability
  - Screenout vs. completion paths
  - BlockRandomizer arm counts and EvenPresentation balance
  - DisplayLogic, InPageDisplayLogic, SkipLogic, and Block RandomizeQuestions
  - Static & Question-driven Loop & Merge bounds
  - Runtime piped-text and $e{ ... } math resolution

CLI:
    python3 qsf_simulator.py <file.qsf> [--runs 200] [--seed 42] [--json]

Importable API:
    from qsf_simulator import simulate_qsf
"""

from __future__ import annotations

import argparse
import ast
import json
import operator as py_op
import random
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from _qsf_common import (  # noqa: E402
    BUILTIN_EMBEDDED_FIELDS,
    MATH_EXPR_RE,
    MAX_WALK_DEPTH,
    PIPE_E_RE,
    PIPE_GR_RE,
    PIPE_LM_RE,
    PIPE_Q_RE,
    iter_blocks,
)


LOCATOR_Q_RE = re.compile(r"^q://(?:(\d+)_)?(QID\d+(?:#\d+)?)/(.+)$")
_UNSAFE_REGEX_QUANTIFIER_RE = re.compile(
    r"(?:\+|\*|\{[^}]+\})\s*[\+\*\?\{]|\([^)]*[\+\*\{][^)]*\)\s*[\+\*\{]"
)


@dataclass
class QuestionResponse:
    selected_choices: List[str] = field(default_factory=list)
    displayed_choices: List[str] = field(default_factory=list)
    choice_texts: Dict[str, str] = field(default_factory=dict)
    text_value: str = ""
    matrix_selections: Dict[str, List[str]] = field(default_factory=dict)  # row -> [cols]
    numeric_values: Dict[str, float] = field(default_factory=dict)


@dataclass
class RespondentState:
    embedded: Dict[str, str] = field(default_factory=dict)
    declared_embedded: Set[str] = field(default_factory=set)
    responses: Dict[str, QuestionResponse] = field(default_factory=dict)
    visited_blocks: Set[str] = field(default_factory=set)
    visited_questions: Set[str] = field(default_factory=set)
    device: str = "desktop"
    terminated: bool = False
    screened_out: bool = False
    # Current Loop & Merge context (if inside a looping block)
    loop_block_id: Optional[str] = None
    loop_number: int = 0
    loop_total: int = 0
    loop_row_id: str = ""
    loop_fields: Dict[str, str] = field(default_factory=dict)
    # Optional forced answers for deterministic edge-case probes
    forced_choices: Dict[str, List[str]] = field(default_factory=dict)
    forced_texts: Dict[str, str] = field(default_factory=dict)
    forced_matrix: Dict[str, Dict[str, List[str]]] = field(default_factory=dict)


def _parse_number(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        return float(str(val).strip())
    except (ValueError, TypeError):
        return None


def _parse_int(val: Any, default: int) -> int:
    num = _parse_number(val)
    return default if num is None else int(num)


def _safe_eval_math(expr_str: str) -> Optional[float]:
    """Safely evaluate basic arithmetic expressions used inside $e{ ... }."""
    if not isinstance(expr_str, str) or len(expr_str) > 500:
        return None

    def _safe_pow(a: float, b: float) -> float:
        if abs(b) > 1000:
            raise ValueError("Exponent exceeds safety limit")
        return float(a ** b)

    ops = {
        ast.Add: py_op.add,
        ast.Sub: py_op.sub,
        ast.Mult: py_op.mul,
        ast.Div: lambda a, b: a / b if b != 0 else 0.0,
        ast.Pow: _safe_pow,
        ast.Mod: lambda a, b: a % b if b != 0 else 0.0,
    }
    unary_ops = {ast.UAdd: py_op.pos, ast.USub: py_op.neg}
    funcs = {"round": round, "abs": abs, "min": min, "max": max, "floor": int, "ceil": lambda x: int(-(-x // 1))}

    def _eval(node: ast.AST, depth: int = 0) -> float:
        if depth > MAX_WALK_DEPTH:
            raise ValueError("Math AST exceeds maximum depth")
        if isinstance(node, ast.Expression):
            return _eval(node.body, depth + 1)
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, (int, float))
            and not isinstance(node.value, bool)
        ):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return float(ops[type(node.op)](_eval(node.left, depth + 1), _eval(node.right, depth + 1)))
        if isinstance(node, ast.UnaryOp) and type(node.op) in unary_ops:
            return float(unary_ops[type(node.op)](_eval(node.operand, depth + 1)))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in funcs:
            args = [_eval(a, depth + 1) for a in node.args]
            if node.func.id == "round" and len(args) == 2:
                return float(round(args[0], int(args[1])))
            return float(funcs[node.func.id](*args))
        raise ValueError("Unsupported math AST")

    cleaned = expr_str.strip().replace("^", "**")
    try:
        tree = ast.parse(cleaned, mode="eval")
        return _eval(tree, 0)
    except Exception:
        return None


def _compare_values(left: Any, operator: str, right: Any) -> bool:
    l_str = "" if left is None else str(left)
    r_str = "" if right is None else str(right)
    if operator == "Empty":
        return l_str.strip() == ""
    if operator == "NotEmpty":
        return l_str.strip() != ""
    if operator == "EqualTo":
        ln, rn = _parse_number(l_str), _parse_number(r_str)
        if ln is not None and rn is not None:
            return ln == rn
        return l_str.lower() == r_str.lower()
    if operator == "NotEqualTo":
        ln, rn = _parse_number(l_str), _parse_number(r_str)
        if ln is not None and rn is not None:
            return ln != rn
        return l_str.lower() != r_str.lower()
    if operator == "Contains":
        return r_str.lower() in l_str.lower()
    if operator == "DoesNotContain":
        return r_str.lower() not in l_str.lower()
    if operator == "MatchesRegex":
        if len(r_str) > 256 or len(l_str) > 2000 or _UNSAFE_REGEX_QUANTIFIER_RE.search(r_str):
            return False
        try:
            return re.search(r_str, l_str) is not None
        except re.error:
            return False
    ln, rn = _parse_number(l_str), _parse_number(r_str)
    if ln is None or rn is None:
        return False
    if operator == "GreaterThan":
        return ln > rn
    if operator in {"GreaterThanOrEqual", "GreaterThanOrEqualTo"}:
        return ln >= rn
    if operator == "LessThan":
        return ln < rn
    if operator in {"LessThanOrEqual", "LessThanOrEqualTo"}:
        return ln <= rn
    return False


class QSFSimulator:
    def __init__(self, qsf: Dict[str, Any], seed: int = 42) -> None:
        self.qsf = qsf
        self.rng = random.Random(seed)
        self.elements = qsf.get("SurveyElements", []) if isinstance(qsf, dict) else []

        self.sq_map: Dict[str, Dict[str, Any]] = {}
        self.blocks: Dict[str, Dict[str, Any]] = {}
        self.active_block_ids: Set[str] = set()
        self.trash_block_ids: Set[str] = set()
        self.active_qids: Set[str] = set()
        self.fl_root: Dict[str, Any] = {}
        self.scoring_cat_ids: Set[str] = set()

        bl_payloads: List[Any] = []
        # Pass 1: index all SQ, FL, and SCO elements before traversing BL blocks
        for elem in self.elements:
            if not isinstance(elem, dict):
                continue
            etype = elem.get("Element")
            payload = elem.get("Payload")
            if etype == "SQ" and isinstance(payload, dict):
                qid = payload.get("QuestionID")
                if isinstance(qid, str):
                    self.sq_map[qid] = payload
            elif etype == "BL":
                bl_payloads.append(payload)
            elif etype == "FL" and isinstance(payload, dict):
                self.fl_root = payload
            elif etype == "SCO" and isinstance(payload, dict):
                for cat in payload.get("ScoringCategories", []) or []:
                    if isinstance(cat, dict) and isinstance(cat.get("ID"), str):
                        self.scoring_cat_ids.add(cat["ID"])

        # Pass 2: index BL blocks and populate active_qids now that sq_map is complete
        for payload in bl_payloads:
            for _, blk in iter_blocks(payload):
                bid = blk.get("ID")
                if not isinstance(bid, str):
                    continue
                self.blocks[bid] = blk
                if blk.get("Type") == "Trash":
                    self.trash_block_ids.add(bid)
                else:
                    self.active_block_ids.add(bid)
                    for be in blk.get("BlockElements", []) or []:
                        if isinstance(be, dict) and be.get("Type") == "Question":
                            qid = be.get("QuestionID")
                            if isinstance(qid, str) and qid in self.sq_map:
                                self.active_qids.add(qid)

        # Persistent randomizer counts across Monte Carlo runs for EvenPresentation
        self.randomizer_counts: Dict[str, Dict[str, int]] = {}
        self._init_randomizer_counts(self.fl_root)
        self.piped_text_warnings: Set[str] = set()

    def _init_randomizer_counts(self, node: Any, depth: int = 0) -> None:
        if depth > MAX_WALK_DEPTH or not isinstance(node, dict):
            return
        if node.get("Type") == "BlockRandomizer":
            fid = str(node.get("FlowID", "FL_rand"))
            children = node.get("Flow") if isinstance(node.get("Flow"), list) else []
            self.randomizer_counts[fid] = {
                str(ch.get("FlowID", f"child_{i}")): 0
                for i, ch in enumerate(children)
                if isinstance(ch, dict)
            }
        for ch in node.get("Flow", []) or []:
            self._init_randomizer_counts(ch, depth + 1)

    # ------------------------------------------------------------------
    # Recode & Locator resolution helpers
    # ------------------------------------------------------------------
    def _choice_recode(self, qid: str, cid: str) -> str:
        sq = self.sq_map.get(qid, {})
        recodes = sq.get("RecodeValues")
        if isinstance(recodes, dict) and cid in recodes:
            return str(recodes[cid])
        return cid

    def _all_static_choice_ids(self, qid: str) -> List[str]:
        sq = self.sq_map.get(qid, {})
        choices = sq.get("Choices")
        if isinstance(choices, dict):
            order = sq.get("ChoiceOrder")
            if isinstance(order, list):
                return [str(k) for k in order if str(k) in choices]
            return [str(k) for k in choices.keys()]
        if isinstance(choices, list):
            return [str(i) for i in range(len(choices))]
        return []

    def _choice_display(
        self,
        qid: str,
        cid: str,
        state: RespondentState,
        seen_qids: Optional[Set[str]] = None,
    ) -> str:
        if seen_qids is None:
            seen_qids = set()
        if qid in seen_qids or len(seen_qids) >= MAX_WALK_DEPTH:
            return cid
        next_seen = seen_qids | {qid}

        sq = self.sq_map.get(qid, {})
        choices = sq.get("Choices")
        if isinstance(choices, dict) and cid in choices and isinstance(choices[cid], dict):
            return str(choices[cid].get("Display", cid))
        if isinstance(choices, list) and cid.isdigit():
            idx = int(cid)
            if 0 <= idx < len(choices) and isinstance(choices[idx], dict):
                return str(choices[idx].get("Display", cid))
        # Dynamic carried-forward choice x<orig_id>
        if cid.startswith("x"):
            dyn = sq.get("DynamicChoices")
            if isinstance(dyn, dict) and isinstance(dyn.get("Locator"), str):
                m = LOCATOR_Q_RE.match(dyn["Locator"])
                if m:
                    src_qid = m.group(2)
                    orig_id = cid[1:]
                    src_resp = state.responses.get(src_qid)
                    if src_resp and orig_id in src_resp.choice_texts:
                        return src_resp.choice_texts[orig_id]
                    return self._choice_display(src_qid, orig_id, state, next_seen)
        return cid

    def _resolve_q_locator_value(self, locator: str, state: RespondentState) -> Tuple[Optional[str], Optional[str]]:
        """Resolve a q://QIDx/... locator to (value_str, warning_or_none)."""
        m = LOCATOR_Q_RE.match(locator)
        if not m:
            return "", None
        _loop_prefix, qid_full, rest = m.groups()
        base_qid = qid_full.split("#", 1)[0]
        if base_qid not in self.sq_map:
            return "", f"Unresolved pipe '{locator}': question '{base_qid}' does not exist."
        resp = state.responses.get(base_qid)
        if resp is None:
            return "", f"Piped text '{locator}' references '{base_qid}' which has not been answered yet."

        parts = rest.split("/")
        head = parts[0]

        if head == "SelectedChoicesRecode":
            vals = [self._choice_recode(base_qid, c) for c in resp.selected_choices]
            return ", ".join(vals) if len(vals) != 1 else vals[0], None
        if head == "SelectedChoicesCount":
            return str(len(resp.selected_choices)), None
        if head == "ChoiceTextEntryValue":
            if len(parts) >= 2:
                return resp.choice_texts.get(parts[1], resp.text_value), None
            return resp.text_value, None
        if head == "ChoiceNumericEntryValue":
            if len(parts) >= 2:
                val = resp.numeric_values.get(parts[1], 0.0)
                return str(val), None
            return "0", None
        if head == "ChoiceGroup" and len(parts) >= 2:
            sub = parts[1]
            if sub in {"SelectedChoices", "SelectedChoicesTextEntry"}:
                items = []
                for c in resp.selected_choices:
                    if sub == "SelectedChoicesTextEntry" and c in resp.choice_texts:
                        items.append(resp.choice_texts[c])
                    else:
                        items.append(self._choice_display(base_qid, c, state))
                return ", ".join(items), None
            if sub == "UnselectedChoices":
                unsel = [c for c in resp.displayed_choices if c not in resp.selected_choices]
                return ", ".join(self._choice_display(base_qid, c, state) for c in unsel), None
            if sub == "NotDisplayedChoices":
                not_disp = [c for c in self._all_static_choice_ids(base_qid) if c not in resp.displayed_choices]
                return ", ".join(self._choice_display(base_qid, c, state) for c in not_disp), None
            if sub == "DisplayedChoices":
                return ", ".join(self._choice_display(base_qid, c, state) for c in resp.displayed_choices), None
            if sub == "SelectedAnswers" and len(parts) >= 3:
                cols = resp.matrix_selections.get(parts[2], [])
                return ", ".join(cols), None
        if head == "ChoiceDescription" and len(parts) >= 2:
            return self._choice_display(base_qid, parts[1], state), None
        return "", None

    def _resolve_text_pipes(self, text: str, state: RespondentState, context_label: str) -> str:
        """Resolve pipes and math in text while recording any unresolved pipe warnings."""
        if not text or "$" not in text:
            return text

        # 1. Check $e{ ... } math expressions
        def _eval_math_match(match: re.Match) -> str:
            inner = match.group(1)
            if "${" in inner:
                self.piped_text_warnings.add(f"{context_label}: nested '${{...}}' inside '$e{{{inner}}}'.")
            # Substitute q://... and e://Field/... inside math
            def _sub_q(qm: re.Match) -> str:
                val, warn = self._resolve_q_locator_value(qm.group(0), state)
                if warn:
                    self.piped_text_warnings.add(f"{context_label}: {warn}")
                num = _parse_number(val)
                return str(num if num is not None else 0)

            def _sub_e(em: re.Match) -> str:
                fname = em.group(1)
                if fname not in state.declared_embedded and fname not in BUILTIN_EMBEDDED_FIELDS:
                    self.piped_text_warnings.add(f"{context_label}: undeclared embedded field '{fname}' in math.")
                num = _parse_number(state.embedded.get(fname, "0"))
                return str(num if num is not None else 0)

            def _sub_gr(gm: re.Match) -> str:
                sc_id, metric = gm.group(1), gm.group(2)
                if sc_id not in self.scoring_cat_ids:
                    self.piped_text_warnings.add(
                        f"{context_label}: Scoring pipe 'gr://{sc_id}/{metric}' in math references unknown scoring category '{sc_id}'."
                    )
                return "0"

            subbed = re.sub(r"q://(?:(\d+)_)?(QID\d+(?:#\d+)?)/([A-Za-z0-9_/]+)", _sub_q, inner)
            subbed = re.sub(r"e://Field/([A-Za-z0-9_.-]+)", _sub_e, subbed)
            subbed = re.sub(r"gr://([^/\s}]+)/(Score|Items|[A-Za-z0-9_]+)", _sub_gr, subbed)
            res = _safe_eval_math(subbed)
            if res is None:
                return "0"
            return str(int(res)) if res.is_integer() else str(round(res, 4))

        out = MATH_EXPR_RE.sub(_eval_math_match, text)

        # 2. ${q://...}
        def _sub_pipe_q(m: re.Match) -> str:
            full = f"q://{m.group(1)}/{m.group(2)}"
            val, warn = self._resolve_q_locator_value(full, state)
            if warn:
                self.piped_text_warnings.add(f"{context_label}: {warn}")
            return val or ""

        out = PIPE_Q_RE.sub(_sub_pipe_q, out)

        # 3. ${e://Field/x}
        def _sub_pipe_e(m: re.Match) -> str:
            fname = m.group(1)
            if fname not in state.declared_embedded and fname not in BUILTIN_EMBEDDED_FIELDS:
                self.piped_text_warnings.add(
                    f"{context_label}: pipe '${{e://Field/{fname}}}' references undeclared embedded field '{fname}'."
                )
            return state.embedded.get(fname, "")

        out = PIPE_E_RE.sub(_sub_pipe_e, out)

        # 4. ${lm://...}
        def _sub_pipe_lm(m: re.Match) -> str:
            spec = m.group(1)
            if state.loop_block_id is None:
                self.piped_text_warnings.add(
                    f"{context_label}: Loop & Merge pipe '${{lm://{spec}}}' evaluated outside a looping block."
                )
                return ""
            if spec == "CurrentLoopNumber":
                return str(state.loop_number)
            if spec == "TotalLoops":
                return str(state.loop_total)
            if spec == "CurrentLoop":
                return state.loop_fields.get("1", str(state.loop_number))
            if spec.startswith("Field/"):
                col = spec.split("/", 1)[1]
                if col not in state.loop_fields:
                    self.piped_text_warnings.add(
                        f"{context_label}: Loop & Merge pipe '${{lm://{spec}}}' column '{col}' missing in loop row '{state.loop_row_id}'."
                    )
                return state.loop_fields.get(col, "")
            return ""

        out = PIPE_LM_RE.sub(_sub_pipe_lm, out)

        # 5. ${gr://SC_.../Score}
        def _sub_pipe_gr(m: re.Match) -> str:
            sc_id, metric = m.group(1), m.group(2)
            if sc_id not in self.scoring_cat_ids:
                self.piped_text_warnings.add(
                    f"{context_label}: Scoring pipe '${{gr://{sc_id}/{metric}}}' references unknown scoring category '{sc_id}'."
                )
            return "0"

        out = PIPE_GR_RE.sub(_sub_pipe_gr, out)
        return out

    # ------------------------------------------------------------------
    # BooleanExpression evaluator
    # ------------------------------------------------------------------
    def _eval_expression(self, expr: Dict[str, Any], state: RespondentState) -> bool:
        logic_type = expr.get("LogicType")
        op = str(expr.get("Operator", ""))
        left_op = str(expr.get("LeftOperand", ""))
        right_op = expr.get("RightOperand")

        if logic_type == "Question":
            qid_raw = str(expr.get("QuestionID", ""))
            base_qid = qid_raw.split("#", 1)[0]
            resp = state.responses.get(base_qid)
            if resp is None:
                return op in {"NotSelected", "NotDisplayed", "Empty"}

            loc = left_op if left_op.startswith("q://") else str(expr.get("ChoiceLocator", ""))
            m = LOCATOR_Q_RE.match(loc)
            if m:
                rest_parts = m.group(3).split("/")
                head = rest_parts[0]
                if head == "SelectableChoice" and len(rest_parts) == 2:
                    cid = rest_parts[1]
                    if op == "Selected":
                        return cid in resp.selected_choices
                    if op == "NotSelected":
                        return cid not in resp.selected_choices
                    if op == "Displayed":
                        return cid in resp.displayed_choices
                    if op == "NotDisplayed":
                        return cid not in resp.displayed_choices
                elif head == "SelectableChoice" and len(rest_parts) >= 3:
                    row_id, col_id = rest_parts[1], rest_parts[2]
                    cols = resp.matrix_selections.get(row_id, [])
                    if op == "Selected":
                        return col_id in cols
                    if op == "NotSelected":
                        return col_id not in cols
                elif head == "SelectedChoicesCount":
                    return _compare_values(len(resp.selected_choices), op, right_op)
                elif head == "ChoiceTextEntryValue":
                    txt = resp.choice_texts.get(rest_parts[1], "") if len(rest_parts) >= 2 else resp.text_value
                    return _compare_values(txt, op, right_op)
                elif head == "ChoiceNumericEntryValue":
                    val = resp.numeric_values.get(rest_parts[1], 0.0) if len(rest_parts) >= 2 else 0.0
                    return _compare_values(val, op, right_op)
                elif head == "SelectedChoicesRecode":
                    val = self._choice_recode(base_qid, resp.selected_choices[0]) if resp.selected_choices else ""
                    return _compare_values(val, op, right_op)
                elif head == "QuestionDisplayed":
                    shown = base_qid in state.visited_questions
                    return shown if op in {"Displayed", "Selected"} else not shown
            return False

        if logic_type in {"EmbeddedField", "EmbeddedData"}:
            fname = left_op.replace("e://Field/", "")
            val = state.embedded.get(fname, "")
            return _compare_values(val, op, right_op)

        if logic_type == "DeviceType":
            target = left_op.lower()
            is_match = (target == "mobile" and state.device in {"mobile", "iphone", "android"}) or (target == state.device)
            return is_match if op == "Is" else not is_match

        if logic_type == "LoopAndMerge":
            r_str = str(right_op or "")
            if r_str == "lm://CurrentLoopNumber":
                return _compare_values(state.loop_number, op, expr.get("Value", "1"))
            return state.loop_block_id is not None

        if logic_type == "Quota":
            return op == "QuotaNotMet"

        return False

    def eval_boolean_expression(self, logic: Any, state: RespondentState) -> bool:
        if not isinstance(logic, dict):
            return True
        # Collect numbered condition sets "0", "1", ...
        set_keys = sorted([k for k in logic.keys() if str(k).isdigit()], key=lambda x: int(x))
        if not set_keys:
            return True

        overall: Optional[bool] = None
        for sk in set_keys:
            cset = logic[sk]
            if not isinstance(cset, dict):
                continue
            expr_keys = sorted([k for k in cset.keys() if str(k).isdigit()], key=lambda x: int(x))
            if not expr_keys:
                continue

            set_val: Optional[bool] = None
            for ek in expr_keys:
                expr = cset[ek]
                if not isinstance(expr, dict):
                    continue
                ev = self._eval_expression(expr, state)
                if set_val is None:
                    set_val = ev
                else:
                    conj = str(expr.get("Conjuction") or expr.get("Conjunction") or "And")
                    if conj.lower() == "or":
                        set_val = set_val or ev
                    else:
                        set_val = set_val and ev

            if set_val is None:
                continue

            set_type = str(cset.get("Type", "If"))
            if overall is None:
                overall = set_val
            elif set_type == "AndIf":
                overall = overall and set_val
            else:  # ElseIf (or default Or between condition sets)
                overall = overall or set_val

        return True if overall is None else overall

    # ------------------------------------------------------------------
    # Synthetic answer generation for a displayed SQ
    # ------------------------------------------------------------------
    def _available_choice_ids(self, sq: Dict[str, Any], state: RespondentState) -> List[str]:
        """Compute displayed choice IDs including DynamicChoices carry-forward and choice-level DisplayLogic."""
        displayed: List[str] = []

        # 1. Carried-forward DynamicChoices
        dyn = sq.get("DynamicChoices")
        if isinstance(dyn, dict) and isinstance(dyn.get("Locator"), str):
            m = LOCATOR_Q_RE.match(dyn["Locator"])
            if m:
                src_qid = m.group(2)
                rest = m.group(3)
                src_resp = state.responses.get(src_qid)
                if src_resp is not None:
                    if "SelectedChoices" in rest:
                        src_ids = list(src_resp.selected_choices)
                    elif "UnselectedChoices" in rest:
                        src_ids = [c for c in src_resp.displayed_choices if c not in src_resp.selected_choices]
                    elif "NotDisplayedChoices" in rest:
                        src_ids = [c for c in self._all_static_choice_ids(src_qid) if c not in src_resp.displayed_choices]
                    elif "DisplayedChoices" in rest:
                        src_ids = list(src_resp.displayed_choices)
                    else:
                        src_ids = list(src_resp.displayed_choices)
                    displayed.extend(f"x{cid}" for cid in src_ids)

        # 2. Static Choices
        choices = sq.get("Choices")
        choice_order = sq.get("ChoiceOrder")
        if isinstance(choices, dict):
            ordered = [str(k) for k in choice_order] if isinstance(choice_order, list) else list(choices.keys())
            for cid in ordered:
                if cid not in choices:
                    continue
                cobj = choices[cid]
                if isinstance(cobj, dict) and isinstance(cobj.get("DisplayLogic"), dict):
                    if not self.eval_boolean_expression(cobj["DisplayLogic"], state):
                        continue
                displayed.append(cid)
        elif isinstance(choices, list) and sq.get("QuestionType") == "MC" and sq.get("Selector") == "NPS":
            displayed.extend(str(i) for i in range(len(choices)))

        return displayed

    def _answer_question(self, qid: str, state: RespondentState) -> QuestionResponse:
        sq = self.sq_map[qid]
        qtype = sq.get("QuestionType", "")
        selector = sq.get("Selector", "")
        subselector = sq.get("SubSelector", "")

        # Resolve pipes in QuestionText & static choice labels for warning detection
        if isinstance(sq.get("QuestionText"), str):
            self._resolve_text_pipes(sq["QuestionText"], state, f"{qid}.QuestionText")

        displayed = self._available_choice_ids(sq, state)
        resp = QuestionResponse(displayed_choices=displayed)

        choices = sq.get("Choices")
        if isinstance(choices, dict):
            for cid in displayed:
                cobj = choices.get(cid)
                if isinstance(cobj, dict) and isinstance(cobj.get("Display"), str):
                    self._resolve_text_pipes(cobj["Display"], state, f"{qid}.Choices.{cid}")

        # Forced overrides for deterministic edge probes
        if qid in state.forced_choices:
            forced = [c for c in state.forced_choices[qid] if c in displayed or not displayed]
            resp.selected_choices = forced
            for c in forced:
                resp.choice_texts[c] = state.forced_texts.get(qid, f"other_{c}")
        if qid in state.forced_texts:
            resp.text_value = state.forced_texts[qid]
        if qid in state.forced_matrix:
            resp.matrix_selections = {k: list(v) for k, v in state.forced_matrix[qid].items()}

        if qtype == "MC":
            if not resp.selected_choices and displayed:
                is_multi = selector in {"MAVR", "MAHR", "MACOL", "MSB"}
                if is_multi:
                    exclusives = [
                        c for c in displayed
                        if isinstance(choices, dict) and isinstance(choices.get(c), dict) and choices[c].get("ExclusiveAnswer")
                    ]
                    non_excl = [c for c in displayed if c not in exclusives]
                    # Occasionally pick exclusive choice, else 1..min(3, len(non_excl)) choices
                    if exclusives and (not non_excl or self.rng.random() < 0.15):
                        resp.selected_choices = [self.rng.choice(exclusives)]
                    else:
                        pool = non_excl or displayed
                        val_s = (sq.get("Validation") or {}).get("Settings") or {}
                        min_c = _parse_int(val_s.get("MinChoices"), 1)
                        max_c = _parse_int(val_s.get("MaxChoices"), min(len(pool), 3))
                        min_c = max(1, min(min_c, len(pool)))
                        max_c = max(min_c, min(max_c, len(pool)))
                        k = self.rng.randint(min_c, max_c)
                        resp.selected_choices = self.rng.sample(pool, k)
                else:
                    resp.selected_choices = [self.rng.choice(displayed)]

            # Populate text entry for any selected choice with TextEntry
            if isinstance(choices, dict):
                for cid in resp.selected_choices:
                    cobj = choices.get(cid)
                    if isinstance(cobj, dict) and cobj.get("TextEntry") in {"true", True, "on"}:
                        resp.choice_texts.setdefault(cid, f"custom_entry_{cid}")

        elif qtype == "TE":
            if selector == "FORM" and isinstance(choices, dict):
                for cid in displayed:
                    resp.choice_texts.setdefault(cid, f"form_val_{cid}")
                resp.text_value = " ".join(resp.choice_texts.values())
            elif not resp.text_value:
                val_s = (sq.get("Validation") or {}).get("Settings") or {}
                vtype = val_s.get("Type")
                ctype = val_s.get("ContentType")
                if vtype == "ContentType" and ctype == "ValidNumber":
                    vn = val_s.get("ValidNumber") or {}
                    lo = _parse_int(vn.get("Min"), 1)
                    hi = _parse_int(vn.get("Max"), max(lo + 50, 100))
                    if hi < lo:
                        hi = lo
                    resp.text_value = str(self.rng.randint(lo, hi))
                elif vtype == "ContentType" and ctype == "ValidEmail":
                    resp.text_value = f"respondent{self.rng.randint(1, 999)}@example.com"
                elif vtype == "MinChar":
                    mc = _parse_int(val_s.get("MinChars"), 10)
                    mc = max(1, min(mc, 1000))
                    resp.text_value = ("sample response text " * ((mc // 20) + 2))[: max(mc + 2, 12)]
                else:
                    resp.text_value = f"sample_text_{self.rng.randint(1, 100)}"

        elif qtype == "Matrix":
            answers = sq.get("Answers")
            is_profile = selector == "Profile"
            if not resp.matrix_selections:
                if selector == "MaxDiff" and len(displayed) >= 2 and isinstance(answers, dict):
                    col_keys = [str(k) for k in answers.keys()]
                    if len(col_keys) >= 2:
                        chosen_rows = self.rng.sample(displayed, 2)
                        resp.matrix_selections[chosen_rows[0]] = [col_keys[0]]
                        resp.matrix_selections[chosen_rows[1]] = [col_keys[1]]
                else:
                    for row_id in displayed:
                        if is_profile and isinstance(answers, dict) and isinstance(answers.get(row_id), dict):
                            col_pool = [str(k) for k in answers[row_id].keys()]
                        elif isinstance(answers, dict):
                            col_pool = [
                                str(ak) for ak, aobj in answers.items()
                                if not (isinstance(aobj, dict) and isinstance(aobj.get("DisplayLogic"), dict)
                                        and not self.eval_boolean_expression(aobj["DisplayLogic"], state))
                            ]
                        else:
                            col_pool = ["1"]
                        if not col_pool:
                            continue
                        if subselector == "MultipleAnswer":
                            k = self.rng.randint(1, min(len(col_pool), 2))
                            resp.matrix_selections[row_id] = self.rng.sample(col_pool, k)
                        else:
                            resp.matrix_selections[row_id] = [self.rng.choice(col_pool)]

        elif qtype in {"Slider", "CS"}:
            cfg = sq.get("Configuration") or {}
            lo = _parse_int(cfg.get("CSSliderMin"), 0)
            hi = _parse_int(cfg.get("CSSliderMax"), 100)
            if qtype == "CS" and displayed:
                val_s = (sq.get("Validation") or {}).get("Settings") or {}
                total = _parse_int(val_s.get("ChoiceTotal"), 100)
                rem = total
                for i, cid in enumerate(displayed):
                    if i == len(displayed) - 1:
                        resp.numeric_values[cid] = float(rem)
                    else:
                        part = self.rng.randint(0, max(0, rem))
                        resp.numeric_values[cid] = float(part)
                        rem -= part
            else:
                for cid in displayed:
                    resp.numeric_values[cid] = float(self.rng.randint(lo, max(lo, hi)))

        elif qtype == "RO":
            shuffled = list(displayed)
            self.rng.shuffle(shuffled)
            resp.selected_choices = shuffled

        return resp

    # ------------------------------------------------------------------
    # Block execution (RandomizeQuestions, Loop & Merge, DisplayLogic, SkipLogic)
    # ------------------------------------------------------------------
    def _select_block_elements(self, blk: Dict[str, Any]) -> List[Dict[str, Any]]:
        raw_elems = [
            be for be in (blk.get("BlockElements") or [])
            if isinstance(be, dict) and be.get("Type") == "Question"
        ]
        by_qid = {str(be.get("QuestionID")): be for be in raw_elems if be.get("QuestionID")}

        opts = blk.get("Options") or {}
        rq = opts.get("RandomizeQuestions", "false")
        rand_cfg = opts.get("Randomization") or {}
        adv = rand_cfg.get("Advanced") if isinstance(rand_cfg, dict) else {}
        if not isinstance(adv, dict):
            adv = {}

        if rq == "RandomWithXPerPage":
            shuffled = list(raw_elems)
            self.rng.shuffle(shuffled)
            return shuffled

        if rq == "RandomWithOnlyX":
            k = _parse_int(adv.get("TotalRandSubset"), len(raw_elems))
            k = max(0, min(k, len(raw_elems)))
            return self.rng.sample(raw_elems, k)

        if rq == "Advanced":
            fixed_order = adv.get("FixedOrder") or []
            rand_all = [q for q in (adv.get("RandomizeAll") or []) if q in by_qid]
            rand_sub = [q for q in (adv.get("RandomSubSet") or []) if q in by_qid]
            k_sub = _parse_int(adv.get("TotalRandSubset"), len(rand_sub))
            k_sub = max(0, min(k_sub, len(rand_sub)))

            self.rng.shuffle(rand_all)
            chosen_sub = self.rng.sample(rand_sub, k_sub) if k_sub > 0 else []
            all_iter = iter(rand_all)
            sub_iter = iter(chosen_sub)

            result: List[Dict[str, Any]] = []
            for slot in fixed_order:
                if slot == "{~Randomized~}":
                    nxt = next(all_iter, None)
                    if nxt and nxt in by_qid:
                        result.append(by_qid[nxt])
                elif slot == "{~SubSet~}":
                    nxt = next(sub_iter, None)
                    if nxt and nxt in by_qid:
                        result.append(by_qid[nxt])
                elif slot in by_qid:
                    result.append(by_qid[slot])
            return result if result else raw_elems

        return raw_elems

    def _build_loop_rows(self, blk: Dict[str, Any], state: RespondentState) -> Optional[List[Tuple[str, Dict[str, str]]]]:
        opts = blk.get("Options") or {}
        looping = opts.get("Looping")
        if looping not in {"Static", "Question"}:
            return None

        lopts = opts.get("LoopingOptions") or {}
        rows: List[Tuple[str, Dict[str, str]]] = []
        static_map = lopts.get("Static") if isinstance(lopts.get("Static"), dict) else {}

        if looping == "Static":
            for rk in sorted(static_map.keys(), key=lambda x: int(x) if str(x).isdigit() else 0):
                row_vals = static_map[rk]
                if isinstance(row_vals, dict):
                    rows.append((str(rk), {str(ck): str(cv) for ck, cv in row_vals.items()}))
        elif looping == "Question":
            src_qid = str(lopts.get("QID", ""))
            loc = str(lopts.get("ChoiceGroupLocator") or lopts.get("Locator") or "")
            src_resp = state.responses.get(src_qid)
            if src_resp is not None:
                if "SelectedChoices" in loc:
                    ids = list(src_resp.selected_choices)
                elif "UnselectedChoices" in loc:
                    ids = [c for c in src_resp.displayed_choices if c not in src_resp.selected_choices]
                elif "NotDisplayedChoices" in loc:
                    ids = [c for c in self._all_static_choice_ids(src_qid) if c not in src_resp.displayed_choices]
                elif "DisplayedChoices" in loc:
                    ids = list(src_resp.displayed_choices)
                else:
                    ids = list(src_resp.displayed_choices)
                for cid in ids:
                    f1 = (
                        src_resp.choice_texts.get(cid)
                        if ("TextEntry" in loc and cid in src_resp.choice_texts)
                        else self._choice_display(src_qid, cid, state)
                    )
                    fields = {"1": str(f1)}
                    if cid in static_map and isinstance(static_map[cid], dict):
                        for ck, cv in static_map[cid].items():
                            fields[str(ck)] = str(cv)
                    rows.append((str(cid), fields))

        lrand = lopts.get("Randomization", "None")
        if lrand == "All":
            self.rng.shuffle(rows)
        elif lrand == "Subset":
            k = _parse_int(lopts.get("TotalRandSubset"), len(rows))
            k = max(0, min(k, len(rows)))
            rows = self.rng.sample(rows, k) if rows else []

        return rows

    def _run_block_once(self, blk: Dict[str, Any], state: RespondentState) -> None:
        elements = self._select_block_elements(blk)
        idx = 0
        while idx < len(elements):
            if state.terminated:
                return
            be = elements[idx]
            qid = str(be.get("QuestionID", ""))
            sq = self.sq_map.get(qid)
            if sq is None:
                idx += 1
                continue

            # Evaluate cross-page DisplayLogic and InPageDisplayLogic
            if isinstance(sq.get("DisplayLogic"), dict):
                if not self.eval_boolean_expression(sq["DisplayLogic"], state):
                    idx += 1
                    continue
            if isinstance(sq.get("InPageDisplayLogic"), dict):
                if not self.eval_boolean_expression(sq["InPageDisplayLogic"], state):
                    idx += 1
                    continue

            state.visited_questions.add(qid)
            resp = self._answer_question(qid, state)
            state.responses[qid] = resp

            # Evaluate SkipLogic (implicit OR across rules)
            skip_dest: Optional[str] = None
            skip_list = be.get("SkipLogic")
            if isinstance(skip_list, list):
                for sk in skip_list:
                    if not isinstance(sk, dict):
                        continue
                    fake_expr = {
                        "LogicType": "Question",
                        "QuestionID": sk.get("QuestionID", qid),
                        "LeftOperand": sk.get("Locator") or sk.get("ChoiceLocator", ""),
                        "ChoiceLocator": sk.get("ChoiceLocator", ""),
                        "Operator": sk.get("Condition", "Selected"),
                        "RightOperand": sk.get("RightOperand"),
                    }
                    if self._eval_expression(fake_expr, state):
                        skip_dest = str(sk.get("SkipToDestination", ""))
                        break

            if skip_dest == "ENDOFBLOCK":
                return
            if skip_dest == "ENDOFSURVEY":
                state.terminated = True
                return
            if skip_dest and skip_dest in self.sq_map:
                # Jump forward to matching QID in this block
                jumped = False
                for nxt_i in range(idx + 1, len(elements)):
                    if elements[nxt_i].get("QuestionID") == skip_dest:
                        idx = nxt_i
                        jumped = True
                        break
                if jumped:
                    continue
            idx += 1

    def _run_block(self, block_id: str, state: RespondentState) -> None:
        blk = self.blocks.get(block_id)
        if blk is None:
            return
        state.visited_blocks.add(block_id)

        loop_rows = self._build_loop_rows(blk, state)
        if loop_rows is None:
            self._run_block_once(blk, state)
        else:
            prev_ctx = (state.loop_block_id, state.loop_number, state.loop_total, state.loop_row_id, state.loop_fields)
            state.loop_block_id = block_id
            state.loop_total = len(loop_rows)
            for lnum, (row_id, fields) in enumerate(loop_rows, start=1):
                if state.terminated:
                    break
                state.loop_number = lnum
                state.loop_row_id = row_id
                state.loop_fields = fields
                self._run_block_once(blk, state)
            (state.loop_block_id, state.loop_number, state.loop_total, state.loop_row_id, state.loop_fields) = prev_ctx

    # ------------------------------------------------------------------
    # Survey Flow (FL) execution
    # ------------------------------------------------------------------
    def _pick_randomizer_children(
        self,
        node: Dict[str, Any],
        record_counts: bool,
    ) -> List[Dict[str, Any]]:
        fid = str(node.get("FlowID", "FL_rand"))
        children = [ch for ch in (node.get("Flow") or []) if isinstance(ch, dict)]
        if not children:
            return []
        subset = _parse_int(node.get("SubSet"), 1)
        subset = max(1, min(subset, len(children)))
        even = bool(node.get("EvenPresentation")) and str(node.get("EvenPresentation")).lower() != "false"

        if even and fid in self.randomizer_counts and record_counts:
            counts = self.randomizer_counts[fid]
            chosen: List[Dict[str, Any]] = []
            remaining = list(children)
            for _ in range(subset):
                min_c = min(counts.get(str(c.get("FlowID", "")), 0) for c in remaining)
                bucket = [c for c in remaining if counts.get(str(c.get("FlowID", "")), 0) == min_c]
                pick = self.rng.choice(bucket)
                chosen.append(pick)
                remaining.remove(pick)
                cfid = str(pick.get("FlowID", ""))
                counts[cfid] = counts.get(cfid, 0) + 1
            return chosen

        chosen = self.rng.sample(children, subset)
        if record_counts and fid in self.randomizer_counts:
            counts = self.randomizer_counts[fid]
            for pick in chosen:
                cfid = str(pick.get("FlowID", ""))
                counts[cfid] = counts.get(cfid, 0) + 1
        return chosen

    def _run_flow_node(self, node: Any, state: RespondentState, record_counts: bool, depth: int = 0) -> None:
        if depth > MAX_WALK_DEPTH or state.terminated or not isinstance(node, dict):
            return
        ntype = node.get("Type")

        if ntype in {"Root", "Group", "TableOfContents"}:
            for child in node.get("Flow") or []:
                self._run_flow_node(child, state, record_counts, depth + 1)
                if state.terminated:
                    return

        elif ntype in {"Block", "Standard"}:
            bid = node.get("ID")
            if isinstance(bid, str):
                self._run_block(bid, state)

        elif ntype == "EmbeddedData":
            for ed in node.get("EmbeddedData") or []:
                if not isinstance(ed, dict):
                    continue
                fname = ed.get("Field")
                if not isinstance(fname, str) or not fname:
                    continue
                state.declared_embedded.add(fname)
                if "Value" in ed and ed["Value"] is not None:
                    resolved = self._resolve_text_pipes(str(ed["Value"]), state, f"{node.get('FlowID')}.EmbeddedData.{fname}")
                    state.embedded[fname] = resolved
                elif ed.get("Type") == "Recipient":
                    # Simulate URL parameter value on recipient fields
                    state.embedded.setdefault(fname, f"url_{fname}_{self.rng.randint(1000, 9999)}")
                else:
                    state.embedded.setdefault(fname, "")

        elif ntype == "Branch":
            if self.eval_boolean_expression(node.get("BranchLogic"), state):
                for child in node.get("Flow") or []:
                    self._run_flow_node(child, state, record_counts, depth + 1)
                    if state.terminated:
                        return

        elif ntype == "BlockRandomizer":
            chosen = self._pick_randomizer_children(node, record_counts=record_counts)
            for child in chosen:
                self._run_flow_node(child, state, record_counts, depth + 1)
                if state.terminated:
                    return

        elif ntype == "EndSurvey":
            opts = node.get("Options") or {}
            if isinstance(opts, dict):
                if opts.get("Screenout") == "Yes":
                    state.screened_out = True
                if isinstance(opts.get("EOSRedirectURL"), str):
                    self._resolve_text_pipes(opts["EOSRedirectURL"], state, f"{node.get('FlowID')}.EOSRedirectURL")
            state.terminated = True

    # ------------------------------------------------------------------
    # Deterministic edge-case probe extraction (covers rare text/logic paths)
    # ------------------------------------------------------------------
    def _extract_edge_profiles(self) -> List[Dict[str, Any]]:
        """Derive simple targeted answer profiles from BranchLogic / DisplayLogic / SkipLogic."""
        profiles: List[Dict[str, Any]] = []

        def _collect_from_logic(logic: Any, depth: int = 0) -> None:
            if depth > MAX_WALK_DEPTH or not isinstance(logic, dict):
                return
            for k, v in logic.items():
                if not isinstance(v, dict):
                    continue
                if v.get("Type") == "Expression" or "LogicType" in v:
                    if v.get("LogicType") == "Question":
                        qid = str(v.get("QuestionID", "")).split("#", 1)[0]
                        loc = str(v.get("LeftOperand") or v.get("ChoiceLocator") or "")
                        op = str(v.get("Operator", ""))
                        ro = v.get("RightOperand")
                        m = LOCATOR_Q_RE.match(loc)
                        if m:
                            parts = m.group(3).split("/")
                            if parts[0] == "SelectableChoice" and len(parts) == 2 and op == "Selected":
                                profiles.append({"choices": {qid: [parts[1]]}})
                            elif parts[0] == "SelectableChoice" and len(parts) >= 3 and op == "Selected":
                                profiles.append({"matrix": {qid: {parts[1]: [parts[2]]}}})
                            elif parts[0] == "ChoiceTextEntryValue" and ro is not None and op in {"EqualTo", "Contains"}:
                                profiles.append({"texts": {qid: str(ro)}})
                else:
                    _collect_from_logic(v, depth + 1)

        def _walk_fl(node: Any, depth: int = 0) -> None:
            if depth > MAX_WALK_DEPTH or not isinstance(node, dict):
                return
            if node.get("Type") == "Branch":
                _collect_from_logic(node.get("BranchLogic"))
            for ch in node.get("Flow") or []:
                _walk_fl(ch, depth + 1)

        _walk_fl(self.fl_root)
        for sq in self.sq_map.values():
            _collect_from_logic(sq.get("DisplayLogic"))
            _collect_from_logic(sq.get("InPageDisplayLogic"))

        # Deduplicate profiles
        seen: Set[str] = set()
        unique: List[Dict[str, Any]] = []
        for p in profiles:
            key = json.dumps(p, sort_keys=True)
            if key not in seen:
                seen.add(key)
                unique.append(p)
        return unique[:30]

    def run(self, runs: int = 200) -> Dict[str, Any]:
        completed = 0
        screened_out = 0
        all_visited_blocks: Set[str] = set()
        all_visited_questions: Set[str] = set()

        # 1. Monte Carlo runs
        for _ in range(runs):
            state = RespondentState(
                device=self.rng.choice(["desktop", "desktop", "mobile", "iphone", "android"])
            )
            self._run_flow_node(self.fl_root, state, record_counts=True)
            if state.screened_out:
                screened_out += 1
            else:
                completed += 1
            all_visited_blocks.update(state.visited_blocks)
            all_visited_questions.update(state.visited_questions)

        # 2. Deterministic edge-case probes (do not skew MC counts or randomizer_counts)
        for prof in self._extract_edge_profiles():
            state = RespondentState(
                device="desktop",
                forced_choices=prof.get("choices", {}),
                forced_texts=prof.get("texts", {}),
                forced_matrix=prof.get("matrix", {}),
            )
            self._run_flow_node(self.fl_root, state, record_counts=False)
            all_visited_blocks.update(state.visited_blocks)
            all_visited_questions.update(state.visited_questions)

        unreachable_blocks = sorted(self.active_block_ids - all_visited_blocks)
        unreachable_questions = sorted(self.active_qids - all_visited_questions)

        return {
            "runs": runs,
            "completed": completed,
            "screened_out": screened_out,
            "unreachable_blocks": unreachable_blocks,
            "unreachable_questions": unreachable_questions,
            "randomizer_counts": self.randomizer_counts,
            "piped_text_warnings": sorted(self.piped_text_warnings),
        }


def simulate_qsf(qsf: dict, runs: int = 200, seed: int = 42) -> dict:
    """Simulate `runs` synthetic respondents on a parsed QSF dict."""
    sim = QSFSimulator(qsf, seed=seed)
    return sim.run(runs=runs)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline symbolic & Monte Carlo respondent simulator for Qualtrics .qsf files."
    )
    parser.add_argument("qsf_file", help="Path to .qsf file to simulate")
    parser.add_argument("--runs", type=int, default=200, help="Number of Monte Carlo runs (default: 200)")
    parser.add_argument("--seed", type=int, default=42, help="PRNG seed (default: 42)")
    parser.add_argument("--json", action="store_true", help="Output simulation report as JSON")
    args = parser.parse_args(argv)

    path = Path(args.qsf_file)
    try:
        qsf = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"ERROR: Could not load QSF '{path}': {exc}", file=sys.stderr)
        return 1

    if not isinstance(qsf, dict):
        print(
            f"ERROR: QSF file '{path}' must contain a JSON object at root, got {type(qsf).__name__}.",
            file=sys.stderr,
        )
        return 1

    result = simulate_qsf(qsf, runs=args.runs, seed=args.seed)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"QSF Simulation Report — {path.name} (runs={result['runs']}, seed={args.seed})")
        print(f"  Completed:    {result['completed']}")
        print(f"  Screened out: {result['screened_out']}")
        print(f"  Unreachable blocks ({len(result['unreachable_blocks'])}): {result['unreachable_blocks']}")
        print(f"  Unreachable questions ({len(result['unreachable_questions'])}): {result['unreachable_questions']}")
        if result["randomizer_counts"]:
            print("  Randomizer arm counts:")
            for rfid, arms in result["randomizer_counts"].items():
                arm_str = ", ".join(f"{k}={v}" for k, v in arms.items())
                print(f"    {rfid}: {arm_str}")
        if result["piped_text_warnings"]:
            print(f"  Piped text warnings ({len(result['piped_text_warnings'])}):")
            for w in result["piped_text_warnings"]:
                print(f"    - {w}")
        else:
            print("  Piped text warnings: 0")

    return 0


if __name__ == "__main__":
    sys.exit(main())
