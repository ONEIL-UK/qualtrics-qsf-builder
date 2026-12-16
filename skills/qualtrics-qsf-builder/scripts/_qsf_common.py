"""
Shared stdlib utilities for qualtrics-qsf-builder scripts.

Centralizes block/element traversal, safe HTML/Markdown/Mermaid sanitization,
built-in Qualtrics embedded data fields, piped-text regexes, logic summaries,
codebook rendering, and Mermaid flow diagram rendering so qsf_compiler,
qsf_linter, qsf_simulator, and qsf_inspect never drift.
"""

from __future__ import annotations

import html
import re
from typing import Any, Iterator

MAX_WALK_DEPTH = 64

# ---------------------------------------------------------------------------
# Shared Qualtrics Piped-Text & Math Regexes
# ---------------------------------------------------------------------------

PIPE_Q_RE = re.compile(r"\$\{q://([^/\}\s]+)/([^}]+)\}")
PIPE_E_RE = re.compile(r"\$\{e://Field/([^}]+)\}")
PIPE_LM_RE = re.compile(r"\$\{lm://([^}]+)\}")
PIPE_GR_RE = re.compile(r"\$\{gr://([^/\}\s]+)/([^}]+)\}")
PIPE_RAND_RE = re.compile(r"\$\{rand://([^}]+)\}")
# Linear-time non-backtracking scan for $e{ ... } expressions
MATH_EXPR_RE = re.compile(r"\$e\{([^}]*)\}")

# Built-in Qualtrics system & panel embedded fields (always valid without FL declaration)
BUILTIN_EMBEDDED_FIELDS: frozenset[str] = frozenset(
    {
        "ResponseID",
        "Q_TotalDuration",
        "Q_URL",
        "Q_Language",
        "Q_RecaptchaScore",
        "Q_RelevantIDDuplicate",
        "Q_RelevantIDDuplicateScore",
        "Q_RelevantIDFraudScore",
        "Q_RelevantIDLastStartDate",
        "Q_BallotBoxStuffing",
        "Q_TerminateFlag",
        "Q_CHL",
        "Q_DL",
        "Q_R",
        "Q_R_DEL",
        "Q_PopulateResponse",
        "Q_StraightliningCount",
        "Q_StraightliningPercentage",
        "Q_StraightliningQuestions",
        "Q_UnansweredPercentage",
        "Q_UnansweredQuestions",
        "RecipientEmail",
        "RecipientFirstName",
        "RecipientLastName",
        "ExternalDataReference",
        "DistributionChannel",
        "UserLanguage",
        "StartDate",
        "EndDate",
        "RecordedDate",
        "IPAddress",
        "LocationLatitude",
        "LocationLongitude",
        "Progress",
        "Finished",
        "Status",
    }
)


# ---------------------------------------------------------------------------
# Safe Sanitization & Text Helpers
# ---------------------------------------------------------------------------


def clean_text(raw: Any, max_len: int | None = None) -> str:
    """Safely unescape HTML entities first, then strip HTML tags and collapse whitespace.

    Unescaping *before* tag stripping prevents entity-encoded payloads like
    ``&lt;img src=x&gt;`` from decoding back into raw HTML in reports.
    """
    text = "" if raw is None else str(raw)
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("<", "").replace(">", "")
    text = re.sub(r"\s+", " ", text).strip()
    if max_len is not None and len(text) > max_len:
        if max_len <= 3:
            return text[:max_len]
        return text[: max_len - 3].rstrip() + "..."
    return text


def escape_md_cell(raw: Any, max_len: int | None = None) -> str:
    """Escape text for safe inclusion inside a Markdown table cell."""
    text = clean_text(raw, max_len=max_len)
    text = text.replace("\\", "\\\\")
    text = text.replace("|", "\\|")
    text = text.replace("`", "\\`")
    return text


def sanitize_mermaid_id(raw: Any, prefix: str = "N") -> str:
    """Restrict Mermaid node identifiers to ASCII alphanumerics and underscores."""
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", str(raw or ""))
    if not cleaned:
        cleaned = prefix
    if not cleaned[0].isalpha():
        cleaned = f"{prefix}_{cleaned}"
    return cleaned


def escape_mermaid_label(raw: Any, max_len: int = 80) -> str:
    """Produce a safe double-quoted Mermaid node label with no HTML or control chars."""
    text = clean_text(raw, max_len=max_len)
    text = text.replace('"', "'").replace("[", "(").replace("]", ")")
    text = text.replace("{", "(").replace("}", ")").replace(";", ",")
    return text


