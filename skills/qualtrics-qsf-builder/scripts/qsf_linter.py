#!/usr/bin/env python3
"""Standalone hard-gate static linter for Qualtrics .qsf files.

Zero-dependency Python 3.9+ standard library implementation.
Enforces live-verified Qualtrics QSF structural, logic, counter, tier,
layout, and methodological rules across Categories A through F.

CLI:
    python3 qsf_linter.py <file.qsf> [--tier free|enterprise] [--layout classic|simple] [--json] [--strict]

Importable API:
    from qsf_linter import LintIssue, lint_qsf
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple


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
    clean_text,
    iter_blocks,
)


@dataclass
class LintIssue:
    code: str          # e.g., "A1", "B1", "C3", "D5", "E1", "F1"
    severity: str      # "FATAL" | "WARNING"
    path: str
    message: str


SURVEY_ENTRY_KEYS: Set[str] = {
    "SurveyID",
    "SurveyName",
    "SurveyDescription",
    "SurveyOwnerID",
    "SurveyBrandID",
    "DivisionID",
    "SurveyLanguage",
    "SurveyActiveResponseSet",
    "SurveyStatus",
    "SurveyStartDate",
    "SurveyExpirationDate",
    "SurveyCreationDate",
    "CreatorID",
    "LastModified",
    "LastAccessed",
    "LastActivated",
    "Deleted",
}

REQUIRED_ELEMENTS: Set[str] = {"BL", "FL", "PROJ", "QC", "RS", "SCO", "SO", "STAT"}
INVALID_INVENTED_ELEMENTS: Set[str] = {"ED", "SV", "Q"}

SO_STR_BOOL_FIELDS: Set[str] = {
    "BackButton",
    "SaveAndContinue",
    "BallotBoxStuffingPrevention",
    "SecureResponseFiles",
    "RecaptchaV3",
    "RelevantID",
    "ShowExportTags",
    "CollectGeoLocation",
    "EmailThankYou",
    "ValidateMessage",
    "Autofocus",
    "Autoadvance",
    "AutoadvancePages",
}

SO_YES_NO_FIELDS: Set[str] = {
    "NoIndex",
    "AnonymizeResponse",
    "PasswordProtection",
    "RefererCheck",
    "ResponseSummary",
}

SO_JSON_BOOL_FIELDS: Set[str] = {
    "ProtectSelectionIds",
    "ConfirmStart",
    "AutoConfirmStart",
    "AutoCloseSurvey",
    "PreferJFE",
}

VALID_RANDOMIZE_QUESTIONS: Set[str] = {
    "false",
    "RandomWithXPerPage",
    "RandomWithOnlyX",
    "Advanced",
}

VALID_LOOP_RANDOMIZATION: Set[str] = {"None", "All", "Subset"}

VALID_ED_TYPES: Set[str] = {"Recipient", "Custom", "EmbeddedData"}

VALID_ED_VAR_TYPES: Set[str] = {
    "String",
    "Nominal",
    "MultiValueNominal",
    "Ordinal",
    "Scale",
    "Date",
    "FilterOnly",
    "Filter Only",
}

BAD_OPERATORS: Dict[str, str] = {
    "GreaterThanOrEqualTo": "GreaterThanOrEqual",
    "LessThanOrEqualTo": "LessThanOrEqual",
}

SIMPLE_LAYOUT_INCOMPATIBLE_TYPES: Set[str] = {"HeatMap", "HotSpot", "Highlight", "SS"}

EXCLUSIVE_LABEL_RE = re.compile(
    r"^\s*(none of the above|none of these|none|not applicable|n/?a|prefer not to (say|answer))\s*$",
    re.IGNORECASE,
)

FLOW_ID_RE = re.compile(r"^FL_[1-9]\d*$")
QID_RE = re.compile(r"^QID(\d+)$")
MS_ID_RE = re.compile(r"\bMS_[A-Za-z0-9]{6,}\b")
LOCATOR_Q_RE = re.compile(r"^q://(?:(\d+)_)?(QID\d+(?:#\d+)?)/(.+)$")


def _valid_choice_keys(sq_payload: Dict[str, Any]) -> Optional[Set[str]]:
    """Return valid choice keys for a question, or None if choices are unconstrained."""
    choices = sq_payload.get("Choices")
    if isinstance(choices, dict):
        return {str(k) for k in choices.keys()}
    if isinstance(choices, list):
        if sq_payload.get("QuestionType") == "MC" and sq_payload.get("Selector") == "NPS":
            return {str(i) for i in range(len(choices))}
        # Dynamic carry-forward often stores Choices: []
        if sq_payload.get("DynamicChoices"):
            return None
        return {str(i) for i in range(len(choices))}
    return set()


def _valid_answer_keys(sq_payload: Dict[str, Any], row_key: Optional[str] = None) -> Optional[Set[str]]:
    """Return valid answer/column keys for a Matrix/SBS question."""
    answers = sq_payload.get("Answers")
    if not isinstance(answers, dict):
        return None
    # Matrix/Profile has 2D Answers[rowId][colId]
    if sq_payload.get("QuestionType") == "Matrix" and sq_payload.get("Selector") == "Profile":
        if row_key is not None and isinstance(answers.get(row_key), dict):
            return {str(k) for k in answers[row_key].keys()}
        keys: Set[str] = set()
        for row_val in answers.values():
            if isinstance(row_val, dict):
                keys.update(str(k) for k in row_val.keys())
        return keys
    return {str(k) for k in answers.keys()}


def _check_q_locator(
    locator: str,
    path: str,
    sq_map: Dict[str, Dict[str, Any]],
    issues: List[LintIssue],
) -> None:
    """Validate a q://QIDx/... locator against known questions, choices, and answers."""
    m = LOCATOR_Q_RE.match(locator)
    if not m:
        return
    _loop_prefix, qid_full, rest = m.groups()
    # Handle SBS sub-question locators like QID11#1
    if "#" in qid_full:
        base_qid, sub_idx = qid_full.split("#", 1)
        if base_qid not in sq_map:
            issues.append(LintIssue("E7", "FATAL", path, f"Locator '{locator}' references non-existent question '{base_qid}'."))
            return
        add_qs = sq_map[base_qid].get("AdditionalQuestions")
        if not isinstance(add_qs, dict) or sub_idx not in add_qs:
            issues.append(LintIssue("E7", "FATAL", path, f"Locator '{locator}' references non-existent SBS sub-question '{qid_full}'."))
            return
        target_sq = add_qs[sub_idx]
    else:
        if qid_full not in sq_map:
            issues.append(LintIssue("E7", "FATAL", path, f"Locator '{locator}' references non-existent question '{qid_full}'."))
            return
        target_sq = sq_map[qid_full]

    parts = rest.split("/")
    head = parts[0]

    # Check carry-forward / dynamic choices typo inside any locator
    if "SelectedChoicesEnteredText" in parts:
        issues.append(
            LintIssue(
                "E6",
                "FATAL",
                path,
                f"Locator '{locator}' uses invalid 'SelectedChoicesEnteredText'; use 'SelectedChoicesTextEntry'.",
            )
        )

    has_dynamic = bool(target_sq.get("DynamicChoices"))

    if head == "SelectableChoice" and len(parts) >= 2:
        choice_id = parts[1]
        # Carried-forward dynamic choices use x<id>
        if choice_id.startswith("x") and has_dynamic:
            return
        valid_choices = _valid_choice_keys(target_sq)
        if valid_choices is not None and choice_id not in valid_choices:
            issues.append(
                LintIssue(
                    "E7",
                    "FATAL",
                    path,
                    f"Locator '{locator}' references non-existent choice '{choice_id}' on {qid_full}.",
                )
            )
            return
        if len(parts) >= 3:
            ans_id = parts[2]
            if not (ans_id.startswith("x") and has_dynamic):
                valid_answers = _valid_answer_keys(target_sq, row_key=choice_id)
                if valid_answers is not None and ans_id not in valid_answers:
                    issues.append(
                        LintIssue(
                            "E7",
                            "FATAL",
                            path,
                            f"Locator '{locator}' references non-existent answer/column '{ans_id}' on {qid_full}.",
                        )
                    )
    elif head == "SelectableAnswer" and len(parts) >= 2:
        ans_id = parts[1]
        valid_answers = _valid_answer_keys(target_sq)
        if valid_answers is not None and ans_id not in valid_answers:
            issues.append(
                LintIssue(
                    "E7",
                    "FATAL",
                    path,
                    f"Locator '{locator}' references non-existent answer '{ans_id}' on {qid_full}.",
                )
            )
    elif head in {"ChoiceDescription", "ChoiceTextEntryValue", "ChoiceNumericEntryValue"} and len(parts) >= 2:
        choice_id = parts[1]
        if choice_id.startswith("x") and has_dynamic:
            return
        valid_choices = _valid_choice_keys(target_sq)
        if valid_choices is not None and valid_choices and choice_id not in valid_choices:
            issues.append(
                LintIssue(
                    "E7",
                    "FATAL",
                    path,
                    f"Locator '{locator}' references non-existent choice '{choice_id}' on {qid_full}.",
                )
            )


