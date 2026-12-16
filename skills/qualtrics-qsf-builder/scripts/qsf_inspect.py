#!/usr/bin/env python3
"""Reverse-inspector CLI for any Qualtrics .qsf file.

Zero-dependency Python 3.9+ standard library implementation.
Supports both keyed-object and array BL.Payload, both DisplayLogic and
InPageDisplayLogic, and produces:
  - Crisp executive summary (metadata, layout/skin, blocks, questions, logic/loops)
  - Optional Mermaid flowchart TD diagram of Survey Flow (--mermaid)
  - Optional Markdown codebook (--codebook)
  - Optional static linter audit (--lint)

CLI:
    python3 qsf_inspect.py <file.qsf> [--mermaid] [--codebook] [--lint] [--tier free|enterprise] [--layout classic|simple]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# Allow importing sibling modules regardless of working directory
_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from _qsf_common import (  # noqa: E402
    MAX_WALK_DEPTH,
    clean_text,
    generate_codebook,
    generate_mermaid,
    iter_blocks,
    summarize_logic,
)

try:
    import qsf_linter  # type: ignore
except ImportError:
    qsf_linter = None


def _extract_index(qsf: Dict[str, Any]) -> Dict[str, Any]:
    entry = qsf.get("SurveyEntry") if isinstance(qsf.get("SurveyEntry"), dict) else {}
    elements = qsf.get("SurveyElements") if isinstance(qsf.get("SurveyElements"), list) else []

    sq_map: Dict[str, Dict[str, Any]] = {}
    blocks: List[Dict[str, Any]] = []
    blocks_by_id: Dict[str, Dict[str, Any]] = {}
    bl_payload_type = "none"
    fl_root: Dict[str, Any] = {}
    so_payload: Dict[str, Any] = {}
    sco_payload: Dict[str, Any] = {}
    proj_payload: Dict[str, Any] = {}
    quotas: List[Dict[str, Any]] = []
    elem_counts: Dict[str, int] = {}

    for elem in elements:
        if not isinstance(elem, dict):
            continue
        etype = str(elem.get("Element", "?"))
        elem_counts[etype] = elem_counts.get(etype, 0) + 1
        payload = elem.get("Payload")
        if etype == "SQ" and isinstance(payload, dict):
            qid = str(payload.get("QuestionID", elem.get("PrimaryAttribute", "")))
            sq_map[qid] = payload
        elif etype == "BL":
            bl_payload_type = type(payload).__name__
            for _, blk in iter_blocks(payload):
                blocks.append(blk)
                bid = blk.get("ID")
                if isinstance(bid, str):
                    blocks_by_id[bid] = blk
        elif etype == "FL" and isinstance(payload, dict):
            fl_root = payload
        elif etype == "SO" and isinstance(payload, dict):
            so_payload = payload
        elif etype == "SCO" and isinstance(payload, dict):
            sco_payload = payload
        elif etype == "PROJ" and isinstance(payload, dict):
            proj_payload = payload
        elif etype == "QO" and isinstance(payload, dict):
            quotas.append(payload)

    return {
        "entry": entry,
        "elements": elements,
        "elem_counts": elem_counts,
        "sq_map": sq_map,
        "blocks": blocks,
        "blocks_by_id": blocks_by_id,
        "bl_payload_type": bl_payload_type,
        "fl_root": fl_root,
        "so_payload": so_payload,
        "sco_payload": sco_payload,
        "proj_payload": proj_payload,
        "quotas": quotas,
    }


def inspect_summary(qsf: Dict[str, Any]) -> str:
    """Build a crisp human-readable executive summary of a QSF dict."""
    idx = _extract_index(qsf)
    entry = idx["entry"]
    so = idx["so_payload"]
    sco = idx["sco_payload"]
    proj = idx["proj_payload"]
    blocks = idx["blocks"]
    sq_map = idx["sq_map"]
    fl_root = idx["fl_root"]

    active_blocks = [b for b in blocks if b.get("Type") != "Trash"]
    trash_blocks = [b for b in blocks if b.get("Type") == "Trash"]

    skin = so.get("Skin") if isinstance(so.get("Skin"), dict) else {}
    skin_type = so.get("SkinType", "unknown")
    template_id = skin.get("templateId", "unknown")
    layout_guess = "simple" if skin_type == "component" or template_id == "*simple" else "classic/flat"
    avail_langs = sorted(so.get("AvailableLanguages", {}).keys()) if isinstance(so.get("AvailableLanguages"), dict) else [entry.get("SurveyLanguage", "EN")]

    # Walk FL to collect stats & embedded data
    fl_node_counts: Dict[str, int] = {}
    ed_fields: List[Tuple[str, str, str]] = []

    def _walk_fl(node: Any, depth: int = 0) -> None:
        if depth > MAX_WALK_DEPTH or not isinstance(node, dict):
            return
        nt = str(node.get("Type", "Unknown"))
        fl_node_counts[nt] = fl_node_counts.get(nt, 0) + 1
        if nt == "EmbeddedData":
            for ed in node.get("EmbeddedData") or []:
                if isinstance(ed, dict) and ed.get("Field"):
                    ed_fields.append(
                        (
                            str(ed.get("Field")),
                            str(ed.get("Type", "")),
                            str(ed.get("VariableType", "")),
                        )
                    )
        for ch in node.get("Flow") or []:
            _walk_fl(ch, depth + 1)

    _walk_fl(fl_root)

    lines: List[str] = []
    lines.append(f"=== QSF Inspection: {entry.get('SurveyName', 'Untitled')} ===")
    lines.append(
        f"SurveyID: {entry.get('SurveyID', '?')} | Schema: {proj.get('SchemaVersion', '?')} | "
        f"Language: {entry.get('SurveyLanguage', '?')} (Available: {', '.join(avail_langs)})"
    )
    lines.append(
        f"Layout/Skin: {layout_guess} (SkinType={skin_type}, templateId={template_id}) | "
        f"BL.Payload format: {idx['bl_payload_type']}"
    )
    lines.append(
        f"Inventory: {len(active_blocks)} active block(s) (+{len(trash_blocks)} Trash), "
        f"{len(sq_map)} question(s), {sum(fl_node_counts.values())} flow node(s) "
        f"(FL.Count={((fl_root.get('Properties') or {}).get('Count', '?'))})"
    )

    if ed_fields:
        unique_ed: List[str] = []
        seen_ed = set()
        for f, t, vt in ed_fields:
            if f not in seen_ed:
                seen_ed.add(f)
                unique_ed.append(f"{f} ({t}/{vt})")
        lines.append("Embedded Data: " + ", ".join(unique_ed))

    sc_cats = sco.get("ScoringCategories") if isinstance(sco.get("ScoringCategories"), list) else []
    if sc_cats:
        lines.append(
            "Scoring Categories: "
            + ", ".join(f"{c.get('Name')} [{c.get('ID')}]" for c in sc_cats if isinstance(c, dict))
        )

    if idx["quotas"]:
        lines.append(f"Quotas: {len(idx['quotas'])} quota(s) defined")

    lines.append(
        "Flow Breakdown: "
        + ", ".join(f"{k}={v}" for k, v in sorted(fl_node_counts.items()) if k != "Root")
    )

    lines.append("\nBlocks & Questions:")
    for blk in active_blocks:
        bid = blk.get("ID", "?")
        bname = blk.get("Description", bid)
        btype = blk.get("Type", "Standard")
        opts = blk.get("Options") or {}
        bflags: List[str] = []
        if opts.get("RandomizeQuestions") not in (None, "false"):
            bflags.append(f"Rand={opts['RandomizeQuestions']}")
        if opts.get("Looping") in {"Static", "Question"}:
            lopts = opts.get("LoopingOptions") or {}
            lrand = lopts.get("Randomization", "None")
            bflags.append(f"Loop={opts['Looping']}/{lrand}")
        flag_str = f" [{' | '.join(bflags)}]" if bflags else ""
        lines.append(f"  [{btype}] {bname} ({bid}){flag_str}")

        for be in blk.get("BlockElements") or []:
            if not isinstance(be, dict):
                continue
            if be.get("Type") == "Page Break":
                lines.append("      --- Page Break ---")
                continue
            if be.get("Type") != "Question":
                continue
            qid = str(be.get("QuestionID", "?"))
            sq = sq_map.get(qid)
            if not sq:
                lines.append(f"      - {qid}: <MISSING SQ>")
                continue
            tag = sq.get("DataExportTag") or qid
            qtype = "/".join(
                str(x) for x in [sq.get("QuestionType"), sq.get("Selector"), sq.get("SubSelector")] if x
            )
            badges: List[str] = []
            val_s = (sq.get("Validation") or {}).get("Settings") or {}
            if val_s.get("ForceResponse") == "ON":
                badges.append("REQ")
            elif val_s.get("ForceResponse") == "RequestResponse":
                badges.append("ASK")
            if val_s.get("Type") not in (None, "None"):
                badges.append(f"VAL:{val_s.get('ContentType') or val_s.get('Type')}")
            if isinstance(sq.get("DisplayLogic"), dict):
                badges.append("DisplayLogic")
            if isinstance(sq.get("InPageDisplayLogic"), dict):
                badges.append("InPageLogic")
            if isinstance(be.get("SkipLogic"), list) and be["SkipLogic"]:
                badges.append(f"SkipLogic({len(be['SkipLogic'])})")
            if isinstance(sq.get("DynamicChoices"), dict):
                badges.append("CarryForward")
            if isinstance(sq.get("Randomization"), dict) and sq["Randomization"].get("Type") not in (None, "None"):
                badges.append(f"ChoiceRand:{sq['Randomization'].get('Type')}")
            if isinstance(sq.get("QuestionJS"), str) and sq["QuestionJS"].strip():
                badges.append("JS")
            if isinstance(sq.get("Language"), dict) and sq["Language"]:
                badges.append("i18n:" + ",".join(sorted(sq["Language"].keys())))

            badge_str = f" [{', '.join(badges)}]" if badges else ""
            snippet = clean_text(sq.get("QuestionDescription") or sq.get("QuestionText"), max_len=64)
            lines.append(f"      - {qid} ({tag}) <{qtype}>{badge_str}: {snippet}")

    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inspect any Qualtrics .qsf file (summary, Mermaid flow, Markdown codebook, lint audit)."
    )
    parser.add_argument("qsf_file", help="Path to .qsf file to inspect")
    parser.add_argument("--mermaid", action="store_true", help="Output Mermaid flowchart TD of Survey Flow")
    parser.add_argument("--codebook", action="store_true", help="Output Markdown codebook")
    parser.add_argument("--lint", action="store_true", help="Run static linter audit")
    parser.add_argument(
        "--tier",
        choices=["free", "enterprise"],
        default="free",
        help="Account tier for --lint (default: free)",
    )
    parser.add_argument(
        "--layout",
        choices=["classic", "simple"],
        default="classic",
        help="Layout guardrail for --lint (default: classic)",
    )
    args = parser.parse_args(argv)

    path = Path(args.qsf_file)
    try:
        qsf = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"ERROR: Could not read/parse QSF file '{path}': {exc}", file=sys.stderr)
        return 1

    if not isinstance(qsf, dict):
        print(
            f"ERROR: QSF file '{path}' must contain a JSON object at root, got {type(qsf).__name__}.",
            file=sys.stderr,
        )
        return 1

    # If no specific view flag is passed, print the executive summary.
    # If specific flags are passed, print each requested section cleanly.
    show_summary = not (args.mermaid or args.codebook or args.lint)
    sections: List[str] = []
    exit_code = 0

    if show_summary:
        sections.append(inspect_summary(qsf))
    if args.mermaid:
        sections.append(generate_mermaid(qsf).rstrip("\n"))
    if args.codebook:
        sections.append(generate_codebook(qsf).rstrip("\n"))
    if args.lint:
        if qsf_linter is None:
            print("ERROR: qsf_linter.py not found alongside qsf_inspect.py.", file=sys.stderr)
            return 1
        issues = qsf_linter.lint_qsf(qsf, tier=args.tier, layout=args.layout)
        fatals = [i for i in issues if i.severity == "FATAL"]
        warnings = [i for i in issues if i.severity == "WARNING"]
        status = "PASS" if len(fatals) == 0 else "FAIL"
        lint_lines = [
            f"QSF Lint Audit [{status}] {path.name} (tier={args.tier}, layout={args.layout}) — "
            f"{len(fatals)} FATAL, {len(warnings)} WARNING"
        ]
        for issue in issues:
            lint_lines.append(f"  [{issue.severity}] {issue.code} ({issue.path}): {issue.message}")
        sections.append("\n".join(lint_lines))
        if fatals:
            exit_code = 1

    if sections:
        print("\n\n".join(sections))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