def validate_http_url(url: str, field_name: str = "url") -> str:
    """Ensure user-supplied external URLs use http:// or https:// (reject javascript:, data:, etc.)."""
    cleaned = url.strip()
    if not cleaned:
        return ""
    lower = cleaned.lower()
    if not (lower.startswith("https://") or lower.startswith("http://")):
        raise ValueError(
            f"Invalid {field_name} {url!r}: must start with 'https://' or 'http://'."
        )
    return cleaned


# ---------------------------------------------------------------------------
# QSF Element & Block Traversal Helpers
# ---------------------------------------------------------------------------


def iter_blocks(bl_payload: Any) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield (key, block_dict) from either dict or list BL.Payload."""
    if isinstance(bl_payload, dict):
        for k, v in bl_payload.items():
            if isinstance(v, dict):
                yield str(k), v
    elif isinstance(bl_payload, list):
        for i, v in enumerate(bl_payload):
            if isinstance(v, dict):
                yield str(i), v


def get_element(qsf: dict[str, Any], code: str) -> dict[str, Any] | None:
    """Return the first SurveyElement with the given Element code, or None."""
    elems = qsf.get("SurveyElements")
    if not isinstance(elems, list):
        return None
    for el in elems:
        if isinstance(el, dict) and el.get("Element") == code:
            return el
    return None


def get_sq_map(qsf: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return {QID: SQ.Payload} for all SQ elements in qsf."""
    out: dict[str, dict[str, Any]] = {}
    elems = qsf.get("SurveyElements")
    if not isinstance(elems, list):
        return out
    for el in elems:
        if not isinstance(el, dict) or el.get("Element") != "SQ":
            continue
        payload = el.get("Payload")
        if isinstance(payload, dict):
            qid = str(el.get("PrimaryAttribute") or payload.get("QuestionID") or "")
            if qid:
                out[qid] = payload
    return out


# ---------------------------------------------------------------------------
# Human-Readable Logic Summary
# ---------------------------------------------------------------------------


def summarize_logic(logic: Any, max_depth: int = MAX_WALK_DEPTH) -> str:
    """Summarize a Qualtrics BooleanExpression tree into compact plain text."""
    if not isinstance(logic, dict) or max_depth <= 0:
        return ""

    set_keys = sorted(
        (k for k in logic if k.isdigit() and isinstance(logic[k], dict)),
        key=lambda x: int(x),
    )
    set_parts: list[str] = []
    for sk in set_keys:
        cset = logic[sk]
        set_type = str(cset.get("Type", "If"))
        leaf_keys = sorted(
            (k for k in cset if k.isdigit() and isinstance(cset[k], dict)),
            key=lambda x: int(x),
        )
        leaf_parts: list[str] = []
        for idx, lk in enumerate(leaf_keys):
            expr = cset[lk]
            lt = str(expr.get("LogicType", ""))
            op = str(expr.get("Operator", ""))
            right = expr.get("RightOperand")
            if lt == "Question":
                left = str(expr.get("ChoiceLocator") or expr.get("LeftOperand") or expr.get("QuestionID") or "")
                left = left.replace("q://", "")
                piece = f"{left} {op}" + (f" {right}" if right not in (None, "") else "")
            elif lt == "EmbeddedField":
                left = str(expr.get("LeftOperand", ""))
                piece = f"ED:{left} {op}" + (f" {right}" if right not in (None, "") else "")
            elif lt == "Quota":
                left = str(expr.get("QuotaName") or expr.get("QuotaID") or expr.get("LeftOperand") or "")
                piece = f"Quota:{left} {op}" + (f" {right}" if right not in (None, "") else "")
            elif lt == "DeviceType":
                piece = f"Device {op} {expr.get('LeftOperand', '')}"
            elif lt == "LoopAndMerge":
                piece = f"Loop({expr.get('LeftOperand', '')}) {op} {right or ''}"
            else:
                piece = clean_text(expr.get("Description", f"{lt} {op}"))
            if idx > 0:
                conj = str(expr.get("Conjuction") or expr.get("Conjunction") or "And").upper()
                leaf_parts.append(f"{conj} {piece}")
            else:
                leaf_parts.append(piece)
        joined = " ".join(leaf_parts)
        if not joined:
            continue
        if len(set_parts) > 0:
            joiner = "OR" if set_type == "ElseIf" else "AND"
            set_parts.append(f"{joiner} ({joined})")
        else:
            set_parts.append(f"({joined})" if len(set_keys) > 1 else joined)
    return " ".join(set_parts)