def _walk_boolean_expression(
    expr_obj: Any,
    path: str,
    context: str,  # "DisplayLogic" | "InPageDisplayLogic" | "BranchLogic" | "CustomValidation" | "Quota"
    sq_map: Dict[str, Dict[str, Any]],
    issues: List[LintIssue],
    referenced_qids: Optional[Set[str]] = None,
    depth: int = 0,
) -> None:
    """Recursively validate a Qualtrics BooleanExpression tree."""
    if depth > MAX_WALK_DEPTH:
        issues.append(
            LintIssue(
                "E1",
                "FATAL",
                path,
                f"BooleanExpression nesting exceeds maximum depth ({MAX_WALK_DEPTH}).",
            )
        )
        return
    if not isinstance(expr_obj, dict):
        return

    # E2: inPage inside DisplayLogic
    if context == "DisplayLogic":
        in_page_val = expr_obj.get("inPage")
        if in_page_val is True or str(in_page_val).lower() == "true":
            issues.append(
                LintIssue(
                    "E2",
                    "FATAL",
                    f"{path}.inPage",
                    "'inPage: true' inside 'DisplayLogic' is silently paginated at runtime; use top-level key 'InPageDisplayLogic' instead.",
                )
            )

    # C6: inPage inside BranchLogic
    if context == "BranchLogic" and "inPage" in expr_obj:
        issues.append(
            LintIssue(
                "C6",
                "FATAL",
                f"{path}.inPage",
                "'BranchLogic' must NOT contain 'inPage' (causes API import failure ESDEF10).",
            )
        )

    # E1: "Conjunction" spelling trap anywhere inside logic dict
    if "Conjunction" in expr_obj:
        issues.append(
            LintIssue(
                "E1",
                "FATAL",
                f"{path}.Conjunction",
                "Misspelled key 'Conjunction' found; Qualtrics strictly requires 'Conjuction' (missing second 'n').",
            )
        )

    # Leaf Expression checks
    if expr_obj.get("Type") == "Expression" or "LogicType" in expr_obj:
        logic_type = expr_obj.get("LogicType")
        left_op = expr_obj.get("LeftOperand")
        operator = expr_obj.get("Operator")

        # E3: EmbeddedData vs EmbeddedField
        if logic_type == "EmbeddedData":
            issues.append(
                LintIssue(
                    "E3",
                    "FATAL",
                    f"{path}.LogicType",
                    "LogicType 'EmbeddedData' is invalid; must be 'EmbeddedField'.",
                )
            )
        if logic_type in {"EmbeddedField", "EmbeddedData"} and isinstance(left_op, str):
            if left_op.startswith("e://Field/") or left_op.startswith("${e://"):
                issues.append(
                    LintIssue(
                        "E3",
                        "FATAL",
                        f"{path}.LeftOperand",
                        f"EmbeddedField LeftOperand '{left_op}' must be the bare field name (no 'e://Field/' prefix).",
                    )
                )

        # E4: GreaterThanOrEqualTo / LessThanOrEqualTo
        if isinstance(operator, str) and operator in BAD_OPERATORS:
            issues.append(
                LintIssue(
                    "E4",
                    "FATAL",
                    f"{path}.Operator",
                    f"Operator '{operator}' is invalid; use '{BAD_OPERATORS[operator]}' (drop 'To').",
                )
            )

        # E5: QuestionIsInLoop boolean instead of "yes"/"no"
        if "QuestionIsInLoop" in expr_obj:
            qil = expr_obj["QuestionIsInLoop"]
            if isinstance(qil, bool) or qil not in {"yes", "no"}:
                issues.append(
                    LintIssue(
                        "E5",
                        "FATAL",
                        f"{path}.QuestionIsInLoop",
                        f"'QuestionIsInLoop' must be string 'yes' or 'no', got {qil!r}.",
                    )
                )

        # Track referenced QIDs & validate q:// locators
        if logic_type == "Question":
            qid_ref = expr_obj.get("QuestionID")
            if not isinstance(qid_ref, str) or not qid_ref.strip():
                issues.append(
                    LintIssue(
                        "E7",
                        "FATAL",
                        f"{path}.QuestionID",
                        f"Question logic expression is missing a valid 'QuestionID' (got {qid_ref!r}).",
                    )
                )
            else:
                base_qid = qid_ref.split("#", 1)[0]
                if referenced_qids is not None:
                    referenced_qids.add(base_qid)
                if base_qid not in sq_map:
                    issues.append(
                        LintIssue(
                            "E7",
                            "FATAL",
                            f"{path}.QuestionID",
                            f"Logic references non-existent QuestionID '{qid_ref}'.",
                        )
                    )
            for loc_key in ("LeftOperand", "ChoiceLocator"):
                loc_val = expr_obj.get(loc_key)
                if isinstance(loc_val, str) and loc_val.startswith("q://"):
                    _check_q_locator(loc_val, f"{path}.{loc_key}", sq_map, issues)
        return

    # Recurse into child dicts (condition sets "0", "1", ... and leaf expressions)
    for k, v in expr_obj.items():
        if isinstance(v, dict):
            _walk_boolean_expression(v, f"{path}.{k}", context, sq_map, issues, referenced_qids, depth + 1)


def _check_pipes_and_math(
    text: str,
    path: str,
    sq_map: Dict[str, Dict[str, Any]],
    declared_ed: Set[str],
    in_looping_block: bool,
    issues: List[LintIssue],
    scoring_cat_ids: Optional[Set[str]] = None,
) -> None:
    """Validate ${q://...}, ${e://Field/...}, ${lm://...}, ${gr://...}, and $e{ ... } in a string."""
    if not text or ("$" not in text):
        return

    # 1. Check $e{ ... } math expressions first
    for m in MATH_EXPR_RE.finditer(text):
        inner = m.group(1)
        # Nested ${...} fails on live links
        if "${" in inner:
            issues.append(
                LintIssue(
                    "E10",
                    "WARNING",
                    path,
                    f"Math expression '$e{{{inner}}}' contains nested '${{...}}'; strip inner '${{}}' for live links.",
                )
            )
        # Missing spaces around operators or parentheses (outside q://... or e://... locators)
        # Strip valid locator paths like q://QID1/SelectedChoicesRecode and e://Field/foo first
        sanitized = re.sub(r"[a-zA-Z]+://[A-Za-z0-9_/#.:-]+", "VAR", inner)
        # Check binary operators +, *, /, ^, , and minus when used as binary operator
        if re.search(r"[^\s][+*/^,]|[+*/^,][^\s]", sanitized):
            issues.append(
                LintIssue(
                    "E10",
                    "WARNING",
                    path,
                    f"Math expression '$e{{{inner}}}' appears to be missing spaces around operators; Qualtrics requires single ASCII spaces between tokens.",
                )
            )
        # Check q:// references inside math expression
        for qm in re.finditer(r"q://(?:(\d+)_)?(QID\d+(?:#\d+)?)/([A-Za-z0-9_/]+)", inner):
            _check_q_locator(qm.group(0), path, sq_map, issues)

    # 2. Check ${q://...} pipes
    for m in PIPE_Q_RE.finditer(text):
        full_loc = f"q://{m.group(1)}/{m.group(2)}"
        _check_q_locator(full_loc, path, sq_map, issues)

    # 3. Check ${lm://...} pipes outside looping block
    if not in_looping_block and PIPE_LM_RE.search(text):
        issues.append(
            LintIssue(
                "E8",
                "WARNING",
                path,
                "Loop & Merge pipe '${lm://...}' used outside a looping block.",
            )
        )

    # 4. Check ${e://Field/x} against declared EmbeddedData
    for m in PIPE_E_RE.finditer(text):
        field_name = m.group(1)
        if field_name not in declared_ed and field_name not in BUILTIN_EMBEDDED_FIELDS:
            issues.append(
                LintIssue(
                    "E9",
                    "WARNING",
                    path,
                    f"Embedded Data pipe '${{e://Field/{field_name}}}' references undeclared field '{field_name}'.",
                )
            )

    # 5. Check ${gr://SC_.../Metric} against SCO ScoringCategories
    if scoring_cat_ids is not None:
        for m in PIPE_GR_RE.finditer(text):
            sc_id, metric = m.group(1), m.group(2)
            if sc_id not in scoring_cat_ids:
                issues.append(
                    LintIssue(
                        "E7",
                        "WARNING",
                        path,
                        f"Scoring pipe '${{gr://{sc_id}/{metric}}}' references unknown scoring category '{sc_id}'.",
                    )
                )