# ---------------------------------------------------------------------------
# Canonical Mermaid Flow Diagram Generator
# ---------------------------------------------------------------------------


def generate_mermaid(qsf: dict[str, Any]) -> str:
    """Generate a safe Mermaid `flowchart TD` diagram of the QSF Survey Flow."""
    bl_el = get_element(qsf, "BL")
    fl_el = get_element(qsf, "FL")

    blocks_by_id: dict[str, dict[str, Any]] = {}
    if bl_el:
        for _, blk in iter_blocks(bl_el.get("Payload")):
            bid = blk.get("ID")
            if isinstance(bid, str):
                blocks_by_id[bid] = blk

    lines: list[str] = ["flowchart TD"]
    lines.append('    START(["Start Survey"])')

    if not fl_el or not isinstance(fl_el.get("Payload"), dict):
        lines.append('    END(["End Survey"])')
        lines.append("    START --> END")
        return "\n".join(lines) + "\n"

    flow_root = fl_el["Payload"]
    seq = [0]

    def next_nid(fl_id: Any) -> str:
        seq[0] += 1
        base = sanitize_mermaid_id(fl_id or f"N{seq[0]}")
        return f"{base}_{seq[0]}"

    def emit_flow(
        nodes: list[Any],
        prev_nodes: list[str],
        depth: int = 0,
    ) -> list[str]:
        if depth > MAX_WALK_DEPTH:
            nid = next_nid("DEPTH_LIMIT")
            lines.append(f'    {nid}["Max flow nesting depth reached"]')
            for p in prev_nodes:
                lines.append(f"    {p} --> {nid}")
            return [nid]

        current = list(prev_nodes)
        for node in nodes:
            if not isinstance(node, dict):
                continue
            ftype = str(node.get("Type", "Unknown"))
            fid = str(node.get("FlowID") or "")
            nid = next_nid(fid or ftype)

            if ftype in ("Block", "Standard"):
                bid = str(node.get("ID", ""))
                blk = blocks_by_id.get(bid, {})
                bdesc = blk.get("Description") or bid
                q_count = sum(
                    1
                    for be in (blk.get("BlockElements") or [])
                    if isinstance(be, dict) and be.get("Type") == "Question"
                )
                opts = blk.get("Options") if isinstance(blk.get("Options"), dict) else {}
                badges: list[str] = []
                if opts.get("RandomizeQuestions") not in (None, "false", False):
                    badges.append("RandQ")
                if opts.get("Looping") in ("Static", "Question"):
                    badges.append(f"Loop:{opts['Looping']}")
                suffix = f" [{' '.join(badges)}]" if badges else ""
                label = escape_mermaid_label(f"Block: {bdesc} ({q_count}Q){suffix}")
                lines.append(f'    {nid}["{label}"]')
                for p in current:
                    lines.append(f"    {p} --> {nid}")
                current = [nid]

            elif ftype == "EmbeddedData":
                ed_list = node.get("EmbeddedData") or []
                fields = [
                    str(item.get("Field", ""))
                    for item in ed_list
                    if isinstance(item, dict) and item.get("Field")
                ]
                preview = ", ".join(fields[:4]) + (f" +{len(fields) - 4}" if len(fields) > 4 else "")
                label = escape_mermaid_label(f"Set Embedded Data: {preview or 'fields'}")
                lines.append(f'    {nid}[/"{label}"/]')
                for p in current:
                    lines.append(f"    {p} --> {nid}")
                current = [nid]

            elif ftype == "Branch":
                cond = summarize_logic(node.get("BranchLogic")) or str(node.get("Description", "Branch"))
                label = escape_mermaid_label(f"If {cond}", max_len=70)
                lines.append(f'    {nid}{{"{label}"}}')
                for p in current:
                    lines.append(f"    {p} --> {nid}")
                children = node.get("Flow") or []
                if children:
                    # Connect first child with True edge via helper
                    branch_end = emit_flow(children, [nid], depth + 1)
                    # Note: false path continues from decision node
                    current = [nid] + branch_end
                else:
                    current = [nid]

            elif ftype == "BlockRandomizer":
                subset = node.get("SubSet", 1)
                even = " Even" if node.get("EvenPresentation") else ""
                children = node.get("Flow") or []
                label = escape_mermaid_label(f"Randomizer: {subset} of {len(children)}{even}")
                lines.append(f'    {nid}{{{{"{label}"}}}}')
                for p in current:
                    lines.append(f"    {p} --> {nid}")
                if children:
                    arm_ends: list[str] = []
                    for child in children:
                        arm_ends.extend(emit_flow([child], [nid], depth + 1))
                    current = arm_ends
                else:
                    current = [nid]

            elif ftype == "Group":
                gdesc = str(node.get("Description") or fid or "Group")
                label = escape_mermaid_label(f"Group: {gdesc}")
                lines.append(f'    {nid}["{label}"]')
                for p in current:
                    lines.append(f"    {p} --> {nid}")
                children = node.get("Flow") or []
                current = emit_flow(children, [nid], depth + 1) if children else [nid]

            elif ftype == "TableOfContents":
                label = escape_mermaid_label(f"Table of Contents: {node.get('Description', '')}".strip(": "))
                lines.append(f'    {nid}["{label}"]')
                for p in current:
                    lines.append(f"    {p} --> {nid}")
                children = node.get("Flow") or []
                current = emit_flow(children, [nid], depth + 1) if children else [nid]

            elif ftype == "EndSurvey":
                opts = node.get("Options") if isinstance(node.get("Options"), dict) else {}
                if opts.get("Screenout") == "Yes":
                    sname = opts.get("ScreenOutName") or "Screen-Out"
                    label = escape_mermaid_label(f"End Survey (Screen-Out: {sname})")
                elif opts.get("SurveyTermination") == "Redirect":
                    label = escape_mermaid_label("End Survey (Redirect)")
                else:
                    label = "End Survey (Complete)"
                lines.append(f'    {nid}(["{label}"])')
                for p in current:
                    lines.append(f"    {p} --> {nid}")
                # Terminal node — do not chain subsequent sibling nodes out of EndSurvey
                current = []

            else:
                label = escape_mermaid_label(f"{ftype}: {node.get('Description') or fid}")
                lines.append(f'    {nid}["{label}"]')
                for p in current:
                    lines.append(f"    {p} --> {nid}")
                children = node.get("Flow")
                if isinstance(children, list) and children:
                    current = emit_flow(children, [nid], depth + 1)
                else:
                    current = [nid]
        return current

    tail = emit_flow(flow_root.get("Flow") or [], ["START"], 0)
    if tail:
        lines.append('    END(["End Survey"])')
        for p in tail:
            lines.append(f"    {p} --> END")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Canonical Markdown Codebook Generator
# ---------------------------------------------------------------------------


def generate_codebook(qsf: dict[str, Any], spec: dict[str, Any] | None = None) -> str:
    """Generate a Markdown codebook (survey metadata, embedded data, scoring, questions, choices)."""
    entry = qsf.get("SurveyEntry") if isinstance(qsf.get("SurveyEntry"), dict) else {}
    title = clean_text(entry.get("SurveyName") or "Qualtrics Survey")
    lang = str(entry.get("SurveyLanguage") or "EN")

    so_el = get_element(qsf, "SO")
    so = so_el.get("Payload") if (so_el and isinstance(so_el.get("Payload"), dict)) else {}
    avail_langs = so.get("AvailableLanguages")
    langs_str = ", ".join(sorted(avail_langs.keys())) if isinstance(avail_langs, dict) and avail_langs else lang

    bl_el = get_element(qsf, "BL")
    fl_el = get_element(qsf, "FL")
    sco_el = get_element(qsf, "SCO")
    sq_map = get_sq_map(qsf)

    qid_to_block: dict[str, str] = {}
    qid_to_skips: dict[str, list[dict[str, Any]]] = {}
    if bl_el:
        for _, blk in iter_blocks(bl_el.get("Payload")):
            bname = clean_text(blk.get("Description") or blk.get("ID") or "")
            for be in blk.get("BlockElements") or []:
                if isinstance(be, dict) and be.get("Type") == "Question":
                    qid = str(be.get("QuestionID") or "")
                    if qid:
                        qid_to_block[qid] = bname
                        if isinstance(be.get("SkipLogic"), list) and be["SkipLogic"]:
                            qid_to_skips[qid] = be["SkipLogic"]

    # Collect Embedded Data declarations from Survey Flow
    ed_rows: list[tuple[str, str, str, str]] = []
    seen_ed: set[tuple[str, str, str]] = set()

    def collect_ed(node: Any, depth: int = 0) -> None:
        if not isinstance(node, dict) or depth > MAX_WALK_DEPTH:
            return
        if node.get("Type") == "EmbeddedData":
            for item in node.get("EmbeddedData") or []:
                if not isinstance(item, dict):
                    continue
                field = str(item.get("Field") or "")
                vtype = str(item.get("VariableType") or "String")
                etype = str(item.get("Type") or "Custom")
                val = "(from URL/Panel)" if "Value" not in item else str(item.get("Value", ""))
                key = (field, vtype, val)
                if field and key not in seen_ed:
                    seen_ed.add(key)
                    ed_rows.append((field, etype, vtype, val))
        for child in node.get("Flow") or []:
            collect_ed(child, depth + 1)

    if fl_el and isinstance(fl_el.get("Payload"), dict):
        collect_ed(fl_el["Payload"])

    lines: list[str] = [
        f"# Codebook: {title}",
        "",
        f"- **Languages:** {langs_str}",
        f"- **Questions:** {len(sq_map)}",
        f"- **Layout:** `{so.get('SkinType', 'unknown')}` (`{(so.get('Skin') or {}).get('templateId', '') if isinstance(so.get('Skin'), dict) else so.get('Skin', '')}`)",
        "",
    ]

    if ed_rows:
        lines.extend(
            [
                "## Embedded Data Variables",
                "",
                "| Field | Source Type | VariableType | Value / Formula |",
                "|---|---|---|---|",
            ]
        )
        for field, etype, vtype, val in ed_rows:
            lines.append(
                f"| `{escape_md_cell(field)}` | `{escape_md_cell(etype)}` | `{escape_md_cell(vtype)}` | {escape_md_cell(val, 80)} |"
            )
        lines.append("")

    sco_payload = sco_el.get("Payload") if (sco_el and isinstance(sco_el.get("Payload"), dict)) else {}
    cats = sco_payload.get("ScoringCategories") or []
    if isinstance(cats, list) and cats:
        lines.extend(
            [
                "## Scoring Categories",
                "",
                "| Category ID | Name | Description |",
                "|---|---|---|",
            ]
        )
        for c in cats:
            if isinstance(c, dict):
                lines.append(
                    f"| `{escape_md_cell(c.get('ID', ''))}` | {escape_md_cell(c.get('Name', ''))} | {escape_md_cell(c.get('Description', ''))} |"
                )
        lines.append("")

    lines.extend(
        [
            "## Questions & Variables",
            "",
            "| QID | Export Tag | Block | Type | Validation | Logic / Skip |",
            "|---|---|---|---|---|---|",
        ]
    )

    sorted_qids = sorted(
        sq_map.keys(),
        key=lambda x: int(x[3:]) if x.startswith("QID") and x[3:].isdigit() else 999999,
    )

    for qid in sorted_qids:
        p = sq_map[qid]
        tag = str(p.get("DataExportTag") or "")
        blk = qid_to_block.get(qid, "")
        qt = str(p.get("QuestionType") or "")
        sel = str(p.get("Selector") or "")
        sub = p.get("SubSelector")
        type_str = f"`{qt}/{sel}/{sub}`" if sub else f"`{qt}/{sel}`"

        val_s = (p.get("Validation") or {}).get("Settings") if isinstance(p.get("Validation"), dict) else {}
        val_s = val_s if isinstance(val_s, dict) else {}
        req = str(val_s.get("ForceResponse") or "OFF")
        vtype = str(val_s.get("Type") or "None")
        val_parts: list[str] = []
        if req and req != "OFF":
            val_parts.append(req)
        if vtype and vtype != "None":
            ct = val_s.get("ContentType")
            val_parts.append(f"{vtype}:{ct}" if ct else vtype)
        val_str = ", ".join(val_parts) or "Optional"

        logic_parts: list[str] = []
        if isinstance(p.get("InPageDisplayLogic"), dict):
            logic_parts.append("InPage: " + summarize_logic(p["InPageDisplayLogic"]))
        if isinstance(p.get("DisplayLogic"), dict):
            logic_parts.append("Display: " + summarize_logic(p["DisplayLogic"]))
        if isinstance(p.get("DynamicChoices"), dict):
            logic_parts.append(f"CarryForward: {p['DynamicChoices'].get('Locator', '')}")
        if qid in qid_to_skips:
            for sl in qid_to_skips[qid]:
                if isinstance(sl, dict):
                    logic_parts.append(f"Skip -> {sl.get('SkipToDestination', '')}")
        logic_str = "; ".join(logic_parts) or "—"

        lines.append(
            f"| `{escape_md_cell(qid)}` | `{escape_md_cell(tag)}` | {escape_md_cell(blk, 40)} | {type_str} | {escape_md_cell(val_str, 40)} | {escape_md_cell(logic_str, 90)} |"
        )
    lines.append("")

    # Detailed Choice & Scale Reference
    lines.extend(["## Choice & Scale Coding", ""])
    for qid in sorted_qids:
        p = sq_map[qid]
        qt = str(p.get("QuestionType") or "")
        sel = str(p.get("Selector") or "")
        tag = str(p.get("DataExportTag") or qid)
        qtext = clean_text(p.get("QuestionText") or "", 140)
        lines.append(f"### `{qid}` (`{tag}`) — {qtext}")
        lines.append("")

        recodes = p.get("RecodeValues") if isinstance(p.get("RecodeValues"), dict) else {}
        choice_tags = p.get("ChoiceDataExportTags") if isinstance(p.get("ChoiceDataExportTags"), dict) else {}
        choices = p.get("Choices")
        answers = p.get("Answers")

        if qt == "Matrix":
            # For Matrix: Choices = rows (use ChoiceDataExportTags), Answers = columns (use RecodeValues!)
            if isinstance(choices, dict) and choices:
                order = p.get("ChoiceOrder") if isinstance(p.get("ChoiceOrder"), list) else list(choices.keys())
                lines.append("**Statements (Rows):**")
                for cid in order:
                    cobj = choices.get(str(cid))
                    if isinstance(cobj, dict):
                        ctag = f" (`{choice_tags[str(cid)]}`)" if str(cid) in choice_tags else ""
                        lines.append(f"- `{cid}`{ctag}: {clean_text(cobj.get('Display', ''))}")
                lines.append("")
            if isinstance(answers, dict) and answers:
                if sel == "Profile":
                    lines.append("**Per-Row Scale Points:**")
                    for rid, row_ans in answers.items():
                        if isinstance(row_ans, dict):
                            labels = ", ".join(
                                f"`{aid}`={clean_text(aobj.get('Display', ''))}"
                                for aid, aobj in row_ans.items()
                                if isinstance(aobj, dict)
                            )
                            lines.append(f"- Row `{rid}`: {labels}")
                    lines.append("")
                else:
                    aorder = p.get("AnswerOrder") if isinstance(p.get("AnswerOrder"), list) else list(answers.keys())
                    lines.append("**Scale Points (Columns):**")
                    for aid in aorder:
                        aobj = answers.get(str(aid))
                        if isinstance(aobj, dict):
                            rc = f" [recode=`{recodes[str(aid)]}`]" if str(aid) in recodes else ""
                            ex = " *(exclusive)*" if aobj.get("ExclusiveAnswer") else ""
                            lines.append(f"- `{aid}`: {clean_text(aobj.get('Display', ''))}{rc}{ex}")
                    lines.append("")
        elif isinstance(choices, list) and choices:
            lines.append(f"**Choices (0–{len(choices) - 1}):** " + ", ".join(clean_text(c.get("Display", "")) for c in choices if isinstance(c, dict)))
            lines.append("")
        elif isinstance(choices, dict) and choices:
            order = p.get("ChoiceOrder") if isinstance(p.get("ChoiceOrder"), list) else list(choices.keys())
            for cid in order:
                cobj = choices.get(str(cid))
                if isinstance(cobj, dict):
                    rc = f" [recode=`{recodes[str(cid)]}`]" if str(cid) in recodes else ""
                    flags = []
                    if cobj.get("TextEntry") in ("true", True, "on", 1):
                        flags.append("text-entry-required" if cobj.get("TextEntryForceResponse") else "text-entry")
                    if cobj.get("ExclusiveAnswer"):
                        flags.append("exclusive")
                    fstr = f" *({', '.join(flags)})*" if flags else ""
                    lines.append(f"- `{cid}`: {clean_text(cobj.get('Display', ''))}{rc}{fstr}")
            lines.append("")

        if isinstance(p.get("Groups"), list) and p["Groups"]:
            lines.append("**Groups (PGR):** " + ", ".join(clean_text(g) for g in p["Groups"]))
            lines.append("")

    return "\n".join(lines)