def _iter_strings(obj: Any, path: str, depth: int = 0) -> Iterable[Tuple[str, str]]:
    """Yield (path, string_value) for all strings nested in an object."""
    if depth > MAX_WALK_DEPTH:
        return
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _iter_strings(v, f"{path}.{k}", depth + 1)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _iter_strings(v, f"{path}[{i}]", depth + 1)


def lint_qsf(qsf: dict, tier: str = "free", layout: str = "classic") -> List[LintIssue]:
    """Run all static lint checks on a parsed QSF dict and return LintIssue list."""
    issues: List[LintIssue] = []

    # =========================================================================
    # CATEGORY A: Envelope & Boilerplate
    # =========================================================================
    if not isinstance(qsf, dict):
        issues.append(LintIssue("A1", "FATAL", "$", "Top-level QSF JSON must be an object."))
        return issues

    top_keys = set(qsf.keys())
    if top_keys != {"SurveyEntry", "SurveyElements"}:
        extra = sorted(top_keys - {"SurveyEntry", "SurveyElements"})
        missing = sorted({"SurveyEntry", "SurveyElements"} - top_keys)
        issues.append(
            LintIssue(
                "A1",
                "FATAL",
                "$",
                f"Top-level keys must be exactly {{'SurveyEntry', 'SurveyElements'}} (missing={missing}, extra={extra}).",
            )
        )

    entry = qsf.get("SurveyEntry")
    elements = qsf.get("SurveyElements")

    survey_id: Optional[str] = None
    active_rs: Optional[str] = None
    if not isinstance(entry, dict):
        issues.append(LintIssue("A2", "FATAL", "SurveyEntry", "SurveyEntry must be a JSON object."))
    else:
        entry_keys = set(entry.keys())
        if entry_keys != SURVEY_ENTRY_KEYS:
            missing = sorted(SURVEY_ENTRY_KEYS - entry_keys)
            extra = sorted(entry_keys - SURVEY_ENTRY_KEYS)
            issues.append(
                LintIssue(
                    "A2",
                    "FATAL",
                    "SurveyEntry",
                    f"SurveyEntry must contain the exact 17 PascalCase keys (missing={missing}, extra={extra}).",
                )
            )
        survey_id = entry.get("SurveyID")
        active_rs = entry.get("SurveyActiveResponseSet")

    if not isinstance(elements, list):
        issues.append(LintIssue("A3", "FATAL", "SurveyElements", "SurveyElements must be a list."))
        return issues

    present_element_types: Set[str] = set()
    bl_elem: Optional[Dict[str, Any]] = None
    fl_elem: Optional[Dict[str, Any]] = None
    qc_elem: Optional[Dict[str, Any]] = None
    rs_elem: Optional[Dict[str, Any]] = None
    so_elem: Optional[Dict[str, Any]] = None
    sc_elem: Optional[Dict[str, Any]] = None
    sco_elem: Optional[Dict[str, Any]] = None
    sq_elems: List[Tuple[int, Dict[str, Any]]] = []
    quota_elems: List[Tuple[int, Dict[str, Any]]] = []

    for idx, elem in enumerate(elements):
        epath = f"SurveyElements[{idx}]"
        if not isinstance(elem, dict):
            issues.append(LintIssue("A3", "FATAL", epath, "SurveyElements item must be an object."))
            continue
        etype = elem.get("Element")
        if isinstance(etype, str):
            present_element_types.add(etype)
            if etype in INVALID_INVENTED_ELEMENTS:
                issues.append(
                    LintIssue(
                        "A3",
                        "FATAL",
                        f"{epath}.Element",
                        f"Invalid top-level Element '{etype}'; Qualtrics has no '{etype}' top-level element.",
                    )
                )
        if survey_id and elem.get("SurveyID") != survey_id:
            issues.append(
                LintIssue(
                    "A5",
                    "FATAL",
                    f"{epath}.SurveyID",
                    f"Element SurveyID '{elem.get('SurveyID')}' does not match SurveyEntry.SurveyID '{survey_id}'.",
                )
            )
        if etype == "BL":
            bl_elem = elem
        elif etype == "FL":
            fl_elem = elem
        elif etype == "QC":
            qc_elem = elem
        elif etype == "RS":
            rs_elem = elem
        elif etype == "SO":
            so_elem = elem
        elif etype == "SC":
            sc_elem = elem
        elif etype == "SCO":
            sco_elem = elem
        elif etype == "SQ":
            sq_elems.append((idx, elem))
        elif etype in {"QO", "QG", "QGO"}:
            quota_elems.append((idx, elem))

    missing_req = sorted(REQUIRED_ELEMENTS - present_element_types)
    if missing_req:
        issues.append(
            LintIssue(
                "A3",
                "FATAL",
                "SurveyElements",
                f"Missing required SurveyElements: {missing_req}.",
            )
        )

    if elements:
        last_elem = elements[-1]
        if not isinstance(last_elem, dict) or last_elem.get("Element") != "STAT":
            issues.append(
                LintIssue(
                    "A4",
                    "FATAL",
                    f"SurveyElements[{len(elements) - 1}]",
                    "The 'STAT' element MUST be the last element in SurveyElements.",
                )
            )

    if rs_elem is not None:
        if active_rs and rs_elem.get("PrimaryAttribute") != active_rs:
            issues.append(
                LintIssue(
                    "A6",
                    "FATAL",
                    "RS.PrimaryAttribute",
                    f"RS.PrimaryAttribute '{rs_elem.get('PrimaryAttribute')}' must match SurveyEntry.SurveyActiveResponseSet '{active_rs}'.",
                )
            )
        if rs_elem.get("Payload") is not None:
            issues.append(
                LintIssue(
                    "A6",
                    "FATAL",
                    "RS.Payload",
                    f"RS.Payload must be null (None), got {type(rs_elem.get('Payload')).__name__}.",
                )
            )

    # SO checks (4 boolean encodings, CustomStyles, MS_ IDs, Skin brandingId)
    if so_elem is not None and isinstance(so_elem.get("Payload"), dict):
        so = so_elem["Payload"]
        for k in SO_STR_BOOL_FIELDS:
            if k in so and so[k] is not None:
                v = so[k]
                if isinstance(v, bool) or v not in {"true", "false"}:
                    issues.append(
                        LintIssue(
                            "A7",
                            "FATAL",
                            f"SO.Payload.{k}",
                            f"SO.{k} must be string 'true' or 'false', got {v!r}.",
                        )
                    )
        for k in SO_YES_NO_FIELDS:
            if k in so and so[k] is not None:
                v = so[k]
                if isinstance(v, bool) or v not in {"Yes", "No"}:
                    issues.append(
                        LintIssue(
                            "A7",
                            "FATAL",
                            f"SO.Payload.{k}",
                            f"SO.{k} must be string 'Yes' or 'No', got {v!r}.",
                        )
                    )
        for k in SO_JSON_BOOL_FIELDS:
            if k in so and so[k] is not None:
                v = so[k]
                if not isinstance(v, bool):
                    issues.append(
                        LintIssue(
                            "A7",
                            "FATAL",
                            f"SO.Payload.{k}",
                            f"SO.{k} must be a JSON boolean (true/false), got {v!r}.",
                        )
                    )
        if "NewScoring" in so and so["NewScoring"] is not None:
            ns = so["NewScoring"]
            if isinstance(ns, bool) or ns != 1:
                issues.append(
                    LintIssue(
                        "A7",
                        "FATAL",
                        "SO.Payload.NewScoring",
                        f"SO.NewScoring must be integer 1, got {ns!r}.",
                    )
                )

        # A8: Dangling MS_ IDs in SO
        for spath, sval in _iter_strings(so, "SO.Payload"):
            if MS_ID_RE.search(sval):
                issues.append(
                    LintIssue(
                        "A8",
                        "WARNING",
                        spath,
                        f"Account-specific message library ID '{sval}' is not rewritten on cross-account import.",
                    )
                )

        skin = so.get("Skin")
        if isinstance(skin, dict) and skin.get("brandingId"):
            issues.append(
                LintIssue(
                    "A8",
                    "WARNING",
                    "SO.Payload.Skin.brandingId",
                    f"Tenant-specific Skin.brandingId '{skin.get('brandingId')}' may not resolve in another account; use null for portable QSF.",
                )
            )

        # A9: SO.CustomStyles silently stripped on QSF import
        if "CustomStyles" in so and so["CustomStyles"]:
            issues.append(
                LintIssue(
                    "A9",
                    "WARNING",
                    "SO.Payload.CustomStyles",
                    "SO.CustomStyles is silently stripped by Qualtrics's .qsf importer; apply custom CSS via Look & Feel UI or Header if needed.",
                )
            )

    # =========================================================================
    # Pre-index SQ elements (needed by BL, FL, Logic, and SQ checks)
    # =========================================================================
    sq_map: Dict[str, Dict[str, Any]] = {}
    max_qid_num = 0
    for idx, elem in sq_elems:
        epath = f"SurveyElements[{idx}]"
        pa = elem.get("PrimaryAttribute")
        payload = elem.get("Payload")
        if not isinstance(payload, dict):
            issues.append(LintIssue("D1", "FATAL", f"{epath}.Payload", "SQ Payload must be a JSON object."))
            continue
        qid = payload.get("QuestionID")
        if not isinstance(pa, str) or not isinstance(qid, str) or pa != qid:
            issues.append(
                LintIssue(
                    "D1",
                    "FATAL",
                    f"{epath}",
                    f"SQ PrimaryAttribute '{pa}' must match Payload.QuestionID '{qid}'.",
                )
            )
        if isinstance(qid, str):
            qm = QID_RE.match(qid)
            if not qm:
                issues.append(
                    LintIssue("D1", "FATAL", f"{epath}.Payload.QuestionID", f"Invalid QuestionID '{qid}'; expected QID<n>.")
                )
            else:
                max_qid_num = max(max_qid_num, int(qm.group(1)))
            if qid in sq_map:
                issues.append(
                    LintIssue("D1", "FATAL", f"{epath}.Payload.QuestionID", f"Duplicate SQ QuestionID '{qid}'.")
                )
            sq_map[qid] = payload

    # =========================================================================
    # CATEGORY B: Blocks (BL)
    # =========================================================================
    blocks_by_id: Dict[str, Dict[str, Any]] = {}
    trash_block_ids: Set[str] = set()
    active_block_ids: Set[str] = set()
    looping_block_ids: Set[str] = set()
    qid_to_block: Dict[str, str] = {}
    qid_position_in_block: Dict[str, Tuple[str, int, int]] = {}  # qid -> (block_id, page_idx, elem_idx)

    if bl_elem is not None:
        bl_payload = bl_elem.get("Payload")
        if isinstance(bl_payload, list):
            issues.append(
                LintIssue(
                    "B1",
                    "WARNING",
                    "BL.Payload",
                    "BL.Payload is a JSON array; prefer keyed object {'0': {...}, '1': {...}} for 2026 Qualtrics import compatibility.",
                )
            )
        elif not isinstance(bl_payload, dict):
            issues.append(
                LintIssue(
                    "B1",
                    "FATAL",
                    "BL.Payload",
                    f"BL.Payload must be a keyed dict (or list), got {type(bl_payload).__name__}.",
                )
            )

        block_entries = list(iter_blocks(bl_payload))
        for bkey, blk in block_entries:
            bpath = f"BL.Payload[{bkey}]"
            bid = blk.get("ID")
            btype = blk.get("Type")
            if isinstance(bid, str):
                blocks_by_id[bid] = blk
                if btype == "Trash":
                    trash_block_ids.add(bid)
                else:
                    active_block_ids.add(bid)
            if btype == "Standard" and not isinstance(blk.get("SubType"), str):
                issues.append(
                    LintIssue(
                        "C11",
                        "FATAL",
                        f"{bpath}.SubType",
                        f"Standard block '{bid}' must include string key 'SubType' (typically \"\"), got {blk.get('SubType')!r}.",
                    )
                )

            # Check BlockElements
            be_list = blk.get("BlockElements")
            if not isinstance(be_list, list):
                be_list = []

            block_qids: Set[str] = set()
            page_idx = 0
            for j, be in enumerate(be_list):
                if not isinstance(be, dict):
                    continue
                if be.get("Type") == "Page Break":
                    page_idx += 1
                    continue
                if be.get("Type") == "Question":
                    qid = be.get("QuestionID")
                    if not isinstance(qid, str) or qid not in sq_map:
                        issues.append(
                            LintIssue(
                                "B4",
                                "FATAL",
                                f"{bpath}.BlockElements[{j}].QuestionID",
                                f"Block '{bid}' references non-existent QuestionID '{qid}'.",
                            )
                        )
                    else:
                        if qid in qid_to_block:
                            issues.append(
                                LintIssue(
                                    "B4",
                                    "FATAL",
                                    f"{bpath}.BlockElements[{j}].QuestionID",
                                    f"Duplicate placement of '{qid}' in block '{bid}' (already in '{qid_to_block[qid]}').",
                                )
                            )
                        else:
                            qid_to_block[qid] = str(bid)
                            qid_position_in_block[qid] = (str(bid), page_idx, j)
                        block_qids.add(qid)

            # Validate SkipLogic after collecting block_qids
            for j, be in enumerate(be_list):
                if not isinstance(be, dict) or "SkipLogic" not in be:
                    continue
                parent_qid = be.get("QuestionID")
                skip_list = be.get("SkipLogic")
                if not isinstance(skip_list, list):
                    issues.append(
                        LintIssue(
                            "B6",
                            "FATAL",
                            f"{bpath}.BlockElements[{j}].SkipLogic",
                            "SkipLogic must be a JSON array.",
                        )
                    )
                    continue
                for s_idx, sk in enumerate(skip_list):
                    spath = f"{bpath}.BlockElements[{j}].SkipLogic[{s_idx}]"
                    if not isinstance(sk, dict):
                        issues.append(LintIssue("B6", "FATAL", spath, "SkipLogic item must be an object."))
                        continue
                    sk_qid = sk.get("QuestionID")
                    if not sk_qid or sk_qid != parent_qid:
                        issues.append(
                            LintIssue(
                                "B6",
                                "FATAL",
                                f"{spath}.QuestionID",
                                f"SkipLogic item MUST contain 'QuestionID' matching parent '{parent_qid}' (got {sk_qid!r}); omitting it fails import with ESDEF10.",
                            )
                        )
                    dest = sk.get("SkipToDestination")
                    if dest not in {"ENDOFBLOCK", "ENDOFSURVEY"} and dest not in block_qids:
                        issues.append(
                            LintIssue(
                                "B7",
                                "FATAL",
                                f"{spath}.SkipToDestination",
                                f"Invalid SkipToDestination '{dest}'; must be 'ENDOFBLOCK', 'ENDOFSURVEY', or an existing QID in block '{bid}'.",
                            )
                        )
                    for loc_key in ("ChoiceLocator", "Locator"):
                        loc_val = sk.get(loc_key)
                        if isinstance(loc_val, str) and loc_val.startswith("q://"):
                            _check_q_locator(loc_val, f"{spath}.{loc_key}", sq_map, issues)

            # Check Block Options
            opts = blk.get("Options")
            if isinstance(opts, dict):
                rq = opts.get("RandomizeQuestions")
                if rq is not None:
                    if isinstance(rq, bool) or rq not in VALID_RANDOMIZE_QUESTIONS:
                        issues.append(
                            LintIssue(
                                "B8",
                                "FATAL",
                                f"{bpath}.Options.RandomizeQuestions",
                                f"Invalid RandomizeQuestions value {rq!r}; must be one of {sorted(VALID_RANDOMIZE_QUESTIONS)} (never 'RandomAll' or 'None').",
                            )
                        )

                rand_cfg = opts.get("Randomization")
                if isinstance(rand_cfg, dict):
                    adv = rand_cfg.get("Advanced")
                    if isinstance(adv, dict) and "EvenPresentation" in adv:
                        issues.append(
                            LintIssue(
                                "B9",
                                "FATAL",
                                f"{bpath}.Options.Randomization.Advanced.EvenPresentation",
                                "'EvenPresentation' must be a sibling of 'Advanced' inside 'Randomization', NOT inside 'Advanced'.",
                            )
                        )

                looping = opts.get("Looping")
                if looping in {"Static", "Question"} and isinstance(bid, str):
                    looping_block_ids.add(bid)

                loop_opts = opts.get("LoopingOptions")
                if isinstance(loop_opts, dict):
                    lrand = loop_opts.get("Randomization")
                    if lrand is not None and lrand not in VALID_LOOP_RANDOMIZATION:
                        issues.append(
                            LintIssue(
                                "B10",
                                "FATAL",
                                f"{bpath}.Options.LoopingOptions.Randomization",
                                f"Invalid LoopingOptions.Randomization {lrand!r}; must be one of {sorted(VALID_LOOP_RANDOMIZATION)}.",
                            )
                        )
                    for lkey in ("ChoiceGroupLocator", "Locator"):
                        lval = loop_opts.get(lkey)
                        if isinstance(lval, str):
                            if "SelectedChoicesEnteredText" in lval:
                                issues.append(
                                    LintIssue(
                                        "B11",
                                        "FATAL",
                                        f"{bpath}.Options.LoopingOptions.{lkey}",
                                        f"LoopingOptions.{lkey} uses invalid 'SelectedChoicesEnteredText'; use 'SelectedChoicesTextEntry'.",
                                    )
                                )
                            elif lval.startswith("q://"):
                                _check_q_locator(lval, f"{bpath}.Options.LoopingOptions.{lkey}", sq_map, issues)
                    if looping == "Question":
                        lq = loop_opts.get("QID")
                        if lq and lq not in sq_map:
                            issues.append(
                                LintIssue(
                                    "E7",
                                    "FATAL",
                                    f"{bpath}.Options.LoopingOptions.QID",
                                    f"Question-driven Loop & Merge references non-existent QID '{lq}'.",
                                )
                            )

        if len(active_block_ids) < 1:
            issues.append(LintIssue("B2", "FATAL", "BL.Payload", "Survey must have at least 1 active (non-Trash) block."))
        if len(trash_block_ids) > 1:
            issues.append(LintIssue("B2", "FATAL", "BL.Payload", f"Survey has {len(trash_block_ids)} Trash blocks; at most 1 is allowed."))

        # B5: Orphaned SQ elements not in any block
        for qid in sq_map:
            if qid not in qid_to_block:
                issues.append(
                    LintIssue(
                        "B5",
                        "FATAL",
                        f"SQ.{qid}",
                        f"Orphaned question '{qid}' is not placed in any block in BL.",
                    )
                )

    # =========================================================================
    # CATEGORY C: Survey Flow (FL)
    # =========================================================================
    declared_ed_fields: Set[str] = set()
    branch_referenced_qids: Set[str] = set()
    screenout_flow_ids: List[str] = []
    scoring_cat_ids: Set[str] = set()
    if sco_elem is not None and isinstance(sco_elem.get("Payload"), dict):
        for cat in sco_elem["Payload"].get("ScoringCategories") or []:
            if isinstance(cat, dict) and isinstance(cat.get("ID"), str):
                scoring_cat_ids.add(cat["ID"])

    if fl_elem is not None and isinstance(fl_elem.get("Payload"), dict):
        fl_root = fl_elem["Payload"]
        if fl_root.get("Type") != "Root" or fl_root.get("FlowID") != "FL_1":
            issues.append(
                LintIssue(
                    "C1",
                    "FATAL",
                    "FL.Payload",
                    f"FL root must have Type=='Root' and FlowID=='FL_1' (got Type={fl_root.get('Type')!r}, FlowID={fl_root.get('FlowID')!r}).",
                )
            )

        # Pre-pass: collect ALL declared EmbeddedData fields across the whole FL tree
        # so E9 checks do not produce false positives for fields declared in branches/later nodes.
        def _collect_declared_ed(node: Any, depth: int = 0) -> None:
            if depth > MAX_WALK_DEPTH or not isinstance(node, dict):
                return
            if node.get("Type") == "EmbeddedData":
                ed_list = node.get("EmbeddedData")
                if isinstance(ed_list, list):
                    for ed in ed_list:
                        if isinstance(ed, dict):
                            fname = ed.get("Field")
                            if isinstance(fname, str) and fname:
                                declared_ed_fields.add(fname)
            sub_flow = node.get("Flow")
            if isinstance(sub_flow, list):
                for child in sub_flow:
                    _collect_declared_ed(child, depth + 1)

        _collect_declared_ed(fl_root)

        seen_fl_ids: Set[str] = set()
        max_fl_num = 0

        def _walk_flow(node: Any, fpath: str, depth: int = 0) -> None:
            nonlocal max_fl_num
            if depth > MAX_WALK_DEPTH:
                issues.append(
                    LintIssue(
                        "C1",
                        "FATAL",
                        fpath,
                        f"Survey Flow nesting exceeds maximum depth ({MAX_WALK_DEPTH}).",
                    )
                )
                return
            if not isinstance(node, dict):
                return
            fid = node.get("FlowID")
            if not isinstance(fid, str) or not FLOW_ID_RE.match(fid):
                issues.append(
                    LintIssue(
                        "C2",
                        "FATAL",
                        f"{fpath}.FlowID",
                        f"FlowID {fid!r} must match ^FL_[1-9]\\d*$.",
                    )
                )
            else:
                if fid in seen_fl_ids:
                    issues.append(
                        LintIssue("C2", "FATAL", f"{fpath}.FlowID", f"Duplicate FlowID '{fid}' in Survey Flow.")
                    )
                seen_fl_ids.add(fid)
                max_fl_num = max(max_fl_num, int(fid.split("_", 1)[1]))

            ntype = node.get("Type")

            # Block / Standard node
            if ntype in {"Block", "Standard"}:
                bid = node.get("ID")
                if bid in trash_block_ids:
                    issues.append(
                        LintIssue(
                            "B3",
                            "FATAL",
                            f"{fpath}.ID",
                            f"Trash block '{bid}' must NEVER be referenced in Survey Flow.",
                        )
                    )
                elif bid not in active_block_ids:
                    issues.append(
                        LintIssue(
                            "C4",
                            "FATAL",
                            f"{fpath}.ID",
                            f"Survey Flow references non-existent block ID '{bid}'.",
                        )
                    )
                else:
                    # C11: FL Block/Standard vs BL Type/SubType parity
                    blk_obj = blocks_by_id.get(bid, {})
                    blk_type = blk_obj.get("Type")
                    if blk_type == "Default" and ntype == "Standard":
                        issues.append(
                            LintIssue(
                                "C11",
                                "FATAL",
                                f"{fpath}.Type",
                                f"Default block '{bid}' must use FL Type=='Block', not 'Standard'.",
                            )
                        )
                    elif blk_type == "Standard" and ntype == "Block":
                        issues.append(
                            LintIssue(
                                "C11",
                                "WARNING",
                                f"{fpath}.Type",
                                f"Standard block '{bid}' uses FL Type=='Block'; prefer FL Type=='Standard' for Standard blocks.",
                            )
                        )

            # BlockRandomizer
            elif ntype == "BlockRandomizer":
                children = node.get("Flow") if isinstance(node.get("Flow"), list) else []
                subset_raw = node.get("SubSet")
                if isinstance(subset_raw, bool):
                    issues.append(
                        LintIssue(
                            "C5",
                            "FATAL",
                            f"{fpath}.SubSet",
                            f"BlockRandomizer SubSet must be an integer (not boolean), got {subset_raw!r}.",
                        )
                    )
                else:
                    try:
                        subset_int = int(subset_raw)
                    except (TypeError, ValueError):
                        issues.append(
                            LintIssue(
                                "C5",
                                "FATAL",
                                f"{fpath}.SubSet",
                                f"BlockRandomizer SubSet must be an integer, got {subset_raw!r}.",
                            )
                        )
                    else:
                        if not (1 <= subset_int <= len(children)):
                            issues.append(
                                LintIssue(
                                    "C5",
                                    "FATAL",
                                    f"{fpath}.SubSet",
                                    f"BlockRandomizer SubSet ({subset_int}) must satisfy 1 <= SubSet <= len(Flow) ({len(children)}).",
                                )
                            )

            # Branch
            elif ntype == "Branch":
                blogic = node.get("BranchLogic")
                if isinstance(blogic, dict):
                    _walk_boolean_expression(
                        blogic,
                        f"{fpath}.BranchLogic",
                        "BranchLogic",
                        sq_map,
                        issues,
                        referenced_qids=branch_referenced_qids,
                    )

            # EmbeddedData
            elif ntype == "EmbeddedData":
                ed_list = node.get("EmbeddedData")
                if isinstance(ed_list, list):
                    for ei, ed in enumerate(ed_list):
                        if not isinstance(ed, dict):
                            continue
                        edpath = f"{fpath}.EmbeddedData[{ei}]"
                        ed_type = ed.get("Type")
                        if ed_type is not None and ed_type not in VALID_ED_TYPES:
                            issues.append(
                                LintIssue(
                                    "C7",
                                    "FATAL",
                                    f"{edpath}.Type",
                                    f"EmbeddedData.Type {ed_type!r} is invalid; must be one of {sorted(VALID_ED_TYPES)}.",
                                )
                            )
                        vtype = ed.get("VariableType")
                        if vtype is not None and vtype not in VALID_ED_VAR_TYPES:
                            issues.append(
                                LintIssue(
                                    "C8",
                                    "FATAL",
                                    f"{edpath}.VariableType",
                                    f"EmbeddedData.VariableType {vtype!r} is invalid; use official enum {sorted(VALID_ED_VAR_TYPES)} (not 'TextSet', 'Number', or 'MultiValueTextSet').",
                                )
                            )
                        # Check pipes/math inside EmbeddedData.Value against full declared_ed_fields
                        val = ed.get("Value")
                        if isinstance(val, str):
                            _check_pipes_and_math(
                                val,
                                f"{edpath}.Value",
                                sq_map,
                                declared_ed_fields,
                                False,
                                issues,
                                scoring_cat_ids=scoring_cat_ids,
                            )

            # EndSurvey
            elif ntype == "EndSurvey":
                opts = node.get("Options")
                if isinstance(opts, dict):
                    if "Advanced" in opts:
                        adv_val = opts["Advanced"]
                        if isinstance(adv_val, bool) or adv_val not in {"true", "false"}:
                            issues.append(
                                LintIssue(
                                    "C9",
                                    "FATAL",
                                    f"{fpath}.Options.Advanced",
                                    f"EndSurvey Options.Advanced must be string 'true' or 'false' (not boolean), got {adv_val!r}.",
                                )
                            )
                    if opts.get("Screenout") == "Yes" and isinstance(fid, str):
                        screenout_flow_ids.append(fid)
                    if tier == "free" and opts.get("SurveyTermination") == "Redirect":
                        issues.append(
                            LintIssue(
                                "F2",
                                "FATAL",
                                f"{fpath}.Options.SurveyTermination",
                                "EndSurvey SurveyTermination=='Redirect' causes HTTP 500 on later UI edits in free/trial accounts; use 'DefaultMessage' or --tier enterprise.",
                            )
                        )
                    for spath, sval in _iter_strings(opts, f"{fpath}.Options"):
                        if MS_ID_RE.search(sval):
                            issues.append(
                                LintIssue(
                                    "A8",
                                    "WARNING",
                                    spath,
                                    f"Account-specific message library ID '{sval}' in EndSurvey Options is not portable across accounts.",
                                )
                            )

            # Recurse into child Flow
            sub_flow = node.get("Flow")
            if isinstance(sub_flow, list):
                for ci, child in enumerate(sub_flow):
                    _walk_flow(child, f"{fpath}.Flow[{ci}]", depth + 1)

        _walk_flow(fl_root, "FL.Payload")

        # C3: Properties.Count >= max(FL_N)
        props = fl_root.get("Properties")
        count_val = props.get("Count") if isinstance(props, dict) else None
        if isinstance(count_val, bool):
            issues.append(
                LintIssue(
                    "C3",
                    "FATAL",
                    "FL.Payload.Properties.Count",
                    f"FL.Payload.Properties.Count must be an integer >= {max_fl_num} (not boolean), got {count_val!r}.",
                )
            )
        else:
            try:
                count_int = int(count_val)
            except (TypeError, ValueError):
                issues.append(
                    LintIssue(
                        "C3",
                        "FATAL",
                        "FL.Payload.Properties.Count",
                        f"FL.Payload.Properties.Count must be an integer >= {max_fl_num}, got {count_val!r}.",
                    )
                )
            else:
                if count_int < max_fl_num:
                    issues.append(
                        LintIssue(
                            "C3",
                            "FATAL",
                            "FL.Payload.Properties.Count",
                            f"FL.Payload.Properties.Count ({count_int}) is less than max FlowID ({max_fl_num}).",
                        )
                    )

    # C10: Screenout companion SC element
    if screenout_flow_ids:
        if sc_elem is None or not isinstance(sc_elem.get("Payload"), dict):
            issues.append(
                LintIssue(
                    "C10",
                    "WARNING",
                    "SC",
                    f"EndSurvey screenout node(s) {screenout_flow_ids} present without companion top-level Element 'SC' ('Screen-Out').",
                )
            )
        else:
            sc_payload = sc_elem["Payload"]
            missing_sc = [fid for fid in screenout_flow_ids if fid not in sc_payload]
            if missing_sc:
                issues.append(
                    LintIssue(
                        "C10",
                        "WARNING",
                        "SC.Payload",
                        f"SC element is missing counter key(s) for screenout FlowID(s): {missing_sc}.",
                    )
                )

    # =========================================================================
    # CATEGORY D, E, F: Questions (SQ), Counters, Logic, Pipes & Guardrails
    # =========================================================================
    # D2: QC counter
    if qc_elem is not None:
        qc_sa = qc_elem.get("SecondaryAttribute")
        if not isinstance(qc_sa, str) or not qc_sa.isdigit():
            issues.append(
                LintIssue(
                    "D2",
                    "FATAL",
                    "QC.SecondaryAttribute",
                    f"QC.SecondaryAttribute must be a stringified integer >= {max_qid_num}, got {qc_sa!r}.",
                )
            )
        elif int(qc_sa) < max_qid_num:
            issues.append(
                LintIssue(
                    "D2",
                    "FATAL",
                    "QC.SecondaryAttribute",
                    f"QC.SecondaryAttribute ({qc_sa}) is less than max QID number ({max_qid_num}).",
                )
            )

    export_tags_seen: Dict[str, str] = {}

    for idx, elem in sq_elems:
        payload = elem.get("Payload")
        if not isinstance(payload, dict):
            continue
        qid = str(payload.get("QuestionID", f"idx_{idx}"))
        qpath = f"SQ.{qid}"
        qtype = payload.get("QuestionType")
        selector = payload.get("Selector")
        subselector = payload.get("SubSelector")
        block_id = qid_to_block.get(qid)
        in_trash = block_id in trash_block_ids
        in_loop = block_id in looping_block_ids

        # B12: SkipLogic misplaced inside SQ.Payload instead of BL.Payload[k].BlockElements[j]
        if "SkipLogic" in payload:
            issues.append(
                LintIssue(
                    "B12",
                    "FATAL",
                    f"{qpath}.SkipLogic",
                    "SkipLogic must live in BL.Payload[k].BlockElements[j].SkipLogic, NOT inside SQ.Payload.",
                )
            )

        # D3: TE MUST NOT have SubSelector
        if qtype == "TE" and "SubSelector" in payload:
            issues.append(
                LintIssue(
                    "D3",
                    "FATAL",
                    f"{qpath}.SubSelector",
                    "Text Entry ('TE') questions MUST NOT include a 'SubSelector' key (causes ESDEF10 / Error calling service).",
                )
            )

        # D4: QuestionDescription length
        qdesc = payload.get("QuestionDescription")
        if isinstance(qdesc, str):
            if qtype == "TE" and len(qdesc) > 100:
                issues.append(
                    LintIssue(
                        "D4",
                        "FATAL",
                        f"{qpath}.QuestionDescription",
                        f"TE QuestionDescription length ({len(qdesc)}) exceeds 100 chars (causes import failure).",
                    )
                )
            elif len(qdesc) > 80:
                issues.append(
                    LintIssue(
                        "D4",
                        "WARNING",
                        f"{qpath}.QuestionDescription",
                        f"QuestionDescription length ({len(qdesc)}) exceeds recommended 80-char limit.",
                    )
                )

        # D5: Language must be [] or non-empty dict (FATAL on empty {})
        if "Language" in payload:
            lang = payload["Language"]
            if isinstance(lang, dict) and len(lang) == 0:
                issues.append(
                    LintIssue(
                        "D5",
                        "FATAL",
                        f"{qpath}.Language",
                        "SQ.Language must be [] (empty array) or a non-empty dict, NEVER empty {} (triggers ghost-text bug).",
                    )
                )
            elif not isinstance(lang, (list, dict)):
                issues.append(
                    LintIssue(
                        "D5",
                        "FATAL",
                        f"{qpath}.Language",
                        f"SQ.Language must be a list or non-empty dict, got {type(lang).__name__}.",
                    )
                )

        # D6: ChoiceOrder <-> Choices parity
        choices = payload.get("Choices")
        choice_order = payload.get("ChoiceOrder")
        dyn_choices = payload.get("DynamicChoices")
        if isinstance(choices, dict) and choice_order is not None:
            if not isinstance(choice_order, list):
                issues.append(
                    LintIssue("D6", "FATAL", f"{qpath}.ChoiceOrder", "ChoiceOrder must be a list.")
                )
            else:
                choice_keys = {str(k) for k in choices.keys()}
                order_keys = {str(x) for x in choice_order}
                if dyn_choices:
                    # Static keys in ChoiceOrder must exist in Choices (ignore x-prefixed dynamic keys)
                    static_order = {k for k in order_keys if not k.startswith("x")}
                    missing_in_choices = sorted(static_order - choice_keys)
                    if missing_in_choices:
                        issues.append(
                            LintIssue(
                                "D6",
                                "FATAL",
                                f"{qpath}.ChoiceOrder",
                                f"ChoiceOrder contains static keys not present in Choices: {missing_in_choices}.",
                            )
                        )
                else:
                    if choice_keys != order_keys:
                        only_c = sorted(choice_keys - order_keys)
                        only_o = sorted(order_keys - choice_keys)
                        issues.append(
                            LintIssue(
                                "D6",
                                "FATAL",
                                f"{qpath}.ChoiceOrder",
                                f"ChoiceOrder/Choices key mismatch (only in Choices={only_c}, only in ChoiceOrder={only_o}).",
                            )
                        )
        elif isinstance(choices, list) and qtype == "MC" and selector == "NPS" and isinstance(choice_order, list):
            expected = {str(i) for i in range(len(choices))}
            order_keys = {str(x) for x in choice_order}
            if expected != order_keys:
                issues.append(
                    LintIssue(
                        "D6",
                        "FATAL",
                        f"{qpath}.ChoiceOrder",
                        f"NPS ChoiceOrder must match 0..{len(choices) - 1}.",
                    )
                )

        # D7: AnswerOrder <-> Answers parity
        answers = payload.get("Answers")
        answer_order = payload.get("AnswerOrder")
        if isinstance(answers, dict) and answer_order is not None:
            if not isinstance(answer_order, list):
                issues.append(
                    LintIssue("D7", "FATAL", f"{qpath}.AnswerOrder", "AnswerOrder must be a list.")
                )
            elif qtype == "Matrix" and selector == "Profile":
                # 2D Answers[rowId][colId]
                order_keys = {str(x) for x in answer_order}
                all_col_keys: Set[str] = set()
                for row_val in answers.values():
                    if isinstance(row_val, dict):
                        all_col_keys.update(str(k) for k in row_val.keys())
                if all_col_keys and not order_keys.issubset(all_col_keys):
                    issues.append(
                        LintIssue(
                            "D7",
                            "FATAL",
                            f"{qpath}.AnswerOrder",
                            f"Profile Matrix AnswerOrder contains keys not in Answers: {sorted(order_keys - all_col_keys)}.",
                        )
                    )
            else:
                ans_keys = {str(k) for k in answers.keys()}
                order_keys = {str(x) for x in answer_order}
                if ans_keys != order_keys:
                    only_a = sorted(ans_keys - order_keys)
                    only_o = sorted(order_keys - ans_keys)
                    issues.append(
                        LintIssue(
                            "D7",
                            "FATAL",
                            f"{qpath}.AnswerOrder",
                            f"AnswerOrder/Answers key mismatch (only in Answers={only_a}, only in AnswerOrder={only_o}).",
                        )
                    )

        # D8: NextChoiceId and NextAnswerId high-water marks
        next_cid = payload.get("NextChoiceId")
        if isinstance(next_cid, int) and not isinstance(next_cid, bool):
            if isinstance(choices, dict):
                num_keys = [int(k) for k in choices.keys() if str(k).isdigit()]
                if num_keys and next_cid <= max(num_keys):
                    issues.append(
                        LintIssue(
                            "D8",
                            "FATAL",
                            f"{qpath}.NextChoiceId",
                            f"NextChoiceId ({next_cid}) must be strictly greater than max choice key ({max(num_keys)}).",
                        )
                    )
            elif isinstance(choices, list) and qtype == "MC" and selector == "NPS":
                if next_cid < len(choices):
                    issues.append(
                        LintIssue(
                            "D8",
                            "FATAL",
                            f"{qpath}.NextChoiceId",
                            f"NPS NextChoiceId ({next_cid}) must be >= {len(choices)}.",
                        )
                    )

        next_aid = payload.get("NextAnswerId")
        if isinstance(next_aid, int) and not isinstance(next_aid, bool):
            if isinstance(answers, dict) and not (qtype == "Matrix" and selector == "Profile"):
                num_akeys = [int(k) for k in answers.keys() if str(k).isdigit()]
                if num_akeys and next_aid <= max(num_akeys):
                    issues.append(
                        LintIssue(
                            "D8",
                            "FATAL",
                            f"{qpath}.NextAnswerId",
                            f"NextAnswerId ({next_aid}) must be strictly greater than max answer key ({max(num_akeys)}).",
                        )
                    )

        # D9: CustomValidation.Message.subMessageID check + E1..E7 in CustomValidation.Logic
        validation = payload.get("Validation")
        val_settings = validation.get("Settings") if isinstance(validation, dict) else None
        if isinstance(val_settings, dict):
            cv = val_settings.get("CustomValidation")
            if isinstance(cv, dict):
                msg = cv.get("Message")
                if isinstance(msg, dict):
                    if msg.get("subMessageID") == "VE_CUSTOM_VALIDATION_0" and msg.get("libraryID") is None:
                        issues.append(
                            LintIssue(
                                "D9",
                                "FATAL",
                                f"{qpath}.Validation.Settings.CustomValidation.Message.subMessageID",
                                "subMessageID 'VE_CUSTOM_VALIDATION_0' with libraryID=null renders raw '#ValidationErrorCodes...#'; use 'VE_FORCE_RESPONSE'.",
                            )
                        )
                    if isinstance(msg.get("messageID"), str) and MS_ID_RE.search(msg["messageID"]):
                        issues.append(
                            LintIssue(
                                "A8",
                                "WARNING",
                                f"{qpath}.Validation.Settings.CustomValidation.Message.messageID",
                                f"Account-specific message library ID '{msg['messageID']}' is not portable across accounts.",
                            )
                        )
                if isinstance(cv.get("Logic"), dict):
                    _walk_boolean_expression(
                        cv["Logic"],
                        f"{qpath}.Validation.Settings.CustomValidation.Logic",
                        "CustomValidation",
                        sq_map,
                        issues,
                    )

        # D10: Duplicate DataExportTag (among active non-Trash questions)
        if not in_trash:
            det = payload.get("DataExportTag")
            if isinstance(det, str) and det:
                if det in export_tags_seen:
                    issues.append(
                        LintIssue(
                            "D10",
                            "WARNING",
                            f"{qpath}.DataExportTag",
                            f"Duplicate DataExportTag '{det}' (already used by {export_tags_seen[det]}).",
                        )
                    )
                else:
                    export_tags_seen[det] = qid

        # E1..E7: DisplayLogic and InPageDisplayLogic
        if isinstance(payload.get("DisplayLogic"), dict):
            _walk_boolean_expression(
                payload["DisplayLogic"], f"{qpath}.DisplayLogic", "DisplayLogic", sq_map, issues
            )
        if isinstance(payload.get("InPageDisplayLogic"), dict):
            # E11: InPageDisplayLogic must explicitly set "inPage": true (JSON boolean)
            if payload["InPageDisplayLogic"].get("inPage") is not True:
                issues.append(
                    LintIssue(
                        "E11",
                        "FATAL",
                        f"{qpath}.InPageDisplayLogic.inPage",
                        f"InPageDisplayLogic must set 'inPage' to JSON boolean true, got {payload['InPageDisplayLogic'].get('inPage')!r}.",
                    )
                )
            inpage_refs: Set[str] = set()
            _walk_boolean_expression(
                payload["InPageDisplayLogic"],
                f"{qpath}.InPageDisplayLogic",
                "InPageDisplayLogic",
                sq_map,
                issues,
                referenced_qids=inpage_refs,
            )
            # F7: Check InPageDisplayLogic trigger is on the same page in the same block
            my_pos = qid_position_in_block.get(qid)
            if my_pos is not None:
                my_blk, my_page, my_idx = my_pos
                for ref_q in sorted(inpage_refs):
                    ref_pos = qid_position_in_block.get(ref_q)
                    if ref_pos is None:
                        continue
                    ref_blk, ref_page, ref_idx = ref_pos
                    if ref_blk != my_blk:
                        issues.append(
                            LintIssue(
                                "F7",
                                "WARNING",
                                f"{qpath}.InPageDisplayLogic",
                                f"InPageDisplayLogic references '{ref_q}' in another block ('{ref_blk}' vs '{my_blk}'); use cross-page 'DisplayLogic' instead.",
                            )
                        )
                    elif ref_page != my_page:
                        issues.append(
                            LintIssue(
                                "F7",
                                "WARNING",
                                f"{qpath}.InPageDisplayLogic",
                                f"InPageDisplayLogic references '{ref_q}' separated by a Page Break; in-page display logic only fires on the same page.",
                            )
                        )
                    elif ref_idx > my_idx:
                        issues.append(
                            LintIssue(
                                "F7",
                                "WARNING",
                                f"{qpath}.InPageDisplayLogic",
                                f"InPageDisplayLogic references '{ref_q}' which appears after '{qid}' on the page.",
                            )
                        )

        # Choice-level and Answer-level DisplayLogic + F6 ExclusiveAnswer check
        is_multi_mc = qtype == "MC" and selector in {"MAVR", "MAHR", "MACOL", "MSB"}
        if isinstance(choices, dict):
            for ck, cval in choices.items():
                if not isinstance(cval, dict):
                    continue
                if isinstance(cval.get("DisplayLogic"), dict):
                    _walk_boolean_expression(
                        cval["DisplayLogic"],
                        f"{qpath}.Choices.{ck}.DisplayLogic",
                        "DisplayLogic",
                        sq_map,
                        issues,
                    )
                if is_multi_mc:
                    label_clean = clean_text(str(cval.get("Display", "")))
                    if EXCLUSIVE_LABEL_RE.match(label_clean) and not cval.get("ExclusiveAnswer"):
                        issues.append(
                            LintIssue(
                                "F6",
                                "WARNING",
                                f"{qpath}.Choices.{ck}",
                                f"Multi-select choice '{label_clean}' appears exclusive but is missing 'ExclusiveAnswer: true'.",
                            )
                        )

        if isinstance(answers, dict) and not (qtype == "Matrix" and selector == "Profile"):
            for ak, aval in answers.items():
                if isinstance(aval, dict) and isinstance(aval.get("DisplayLogic"), dict):
                    _walk_boolean_expression(
                        aval["DisplayLogic"],
                        f"{qpath}.Answers.{ak}.DisplayLogic",
                        "DisplayLogic",
                        sq_map,
                        issues,
                    )

        # E6 / E7: DynamicChoices
        if isinstance(dyn_choices, dict):
            dloc = dyn_choices.get("Locator")
            if isinstance(dloc, str):
                if "SelectedChoicesEnteredText" in dloc:
                    issues.append(
                        LintIssue(
                            "E6",
                            "FATAL",
                            f"{qpath}.DynamicChoices.Locator",
                            "DynamicChoices.Locator uses invalid 'SelectedChoicesEnteredText'; use 'SelectedChoicesTextEntry'.",
                        )
                    )
                elif dloc.startswith("q://"):
                    _check_q_locator(dloc, f"{qpath}.DynamicChoices.Locator", sq_map, issues)

        # E7..E10: Piped text & math in QuestionText, Choices, Answers, ColumnLabels
        qtext = payload.get("QuestionText")
        if isinstance(qtext, str):
            _check_pipes_and_math(
                qtext,
                f"{qpath}.QuestionText",
                sq_map,
                declared_ed_fields,
                in_loop,
                issues,
                scoring_cat_ids=scoring_cat_ids,
            )
        if isinstance(choices, dict):
            for ck, cval in choices.items():
                if isinstance(cval, dict) and isinstance(cval.get("Display"), str):
                    _check_pipes_and_math(
                        cval["Display"],
                        f"{qpath}.Choices.{ck}.Display",
                        sq_map,
                        declared_ed_fields,
                        in_loop,
                        issues,
                        scoring_cat_ids=scoring_cat_ids,
                    )
        if isinstance(answers, dict):
            for ak, aval in answers.items():
                if isinstance(aval, dict) and isinstance(aval.get("Display"), str):
                    _check_pipes_and_math(
                        aval["Display"],
                        f"{qpath}.Answers.{ak}.Display",
                        sq_map,
                        declared_ed_fields,
                        in_loop,
                        issues,
                        scoring_cat_ids=scoring_cat_ids,
                    )

        # F1: QuestionJS in free tier
        qjs = payload.get("QuestionJS")
        if tier == "free" and isinstance(qjs, str) and qjs.strip():
            issues.append(
                LintIssue(
                    "F1",
                    "FATAL",
                    f"{qpath}.QuestionJS",
                    "QuestionJS causes HTTP 403 import rejection on free/trial Qualtrics accounts; remove JS or use --tier enterprise.",
                )
            )

        # F3: FileUpload warning on free tier
        if tier == "free" and qtype == "FileUpload":
            issues.append(
                LintIssue(
                    "F3",
                    "WARNING",
                    f"{qpath}.QuestionType",
                    "FileUpload questions are disabled on free/trial Qualtrics accounts.",
                )
            )

        # F4: Simple Layout incompatibilities
        if layout == "simple":
            incompat = False
            reason = ""
            if qtype in SIMPLE_LAYOUT_INCOMPATIBLE_TYPES:
                incompat = True
                reason = f"QuestionType '{qtype}'"
            elif qtype == "Matrix" and selector in {"Profile", "RO"}:
                incompat = True
                reason = f"Matrix/{selector}"
            elif qtype == "RO" and selector != "DND":
                incompat = True
                reason = f"RO/{selector} (only RO/DND is supported in Simple Layout)"
            elif qtype == "Slider" and selector == "Graphic":
                incompat = True
                reason = "Slider/Graphic"
            if incompat:
                issues.append(
                    LintIssue(
                        "F4",
                        "WARNING",
                        qpath,
                        f"{reason} is hidden/unsupported under Simple Layout ('*simple'); switch to Classic/Flat layout or an alternative question type.",
                    )
                )

        # F5: Unforced screener / branching trigger question
        if not in_trash and qid in branch_referenced_qids:
            force = val_settings.get("ForceResponse") if isinstance(val_settings, dict) else None
            if force != "ON":
                issues.append(
                    LintIssue(
                        "F5",
                        "WARNING",
                        f"{qpath}.Validation.Settings.ForceResponse",
                        f"Question '{qid}' is used in Survey Flow BranchLogic (screener/routing) but does not have ForceResponse='ON'.",
                    )
                )

    # Check Quota elements (E1..E7 in QO.Logic, plus F3 warning on free tier)
    for idx, qelem in quota_elems:
        etype = qelem.get("Element")
        epath = f"SurveyElements[{idx}] ({etype})"
        if tier == "free":
            issues.append(
                LintIssue(
                    "F3",
                    "WARNING",
                    epath,
                    f"Quota element '{etype}' may fail import on accounts without Advanced Quotas license.",
                )
            )
        if etype == "QO" and isinstance(qelem.get("Payload"), dict):
            qlogic = qelem["Payload"].get("Logic")
            if isinstance(qlogic, dict):
                _walk_boolean_expression(qlogic, f"{epath}.Payload.Logic", "Quota", sq_map, issues)

    return issues


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Static hard-gate linter for Qualtrics .qsf files."
    )
    parser.add_argument("qsf_file", help="Path to .qsf file to lint")
    parser.add_argument(
        "--tier",
        choices=["free", "enterprise"],
        default="free",
        help="Qualtrics account tier guardrails (default: free)",
    )
    parser.add_argument(
        "--layout",
        choices=["classic", "simple"],
        default="classic",
        help="Qualtrics Look & Feel layout guardrails (default: classic)",
    )
    parser.add_argument("--json", action="store_true", help="Output report as JSON")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat warnings as failures (non-zero exit code)",
    )
    args = parser.parse_args(argv)

    path = Path(args.qsf_file)
    try:
        raw_text = path.read_text(encoding="utf-8")
        qsf = json.loads(raw_text)
    except Exception as exc:
        if args.json:
            print(json.dumps({"file": str(path), "passed": False, "error": str(exc), "issues": []}, indent=2))
        else:
            print(f"FATAL: Could not read/parse QSF file '{path}': {exc}", file=sys.stderr)
        return 1

    issues = lint_qsf(qsf, tier=args.tier, layout=args.layout)
    fatals = [i for i in issues if i.severity == "FATAL"]
    warnings = [i for i in issues if i.severity == "WARNING"]
    passed = (len(fatals) == 0) and (not args.strict or len(warnings) == 0)

    if args.json:
        out = {
            "file": str(path),
            "tier": args.tier,
            "layout": args.layout,
            "fatal_count": len(fatals),
            "warning_count": len(warnings),
            "passed": passed,
            "issues": [asdict(i) for i in issues],
        }
        print(json.dumps(out, indent=2))
    else:
        status = "PASS" if passed else "FAIL"
        print(
            f"QSF Lint [{status}] {path.name} (tier={args.tier}, layout={args.layout}) — "
            f"{len(fatals)} FATAL, {len(warnings)} WARNING"
        )
        for issue in issues:
            print(f"  [{issue.severity}] {issue.code} ({issue.path}): {issue.message}")

    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
