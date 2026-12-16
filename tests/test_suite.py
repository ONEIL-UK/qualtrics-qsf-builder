"""Automated test suite for qualtrics-qsf-builder.

Runs on stock Python 3.9+ standard library (zero pip dependencies):
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import time
import unittest
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_ROOT = REPO_ROOT / "skills" / "qualtrics-qsf-builder"
SCRIPTS_DIR = SKILL_ROOT / "scripts"
EXAMPLES_DIR = SKILL_ROOT / "references" / "examples"
CALIBRATION_DIR = REPO_ROOT / "calibration"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import qsf_compiler  # noqa: E402
import qsf_linter  # noqa: E402
import qsf_simulator  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def load_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def get_elements(qsf: Dict[str, Any], element_type: str) -> List[Dict[str, Any]]:
    return [
        el
        for el in qsf.get("SurveyElements", [])
        if isinstance(el, dict) and el.get("Element") == element_type
    ]


def get_element(qsf: Dict[str, Any], element_type: str) -> Dict[str, Any]:
    matches = get_elements(qsf, element_type)
    if not matches:
        raise AssertionError(f"Expected SurveyElement {element_type!r}, found none.")
    return matches[0]


def iter_blocks(qsf: Dict[str, Any]) -> List[Dict[str, Any]]:
    payload = get_element(qsf, "BL").get("Payload")
    if isinstance(payload, dict):
        return list(payload.values())
    if isinstance(payload, list):
        return list(payload)
    return []


def iter_flow_nodes(flow_list: Iterable[Dict[str, Any]]) -> Iterable[Dict[str, Any]]:
    for node in flow_list:
        if not isinstance(node, dict):
            continue
        yield node
        children = node.get("Flow")
        if isinstance(children, list):
            yield from iter_flow_nodes(children)


def fatal_issues(issues: List[Any]) -> List[Any]:
    return [i for i in issues if getattr(i, "severity", None) == "FATAL"]


def format_issues(issues: List[Any]) -> str:
    if not issues:
        return "<none>"
    return "\n".join(
        f"  [{getattr(i, 'severity', '?')}] {getattr(i, 'code', '?')} "
        f"{getattr(i, 'path', '?')}: {getattr(i, 'message', '?')}"
        for i in issues
    )


def find_sq_by_tag_or_type(
    qsf: Dict[str, Any],
    *,
    export_tag: Optional[str] = None,
    question_type: Optional[str] = None,
    selector: Optional[str] = None,
) -> List[Dict[str, Any]]:
    matches = []
    for el in get_elements(qsf, "SQ"):
        payload = el.get("Payload", {})
        if export_tag is not None and payload.get("DataExportTag") != export_tag:
            continue
        if question_type is not None and payload.get("QuestionType") != question_type:
            continue
        if selector is not None and payload.get("Selector") != selector:
            continue
        matches.append(el)
    return matches


def extract_block_sequence(group_node: Dict[str, Any]) -> List[str]:
    """Return ordered list of block IDs referenced directly/nested inside a Group."""
    seq: List[str] = []
    for node in iter_flow_nodes(group_node.get("Flow", [])):
        if node.get("Type") in ("Standard", "Block") and node.get("ID"):
            seq.append(node["ID"])
    return seq


def extract_sus_item_scores(
    qsf: Dict[str, Any], sc_id: str
) -> List[List[float]]:
    """Extract per-item score vectors (length 5 each) for the 10-item SUS scale.

    Supports both common Qualtrics representations:
      1. One Matrix/Likert question with 10 rows and GradingData keyed by row/col.
      2. Ten MC questions each with 5 choices and GradingData keyed by ChoiceID.
    """
    sqs = get_elements(qsf, "SQ")

    # Case 1: Single Matrix/Likert with 10 rows and GradingData referencing sc_id
    for sq in sqs:
        p = sq.get("Payload", {})
        if p.get("QuestionType") == "Matrix" and p.get("Selector") == "Likert":
            gd = p.get("GradingData")
            choices = p.get("Choices", {})
            if isinstance(gd, list) and gd and isinstance(choices, dict) and len(choices) == 10:
                row_map: Dict[str, Dict[str, float]] = {}
                for entry in gd:
                    if not isinstance(entry, dict):
                        continue
                    grades = entry.get("Grades", {})
                    if sc_id not in grades:
                        continue
                    choice_id = str(entry.get("ChoiceID", ""))
                    answer_id = str(entry.get("AnswerID", ""))
                    if choice_id and answer_id:
                        row_map.setdefault(choice_id, {})[answer_id] = float(grades[sc_id])
                if len(row_map) == 10:
                    row_order = [str(x) for x in p.get("ChoiceOrder", sorted(row_map, key=lambda k: int(k)))]
                    ans_order = [str(x) for x in p.get("AnswerOrder", sorted(p.get("Answers", {}), key=lambda k: int(k)))]
                    return [
                        [row_map[r][a] for a in ans_order if a in row_map.get(r, {})]
                        for r in row_order
                        if r in row_map
                    ]

    # Case 2: 10 MC questions with GradingData referencing sc_id
    mc_vectors: List[List[float]] = []
    for sq in sqs:
        p = sq.get("Payload", {})
        gd = p.get("GradingData")
        if not isinstance(gd, list) or not gd:
            continue
        col_scores: Dict[str, float] = {}
        for entry in gd:
            if not isinstance(entry, dict):
                continue
            grades = entry.get("Grades", {})
            if sc_id in grades:
                cid = str(entry.get("ChoiceID", entry.get("index", "")))
                col_scores[cid] = float(grades[sc_id])
        if len(col_scores) == 5:
            order = [str(c) for c in p.get("ChoiceOrder", sorted(col_scores, key=lambda k: int(k)))]
            vec = [col_scores[c] for c in order if c in col_scores]
            if len(vec) == 5:
                mc_vectors.append(vec)
    return mc_vectors


# ---------------------------------------------------------------------------
# 1. Worked Example #1: Concept Batching Study (Northstar Notes)
# ---------------------------------------------------------------------------


class TestConceptBatchingStudy(unittest.TestCase):
    spec: Dict[str, Any]
    qsf: Dict[str, Any]

    @classmethod
    def setUpClass(cls) -> None:
        cls.spec = load_json(EXAMPLES_DIR / "concept-batching-study.json")
        cls.qsf = qsf_compiler.compile_spec(cls.spec, tier="free", layout="classic")

    def test_envelope_and_zero_fatal_lint_in_free_tier(self) -> None:
        self.assertEqual(set(self.qsf.keys()), {"SurveyEntry", "SurveyElements"})
        self.assertEqual(len(self.qsf["SurveyEntry"]), 17)
        self.assertEqual(self.qsf["SurveyElements"][-1]["Element"], "STAT")
        self.assertIsInstance(get_element(self.qsf, "BL")["Payload"], dict)
        self.assertTrue(
            len(get_elements(self.qsf, "SC")) >= 1,
            "Screenout EndSurvey should emit a top-level SC element.",
        )

        issues = qsf_linter.lint_qsf(self.qsf, tier="free", layout="classic")
        fatals = fatal_issues(issues)
        self.assertEqual(
            fatals,
            [],
            f"Expected 0 FATAL lint errors in free tier, got:\n{format_issues(fatals)}",
        )

    def test_simulator_reachability_screenout_and_balance(self) -> None:
        sim = qsf_simulator.simulate_qsf(self.qsf, runs=200, seed=42)
        self.assertEqual(sim["runs"], 200)
        self.assertGreater(sim["completed"], 0, "Expected completed respondents in simulation.")
        self.assertGreater(sim["screened_out"], 0, "Expected screened-out respondents in simulation.")
        self.assertEqual(
            sim["unreachable_blocks"],
            [],
            f"Unexpected unreachable blocks: {sim['unreachable_blocks']}",
        )
        self.assertEqual(
            sim["unreachable_questions"],
            [],
            f"Unexpected unreachable questions: {sim['unreachable_questions']}",
        )
        self.assertEqual(
            sim["piped_text_warnings"],
            [],
            f"Unexpected piped text warnings: {sim['piped_text_warnings']}",
        )
        self.assertTrue(sim["randomizer_counts"], "Expected BlockRandomizer arm counts.")
        for rand_id, arm_counts in sim["randomizer_counts"].items():
            counts = list(arm_counts.values())
            self.assertGreaterEqual(len(counts), 2, f"Randomizer {rand_id} should have >=2 arms.")
            self.assertGreater(min(counts), 0, f"Randomizer {rand_id} had an unvisited arm: {arm_counts}")
            self.assertLessEqual(
                max(counts) - min(counts),
                2,
                f"EvenPresentation randomizer {rand_id} appears unbalanced: {arm_counts}",
            )

    def test_williams_latin_square_exact_balance(self) -> None:
        fl = get_element(self.qsf, "FL")["Payload"]
        randomizers = [
            node
            for node in iter_flow_nodes(fl.get("Flow", []))
            if node.get("Type") == "BlockRandomizer"
        ]
        self.assertTrue(randomizers, "Expected a BlockRandomizer for concept_batcher.")

        # Locate the Williams Latin Square randomizer for 3 concepts -> 6 balanced Group rows.
        williams_rand = None
        for r in randomizers:
            groups = [c for c in r.get("Flow", []) if c.get("Type") == "Group"]
            if len(groups) == 6:
                williams_rand = r
                break

        self.assertIsNotNone(
            williams_rand,
            "Expected a Williams Latin Square BlockRandomizer with 6 Group rows for 3 concepts.",
        )
        assert williams_rand is not None
        self.assertEqual(williams_rand.get("SubSet"), 1)
        self.assertTrue(williams_rand.get("EvenPresentation"))

        rows = [extract_block_sequence(g) for g in williams_rand["Flow"] if g.get("Type") == "Group"]
        self.assertEqual(len(rows), 6, f"Expected 6 Williams rows, got {len(rows)}: {rows}")

        concept_blocks = set(rows[0])
        self.assertEqual(len(concept_blocks), 3, f"Each row must contain 3 distinct concepts: {rows}")
        for idx, row in enumerate(rows):
            self.assertEqual(len(row), 3, f"Row {idx} should visit 3 concept blocks: {row}")
            self.assertEqual(set(row), concept_blocks, f"Row {idx} missing/extra concepts: {row}")

        # 1) Exact positional balance: every concept appears twice in positions 0, 1, and 2.
        for pos in range(3):
            pos_counts = Counter(row[pos] for row in rows)
            self.assertEqual(
                set(pos_counts.values()),
                {2},
                f"Position {pos} is not balanced across concepts: {dict(pos_counts)}",
            )

        # 2) Exact first-order carryover balance (Williams property):
        # Every ordered pair (A, B) with A != B appears adjacently the exact same number of times (2).
        pair_counts: Counter[Tuple[str, str]] = Counter()
        for row in rows:
            for i in range(len(row) - 1):
                pair_counts[(row[i], row[i + 1])] += 1

        expected_pairs = {(a, b) for a in concept_blocks for b in concept_blocks if a != b}
        self.assertEqual(
            set(pair_counts.keys()),
            expected_pairs,
            f"Missing adjacent carryover pairs: {expected_pairs - set(pair_counts.keys())}",
        )
        self.assertEqual(
            set(pair_counts.values()),
            {2},
            f"Williams carryover pairs are not equally balanced: {dict(pair_counts)}",
        )

    def test_screener_inpage_carryforward_and_loop_merge_structures(self) -> None:
        # In-page display logic uses top-level "InPageDisplayLogic" (NOT "DisplayLogic" with inPage: true)
        inpage_sqs = [
            sq for sq in get_elements(self.qsf, "SQ") if "InPageDisplayLogic" in sq.get("Payload", {})
        ]
        self.assertGreaterEqual(len(inpage_sqs), 1, "Expected at least one InPageDisplayLogic question.")
        for sq in inpage_sqs:
            self.assertTrue(sq["Payload"]["InPageDisplayLogic"].get("inPage"))

        # Screener MC single with forced Other text entry, exclusive None, and RecodeValues
        role_sqs = find_sq_by_tag_or_type(self.qsf, export_tag="screener_role")
        self.assertEqual(len(role_sqs), 1)
        role_payload = role_sqs[0]["Payload"]
        self.assertTrue(
            any(
                c.get("TextEntry") == "true" and c.get("TextEntryForceResponse") is True
                for c in role_payload.get("Choices", {}).values()
            ),
            "Expected anchored 'Other' choice with TextEntry='true' and TextEntryForceResponse=True.",
        )
        self.assertTrue(
            any(c.get("ExclusiveAnswer") is True for c in role_payload.get("Choices", {}).values()),
            "Expected exclusive 'None of the above' choice.",
        )
        self.assertTrue(role_payload.get("RecodeValues"), "Expected RecodeValues on q_role.")

        # Screener MC multi with ChoiceRange 1-3
        wf_sqs = find_sq_by_tag_or_type(self.qsf, export_tag="weekly_workflows")
        self.assertEqual(len(wf_sqs), 1)
        wf_val = wf_sqs[0]["Payload"]["Validation"]["Settings"]
        self.assertEqual(wf_val.get("Type"), "ChoiceRange")
        self.assertEqual(str(wf_val.get("MinChoices")), "1")
        self.assertEqual(str(wf_val.get("MaxChoices")), "3")

        # Carry forward Rank Order guarded by SelectedChoicesCount >= 2 using SelectedChoicesTextEntry
        ro_sqs = find_sq_by_tag_or_type(self.qsf, question_type="RO")
        self.assertGreaterEqual(len(ro_sqs), 1, "Expected carry-forward Rank Order question.")
        ro_payload = ro_sqs[0]["Payload"]
        self.assertIn("SelectedChoicesTextEntry", ro_payload.get("DynamicChoices", {}).get("Locator", ""))
        ro_dl_json = json.dumps(ro_payload.get("DisplayLogic", {}))
        self.assertIn("SelectedChoicesCount", ro_dl_json)
        self.assertIn("GreaterThanOrEqual", ro_dl_json)

        # Mixed Carry Forward + static "None of these"
        pain_sqs = find_sq_by_tag_or_type(self.qsf, export_tag="top_painpoint")
        self.assertEqual(len(pain_sqs), 1)
        pain_payload = pain_sqs[0]["Payload"]
        self.assertIn("SelectedChoicesTextEntry", pain_payload.get("DynamicChoices", {}).get("Locator", ""))
        self.assertTrue(
            isinstance(pain_payload.get("Choices"), dict) and len(pain_payload["Choices"]) >= 1,
            "Expected static 'None of these' choice alongside DynamicChoices.",
        )

        # Question-driven Loop & Merge with SelectedChoicesTextEntry + Subset randomization
        loop_blocks = [
            b for b in iter_blocks(self.qsf) if b.get("Options", {}).get("Looping") == "Question"
        ]
        self.assertEqual(len(loop_blocks), 1, "Expected one Question-driven Loop & Merge block.")
        loop_opts = loop_blocks[0]["Options"]["LoopingOptions"]
        self.assertIn("SelectedChoicesTextEntry", loop_opts.get("ChoiceGroupLocator", ""))
        self.assertEqual(loop_opts.get("Randomization"), "Subset")

        # Concept evaluation question types: Matrix/Likert, Matrix/Bipolar, Timing/PageTimer
        self.assertTrue(find_sq_by_tag_or_type(self.qsf, question_type="Matrix", selector="Likert"))
        self.assertTrue(find_sq_by_tag_or_type(self.qsf, question_type="Matrix", selector="Bipolar"))
        self.assertTrue(find_sq_by_tag_or_type(self.qsf, question_type="Timing", selector="PageTimer"))

    def test_codebook_and_mermaid_generators(self) -> None:
        codebook = qsf_compiler.generate_codebook(self.spec, self.qsf)
        self.assertIsInstance(codebook, str)
        self.assertTrue(codebook.strip(), "Codebook output should not be empty.")
        self.assertIn("screener_role", codebook)

        mermaid = qsf_compiler.generate_mermaid(self.qsf)
        self.assertIsInstance(mermaid, str)
        self.assertTrue(mermaid.strip(), "Mermaid output should not be empty.")
        self.assertTrue(
            "flowchart" in mermaid or "graph " in mermaid,
            f"Expected valid Mermaid header, got:\n{mermaid[:200]}",
        )


# ---------------------------------------------------------------------------
# 2. Worked Example #2: MaxDiff + SUS + i18n Study (Harbor Calendar)
# ---------------------------------------------------------------------------


class TestMaxDiffUxStudy(unittest.TestCase):
    spec: Dict[str, Any]
    qsf: Dict[str, Any]

    @classmethod
    def setUpClass(cls) -> None:
        cls.spec = load_json(EXAMPLES_DIR / "maxdiff-ux-study.json")
        cls.qsf = qsf_compiler.compile_spec(cls.spec, tier="free", layout="classic")

    def test_envelope_i18n_and_zero_fatal_lint_in_free_tier(self) -> None:
        issues = qsf_linter.lint_qsf(self.qsf, tier="free", layout="classic")
        fatals = fatal_issues(issues)
        self.assertEqual(
            fatals,
            [],
            f"Expected 0 FATAL lint errors in free tier, got:\n{format_issues(fatals)}",
        )

        so_payload = get_element(self.qsf, "SO")["Payload"]
        avail_langs = so_payload.get("AvailableLanguages", {})
        self.assertIn("EN", avail_langs)
        self.assertIn("ES", avail_langs)

        es_sqs = [
            sq
            for sq in get_elements(self.qsf, "SQ")
            if isinstance(sq.get("Payload", {}).get("Language"), dict)
            and "ES" in sq["Payload"]["Language"]
        ]
        self.assertGreaterEqual(
            len(es_sqs), 3, "Expected Spanish translations on intro, screener, and NPS questions."
        )

    def test_simulator_reachability_screenout_and_balance(self) -> None:
        sim = qsf_simulator.simulate_qsf(self.qsf, runs=200, seed=42)
        self.assertEqual(sim["runs"], 200)
        self.assertGreater(sim["completed"], 0)
        self.assertGreater(sim["screened_out"], 0)
        self.assertEqual(sim["unreachable_blocks"], [])
        self.assertEqual(sim["unreachable_questions"], [])
        self.assertEqual(sim["piped_text_warnings"], [])
        self.assertTrue(sim["randomizer_counts"])
        for rand_id, arm_counts in sim["randomizer_counts"].items():
            counts = list(arm_counts.values())
            self.assertGreater(min(counts), 0, f"Randomizer {rand_id} had an unvisited arm: {arm_counts}")
            self.assertLessEqual(
                max(counts) - min(counts),
                2,
                f"EvenPresentation randomizer {rand_id} appears unbalanced: {arm_counts}",
            )

    def test_maxdiff_exact_matrix_count_and_exclusivity(self) -> None:
        maxdiff_sqs = find_sq_by_tag_or_type(self.qsf, question_type="Matrix", selector="MaxDiff")
        expected_count = 4 * 6  # versions * tasks_per_respondent
        self.assertEqual(
            len(maxdiff_sqs),
            expected_count,
            f"Expected {expected_count} Matrix/MaxDiff questions, found {len(maxdiff_sqs)}.",
        )
        for sq in maxdiff_sqs:
            p = sq["Payload"]
            choices = p.get("Choices", {})
            answers = p.get("Answers", {})
            self.assertEqual(len(choices), 4, f"{sq['PrimaryAttribute']} should have 4 items_per_set.")
            self.assertEqual(len(answers), 2, f"{sq['PrimaryAttribute']} should have 2 Best/Worst columns.")
            for cid, cobj in choices.items():
                self.assertIs(
                    cobj.get("ExclusiveAnswer"),
                    True,
                    f"{sq['PrimaryAttribute']} row {cid} missing ExclusiveAnswer: true.",
                )
            for aid, aobj in answers.items():
                self.assertIs(
                    aobj.get("ExclusiveAnswer"),
                    True,
                    f"{sq['PrimaryAttribute']} col {aid} missing ExclusiveAnswer: true.",
                )
            self.assertEqual(
                p.get("Validation", {}).get("Settings", {}).get("ForceResponse"),
                "ON",
                f"{sq['PrimaryAttribute']} should have ForceResponse: ON.",
            )

    def test_sus_macro_10_items_and_alternating_grading_data(self) -> None:
        sco = get_element(self.qsf, "SCO")["Payload"]
        cats = sco.get("ScoringCategories", [])
        self.assertTrue(cats, "Expected ScoringCategories in SCO element.")
        sus_cat = next(
            (c for c in cats if "sus" in str(c.get("Name", "")).lower() or "sus" in str(c.get("ID", "")).lower()),
            cats[0],
        )
        sc_id = sus_cat["ID"]
        self.assertTrue(sc_id.startswith("SC_"), f"Unexpected scoring category ID: {sc_id}")

        vectors = extract_sus_item_scores(self.qsf, sc_id)
        self.assertEqual(
            len(vectors),
            10,
            f"Expected 10 SUS items with GradingData for {sc_id}, found {len(vectors)}.",
        )
        for idx, vec in enumerate(vectors):
            self.assertEqual(len(vec), 5, f"SUS item {idx + 1} should have 5 graded scale points: {vec}")
            if idx % 2 == 0:
                # Odd item (1, 3, 5, 7, 9): positively worded -> strictly ascending (e.g., 0,1,2,3,4)
                self.assertEqual(
                    vec,
                    sorted(vec),
                    f"SUS odd item {idx + 1} must be positively scored (ascending): {vec}",
                )
                self.assertLess(vec[0], vec[-1], f"SUS odd item {idx + 1} must increase across scale: {vec}")
            else:
                # Even item (2, 4, 6, 8, 10): negatively worded -> strictly descending (e.g., 4,3,2,1,0)
                self.assertEqual(
                    vec,
                    sorted(vec, reverse=True),
                    f"SUS even item {idx + 1} must be reverse-scored (descending): {vec}",
                )
                self.assertGreater(vec[0], vec[-1], f"SUS even item {idx + 1} must decrease across scale: {vec}")
            # Mirror symmetry between item 1 (positive) and item 2 (reverse)
            if idx == 1:
                self.assertEqual(
                    vectors[0],
                    list(reversed(vectors[1])),
                    f"SUS positive and reverse weights should mirror each other: {vectors[0]} vs {vectors[1]}",
                )

    def test_pgr_nps_skip_logic_valid_number_and_score_piping(self) -> None:
        # Native ValidNumber on TE without SubSelector
        te_sqs = find_sq_by_tag_or_type(self.qsf, export_tag="meetings_per_week")
        self.assertEqual(len(te_sqs), 1)
        te_payload = te_sqs[0]["Payload"]
        self.assertNotIn("SubSelector", te_payload)
        self.assertEqual(te_payload["Validation"]["Settings"].get("Type"), "ContentType")
        self.assertEqual(te_payload["Validation"]["Settings"].get("ContentType"), "ValidNumber")

        # SkipLogic in BL with required QuestionID
        skip_rules = []
        for block in iter_blocks(self.qsf):
            for be in block.get("BlockElements", []):
                if isinstance(be, dict) and be.get("SkipLogic"):
                    skip_rules.extend(be["SkipLogic"])
        self.assertGreaterEqual(len(skip_rules), 1, "Expected SkipLogic rule in BL.")
        self.assertTrue(skip_rules[0].get("QuestionID"), "SkipLogic[0] must include QuestionID.")
        self.assertEqual(skip_rules[0].get("SkipToDestination"), "ENDOFBLOCK")

        # PGR (Pick, Group, and Rank)
        pgr_sqs = find_sq_by_tag_or_type(self.qsf, question_type="PGR", selector="DragAndDrop")
        self.assertEqual(len(pgr_sqs), 1)
        pgr_payload = pgr_sqs[0]["Payload"]
        self.assertEqual(pgr_payload.get("SubSelector"), "NoColumns")
        self.assertEqual(len(pgr_payload.get("Groups", [])), 3)
        self.assertEqual(len(pgr_payload.get("Choices", {})), 6)

        # NPS (0-10)
        nps_sqs = find_sq_by_tag_or_type(self.qsf, question_type="MC", selector="NPS")
        self.assertEqual(len(nps_sqs), 1)
        self.assertEqual(len(nps_sqs[0]["Payload"].get("Choices", [])), 11)

        # DB piping ${score:sus_score} -> ${gr://SC_.../Score}
        db_sqs = find_sq_by_tag_or_type(self.qsf, export_tag="sus_summary_display")
        self.assertEqual(len(db_sqs), 1)
        db_text = db_sqs[0]["Payload"].get("QuestionText", "")
        self.assertIn("${gr://SC_", db_text)
        self.assertNotIn("${score:", db_text)

    def test_codebook_and_mermaid_generators(self) -> None:
        codebook = qsf_compiler.generate_codebook(self.spec, self.qsf)
        self.assertIsInstance(codebook, str)
        self.assertTrue(codebook.strip())
        self.assertIn("harbor_nps", codebook)

        mermaid = qsf_compiler.generate_mermaid(self.qsf)
        self.assertIsInstance(mermaid, str)
        self.assertTrue(mermaid.strip())
        self.assertTrue("flowchart" in mermaid or "graph " in mermaid)


# ---------------------------------------------------------------------------
# 3. Adversarial Linter Mutation Tests (19 Live-Calibrated Traps)
# ---------------------------------------------------------------------------


class TestAdversarialLinterMutations(unittest.TestCase):
    base_concept: Dict[str, Any]
    base_maxdiff: Dict[str, Any]

    @classmethod
    def setUpClass(cls) -> None:
        concept_spec = load_json(EXAMPLES_DIR / "concept-batching-study.json")
        maxdiff_spec = load_json(EXAMPLES_DIR / "maxdiff-ux-study.json")
        cls.base_concept = qsf_compiler.compile_spec(concept_spec, tier="free", layout="classic")
        cls.base_maxdiff = qsf_compiler.compile_spec(maxdiff_spec, tier="free", layout="classic")

    def _assert_fatal(
        self,
        mutated_qsf: Dict[str, Any],
        label: str,
        *,
        expected_code: Optional[str] = None,
        tier: str = "free",
        layout: str = "classic",
    ) -> None:
        issues = qsf_linter.lint_qsf(mutated_qsf, tier=tier, layout=layout)
        fatals = fatal_issues(issues)
        self.assertTrue(
            len(fatals) >= 1,
            f"Linter failed to emit FATAL for mutation [{label}] (tier={tier}). "
            f"All issues:\n{format_issues(issues)}",
        )
        if expected_code is not None:
            fatal_codes = {i.code for i in fatals}
            self.assertIn(
                expected_code,
                fatal_codes,
                f"Expected FATAL code {expected_code!r} for mutation [{label}], "
                f"got {sorted(fatal_codes)}. All issues:\n{format_issues(issues)}",
            )

    def _assert_no_fatal(
        self,
        mutated_qsf: Dict[str, Any],
        label: str,
        *,
        tier: str = "enterprise",
        layout: str = "classic",
    ) -> None:
        issues = qsf_linter.lint_qsf(mutated_qsf, tier=tier, layout=layout)
        fatals = fatal_issues(issues)
        self.assertEqual(
            fatals,
            [],
            f"Expected 0 FATAL issues for [{label}] in tier={tier}, got:\n{format_issues(fatals)}",
        )

    def test_01_missing_question_id_in_skip_logic(self) -> None:
        qsf = copy.deepcopy(self.base_maxdiff)
        mutated = False
        for block in iter_blocks(qsf):
            for be in block.get("BlockElements", []):
                if isinstance(be, dict) and be.get("SkipLogic"):
                    be["SkipLogic"][0].pop("QuestionID", None)
                    mutated = True
                    break
            if mutated:
                break
        self.assertTrue(mutated, "Could not locate SkipLogic[0] to mutate.")
        self._assert_fatal(qsf, "Missing QuestionID in SkipLogic[0]", expected_code="B6")

    def test_02_conjunction_typo_instead_of_conjuction(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        fl = get_element(qsf, "FL")["Payload"]
        branch = next(n for n in iter_flow_nodes(fl["Flow"]) if n.get("Type") == "Branch")
        cond_set = branch["BranchLogic"]["0"]
        cond_0 = copy.deepcopy(cond_set["0"])
        cond_0["Conjunction"] = "And"  # Invalid! Qualtrics requires "Conjuction"
        cond_0.pop("Conjuction", None)
        cond_set["1"] = cond_0
        self._assert_fatal(qsf, "'Conjunction' instead of 'Conjuction'", expected_code="E1")

    def test_03_inpage_true_under_display_logic(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        sq = next(s for s in get_elements(qsf, "SQ") if "InPageDisplayLogic" in s["Payload"])
        logic = sq["Payload"].pop("InPageDisplayLogic")
        logic["inPage"] = True
        sq["Payload"]["DisplayLogic"] = logic
        self._assert_fatal(
            qsf,
            "'inPage': true under 'DisplayLogic' instead of 'InPageDisplayLogic'",
            expected_code="E2",
        )

    def test_04_dynamic_choices_selected_choices_entered_text(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        sq = next(s for s in get_elements(qsf, "SQ") if "DynamicChoices" in s["Payload"])
        loc = sq["Payload"]["DynamicChoices"]["Locator"]
        sq["Payload"]["DynamicChoices"]["Locator"] = loc.replace(
            "SelectedChoicesTextEntry", "SelectedChoicesEnteredText"
        )
        self._assert_fatal(
            qsf,
            "DynamicChoices.Locator using SelectedChoicesEnteredText",
            expected_code="E6",
        )

    def test_05_looping_options_choice_group_locator_entered_text(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        loop_block = next(
            b for b in iter_blocks(qsf) if b.get("Options", {}).get("Looping") == "Question"
        )
        opts = loop_block["Options"]["LoopingOptions"]
        opts["ChoiceGroupLocator"] = opts["ChoiceGroupLocator"].replace(
            "SelectedChoicesTextEntry", "SelectedChoicesEnteredText"
        )
        if "Locator" in opts:
            opts["Locator"] = opts["Locator"].replace(
                "SelectedChoicesTextEntry", "SelectedChoicesEnteredText"
            )
        self._assert_fatal(
            qsf,
            "LoopingOptions.ChoiceGroupLocator using SelectedChoicesEnteredText",
            expected_code="B11",
        )

    def test_06_te_question_with_subselector(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        te_sq = next(s for s in get_elements(qsf, "SQ") if s["Payload"].get("QuestionType") == "TE")
        te_sq["Payload"]["SubSelector"] = "SL"
        self._assert_fatal(qsf, "TE question carrying SubSelector: 'SL'", expected_code="D3")

    def test_07_language_empty_dict_instead_of_list(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        sq = get_elements(qsf, "SQ")[0]
        sq["Payload"]["Language"] = {}
        self._assert_fatal(qsf, "Language: {} empty dict instead of []", expected_code="D5")

    def test_08_logic_type_embedded_data_instead_of_embedded_field(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        fl = get_element(qsf, "FL")["Payload"]
        branch = next(n for n in iter_flow_nodes(fl["Flow"]) if n.get("Type") == "Branch")
        branch["BranchLogic"]["0"]["0"] = {
            "LogicType": "EmbeddedData",  # Invalid! Must be "EmbeddedField"
            "LeftOperand": "assigned_batch",
            "Operator": "EqualTo",
            "RightOperand": "batch_1",
            "Type": "Expression",
            "Description": "Invalid EmbeddedData LogicType",
        }
        self._assert_fatal(
            qsf,
            "LogicType: 'EmbeddedData' instead of 'EmbeddedField'",
            expected_code="E3",
        )

    def test_09_embedded_data_invalid_variable_types(self) -> None:
        for bad_type in ("TextSet", "Number"):
            with self.subTest(bad_variable_type=bad_type):
                qsf = copy.deepcopy(self.base_concept)
                fl = get_element(qsf, "FL")["Payload"]
                ed_node = next(
                    n for n in iter_flow_nodes(fl["Flow"]) if n.get("Type") == "EmbeddedData" and n.get("EmbeddedData")
                )
                ed_node["EmbeddedData"][0]["VariableType"] = bad_type
                self._assert_fatal(qsf, f"EmbeddedData.VariableType: {bad_type!r}", expected_code="C8")

    def test_10_branch_logic_carrying_inpage_false(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        fl = get_element(qsf, "FL")["Payload"]
        branch = next(n for n in iter_flow_nodes(fl["Flow"]) if n.get("Type") == "Branch")
        branch["BranchLogic"]["inPage"] = False
        self._assert_fatal(qsf, "BranchLogic carrying 'inPage': false", expected_code="C6")

    def test_11_custom_validation_ve_custom_validation_0_with_null_library(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        sq = next(s for s in get_elements(qsf, "SQ") if s["Payload"].get("QuestionType") == "TE")
        qid = sq["PrimaryAttribute"]
        sq["Payload"]["Validation"]["Settings"]["Type"] = "CustomValidation"
        sq["Payload"]["Validation"]["Settings"]["CustomValidation"] = {
            "Logic": {
                "0": {
                    "0": {
                        "LogicType": "Question",
                        "QuestionID": qid,
                        "QuestionIDFromLocator": qid,
                        "QuestionIsInLoop": "no",
                        "ChoiceLocator": f"q://{qid}/ChoiceTextEntryValue",
                        "LeftOperand": f"q://{qid}/ChoiceTextEntryValue",
                        "Operator": "NotEmpty",
                        "Type": "Expression",
                    },
                    "Type": "If",
                },
                "Type": "BooleanExpression",
            },
            "Message": {
                "description": "Broken default custom validation key",
                "libraryID": None,
                "messageID": None,
                "subMessageID": "VE_CUSTOM_VALIDATION_0",
            },
        }
        self._assert_fatal(
            qsf,
            "CustomValidation subMessageID == 'VE_CUSTOM_VALIDATION_0' with libraryID: null",
            expected_code="D9",
        )

    def test_12_fl_properties_count_lower_than_max_fl_id(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        fl = get_element(qsf, "FL")["Payload"]
        fl["Properties"]["Count"] = 1
        self._assert_fatal(qsf, "FL.Payload.Properties.Count lower than max FL_N", expected_code="C3")

    def test_13_qc_secondary_attribute_lower_than_max_qid(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        qc = get_element(qsf, "QC")
        qc["SecondaryAttribute"] = "1"
        self._assert_fatal(qsf, "QC.SecondaryAttribute lower than max QID", expected_code="D2")

    def test_14_next_choice_id_less_than_or_equal_max_choice_key(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        mc_sq = next(
            s
            for s in get_elements(qsf, "SQ")
            if s["Payload"].get("QuestionType") == "MC"
            and isinstance(s["Payload"].get("Choices"), dict)
            and len(s["Payload"]["Choices"]) >= 2
        )
        max_key = max(int(k) for k in mc_sq["Payload"]["Choices"].keys() if str(k).isdigit())
        mc_sq["Payload"]["NextChoiceId"] = max_key
        self._assert_fatal(qsf, "NextChoiceId <= max(choice keys)", expected_code="D8")

    def test_15_randomize_questions_random_all(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        block = next(b for b in iter_blocks(qsf) if b.get("Type") != "Trash")
        block.setdefault("Options", {})["RandomizeQuestions"] = "RandomAll"
        self._assert_fatal(qsf, "RandomizeQuestions: 'RandomAll'", expected_code="B8")

    def test_16_question_js_free_fatal_vs_enterprise_allowed(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        sq = get_elements(qsf, "SQ")[0]
        sq["Payload"]["QuestionJS"] = "Qualtrics.SurveyEngine.addOnload(function() {});"
        self._assert_fatal(qsf, "QuestionJS in tier='free'", expected_code="F1", tier="free")
        self._assert_no_fatal(qsf, "QuestionJS in tier='enterprise'", tier="enterprise")

    def test_17_end_survey_redirect_free_fatal_vs_enterprise_allowed(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        fl = get_element(qsf, "FL")["Payload"]
        eos_nodes = [n for n in iter_flow_nodes(fl["Flow"]) if n.get("Type") == "EndSurvey"]
        eos = next(
            (n for n in reversed(eos_nodes) if n.get("Options", {}).get("Screenout") != "Yes"),
            eos_nodes[-1],
        )
        eos["EndingType"] = "Advanced"
        eos.setdefault("Options", {}).update(
            {
                "Advanced": "true",
                "SurveyTermination": "Redirect",
                "EOSRedirectURL": "https://example.org/complete?pid=${e://Field/participant_id}",
            }
        )
        self._assert_fatal(qsf, "EndSurvey Redirect in tier='free'", expected_code="F2", tier="free")
        self._assert_no_fatal(qsf, "EndSurvey Redirect in tier='enterprise'", tier="enterprise")

    def test_18_operator_greater_than_or_equal_to(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        ro_sq = next(s for s in get_elements(qsf, "SQ") if s["Payload"].get("QuestionType") == "RO")
        expr = ro_sq["Payload"]["DisplayLogic"]["0"]["0"]
        expr["Operator"] = "GreaterThanOrEqualTo"  # Invalid! Must be "GreaterThanOrEqual"
        self._assert_fatal(qsf, "Operator: 'GreaterThanOrEqualTo'", expected_code="E4")

    def test_19_question_is_in_loop_boolean_false(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        fl = get_element(qsf, "FL")["Payload"]
        branch = next(n for n in iter_flow_nodes(fl["Flow"]) if n.get("Type") == "Branch")
        expr = branch["BranchLogic"]["0"]["0"]
        self.assertEqual(expr.get("LogicType"), "Question")
        expr["QuestionIsInLoop"] = False  # Invalid! Must be string "no" or "yes"
        self._assert_fatal(qsf, "QuestionIsInLoop: false (bool instead of 'no')", expected_code="E5")

    def test_20_misplaced_skip_logic_on_sq_payload(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        sq = get_elements(qsf, "SQ")[0]
        sq["Payload"]["SkipLogic"] = [
            {"QuestionID": sq["PrimaryAttribute"], "SkipToDestination": "ENDOFBLOCK"}
        ]
        self._assert_fatal(qsf, "Misplaced SQ.Payload.SkipLogic", expected_code="B12")

    def test_21_inpage_display_logic_with_inpage_false(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        sq = next(s for s in get_elements(qsf, "SQ") if "InPageDisplayLogic" in s["Payload"])
        sq["Payload"]["InPageDisplayLogic"]["inPage"] = False
        self._assert_fatal(qsf, "InPageDisplayLogic with inPage: false", expected_code="E11")

    def test_22_block_randomizer_boolean_subset_true(self) -> None:
        qsf = copy.deepcopy(self.base_concept)
        fl = get_element(qsf, "FL")["Payload"]
        rand = next(n for n in iter_flow_nodes(fl["Flow"]) if n.get("Type") == "BlockRandomizer")
        rand["SubSet"] = True  # Python bool is a subclass of int; must be rejected!
        self._assert_fatal(qsf, "BlockRandomizer SubSet: true (bool)", expected_code="C5")


# ---------------------------------------------------------------------------
# 4. Golden Fixture Compatibility Tests (Real Live-Calibrated Exports)
# ---------------------------------------------------------------------------


class TestGoldenFixtureCompatibility(unittest.TestCase):
    GOLDEN_FILES = [
        ("golden_calib_A_native.qsf", "calib-A", set()),
        ("reexported_calib_B.qsf", "calib-B", set()),
        ("native-blank-baseline-2026.qsf", "native-blank-baseline-2026", set()),
        ("native_lowpri_captured.qsf", "native-blank-baseline-2026", set()),
        # golden_calibrated_v2.qsf intentionally retains the Pass #1 VE_CUSTOM_VALIDATION_0 fixture
        ("golden_calibrated_v2.qsf", "kitchen-sink-v2", {"D9"}),
    ]

    def test_golden_fixtures_lint_simulate_and_inspect(self) -> None:
        existing = [
            (CALIBRATION_DIR / fname, expected_title, expected_fatal_codes)
            for fname, expected_title, expected_fatal_codes in self.GOLDEN_FILES
            if (CALIBRATION_DIR / fname).is_file()
        ]
        if not existing:
            self.skipTest("Calibration golden fixtures not present on disk.")

        inspect_script = SCRIPTS_DIR / "qsf_inspect.py"
        for fixture_path, expected_title, expected_fatal_codes in existing:
            with self.subTest(fixture=fixture_path.name):
                qsf = load_json(fixture_path)
                self.assertEqual(qsf["SurveyEntry"]["SurveyName"], expected_title)

                # 1) Linter enforces exact expected FATAL set on real Qualtrics exports
                issues = qsf_linter.lint_qsf(qsf, tier="enterprise", layout="classic")
                self.assertIsInstance(issues, list)
                for issue in issues:
                    self.assertIn(issue.severity, {"FATAL", "WARNING"})
                    self.assertIsInstance(issue.code, str)
                    self.assertIsInstance(issue.message, str)
                fatals = fatal_issues(issues)
                actual_fatal_codes = {i.code for i in fatals}
                self.assertEqual(
                    actual_fatal_codes,
                    expected_fatal_codes,
                    f"Unexpected FATAL lint codes on {fixture_path.name}: "
                    f"expected {sorted(expected_fatal_codes)}, got {sorted(actual_fatal_codes)}.\n"
                    f"{format_issues(fatals)}",
                )

                # 2) Simulator verifies full reachability on real Qualtrics exports
                sim = qsf_simulator.simulate_qsf(qsf, runs=50, seed=42)
                for key in (
                    "runs",
                    "completed",
                    "screened_out",
                    "unreachable_blocks",
                    "unreachable_questions",
                    "randomizer_counts",
                    "piped_text_warnings",
                ):
                    self.assertIn(key, sim)
                self.assertEqual(
                    sim["unreachable_blocks"],
                    [],
                    f"Unexpected unreachable blocks in {fixture_path.name}: {sim['unreachable_blocks']}",
                )
                self.assertEqual(
                    sim["unreachable_questions"],
                    [],
                    f"Unexpected unreachable questions in {fixture_path.name}: {sim['unreachable_questions']}",
                )

                # 3) qsf_inspect.py CLI handles list BL.Payload cleanly across summary, --mermaid, --codebook
                for extra_args in ([], ["--mermaid"], ["--codebook"]):
                    proc = subprocess.run(
                        [sys.executable, str(inspect_script), str(fixture_path), *extra_args],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(
                        proc.returncode,
                        0,
                        f"qsf_inspect.py {extra_args} failed on {fixture_path.name}:\n"
                        f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
                    )
                    self.assertTrue(
                        proc.stdout.strip(),
                        f"qsf_inspect.py {extra_args} produced empty output on {fixture_path.name}.",
                    )


# ---------------------------------------------------------------------------
# 5. Regression Tests (Simulator, Auto-Flow, SkipLogic, Williams, Sliders)
# ---------------------------------------------------------------------------


class TestRegressions(unittest.TestCase):
    def test_simulator_reports_unreachable_question_with_impossible_display_logic(self) -> None:
        spec = {
            "survey": {"title": "Dead Code Regression", "tier": "free", "layout": "classic"},
            "embedded_data": [{"name": "never_true", "type": "string", "value": "no"}],
            "blocks": {
                "main": {
                    "title": "Main Block",
                    "questions": [
                        {
                            "id": "q_alive",
                            "type": "mc_single",
                            "text": "Visible question",
                            "required": "force",
                            "choices": [
                                {"id": "a", "label": "Option A"},
                                {"id": "b", "label": "Option B"},
                            ],
                        },
                        {
                            "id": "q_dead",
                            "type": "te_single",
                            "text": "Unreachable question",
                            "display_if": {"ed": "never_true", "op": "eq", "value": "yes"},
                        },
                    ],
                }
            },
            "flow": [{"block": "main"}],
        }
        qsf = qsf_compiler.compile_spec(spec, tier="free", layout="classic")
        self.assertEqual(fatal_issues(qsf_linter.lint_qsf(qsf, tier="free")), [])

        alive_qid = find_sq_by_tag_or_type(qsf, export_tag="q_alive")[0]["PrimaryAttribute"]
        dead_qid = find_sq_by_tag_or_type(qsf, export_tag="q_dead")[0]["PrimaryAttribute"]

        sim = qsf_simulator.simulate_qsf(qsf, runs=50, seed=42)
        self.assertEqual(sim["unreachable_blocks"], [])
        self.assertIn(dead_qid, sim["unreachable_questions"])
        self.assertNotIn(alive_qid, sim["unreachable_questions"])

    def test_auto_flow_with_macro_does_not_duplicate_macro_blocks(self) -> None:
        spec = {
            "survey": {"title": "Auto Flow Macro Regression", "tier": "free", "layout": "classic"},
            "blocks": {
                "intro": {
                    "title": "Intro",
                    "questions": [{"id": "q_intro", "type": "db", "text": "Welcome"}],
                }
            },
            "macros": [
                {
                    "type": "concept_batcher",
                    "id": "batch_auto",
                    "mode": "flat_k_of_n",
                    "batch_size": 1,
                    "concepts": [
                        {"id": "c1", "title": "Concept 1", "description": "First concept"},
                        {"id": "c2", "title": "Concept 2", "description": "Second concept"},
                    ],
                    "evaluation_questions": [
                        {
                            "id": "appeal",
                            "type": "mc_single",
                            "text": "Appeal of {{title}}?",
                            "required": "force",
                            "choices": [{"id": "low", "label": "Low"}, {"id": "high", "label": "High"}],
                        }
                    ],
                    "include_timing": False,
                }
            ],
            # Intentionally omit "flow" to exercise auto-flow generation
        }
        qsf = qsf_compiler.compile_spec(spec, tier="free", layout="classic")
        fatals = fatal_issues(qsf_linter.lint_qsf(qsf, tier="free"))
        self.assertEqual(fatals, [], f"Unexpected FATALs:\n{format_issues(fatals)}")

        top_flow = get_element(qsf, "FL")["Payload"]["Flow"]
        randomizers = [n for n in top_flow if n.get("Type") == "BlockRandomizer"]
        self.assertEqual(len(randomizers), 1, "Expected exactly one macro BlockRandomizer in auto-flow.")
        macro_block_ids = {
            n["ID"]
            for n in iter_flow_nodes(randomizers[0].get("Flow", []))
            if n.get("Type") in ("Block", "Standard") and n.get("ID")
        }
        self.assertEqual(len(macro_block_ids), 2)

        top_level_block_ids = [
            n["ID"] for n in top_flow if n.get("Type") in ("Block", "Standard") and n.get("ID")
        ]
        duplicated = macro_block_ids.intersection(top_level_block_ids)
        self.assertEqual(
            duplicated,
            set(),
            f"Macro blocks were duplicated at top level before randomizer: {duplicated}",
        )

        sim = qsf_simulator.simulate_qsf(qsf, runs=40, seed=42)
        self.assertEqual(sim["unreachable_blocks"], [])
        self.assertEqual(sim["unreachable_questions"], [])

    def test_skip_logic_numeric_text_emits_right_operand(self) -> None:
        spec = {
            "survey": {"title": "SkipLogic RightOperand Regression", "tier": "free", "layout": "classic"},
            "blocks": {
                "main": {
                    "title": "Main",
                    "questions": [
                        {
                            "id": "q_score",
                            "type": "te_single",
                            "text": "Enter a score between 0 and 100:",
                            "required": "force",
                            "validation": {"type": "number", "min": 0, "max": 100, "decimals": 0},
                            "skip_logic": [
                                {
                                    "when": {"q": "q_score", "field": "text", "op": "gte", "value": "50"},
                                    "to": "end_of_block",
                                }
                            ],
                        },
                        {
                            "id": "q_low_followup",
                            "type": "te_single",
                            "text": "Why was your score below 50?",
                        },
                    ],
                }
            },
            "flow": [{"block": "main"}],
        }
        qsf = qsf_compiler.compile_spec(spec, tier="free", layout="classic")
        fatals = fatal_issues(qsf_linter.lint_qsf(qsf, tier="free"))
        self.assertEqual(fatals, [], f"Unexpected FATALs:\n{format_issues(fatals)}")

        q_score_qid = find_sq_by_tag_or_type(qsf, export_tag="q_score")[0]["PrimaryAttribute"]
        skip_rules: List[Dict[str, Any]] = []
        for blk in iter_blocks(qsf):
            for be in blk.get("BlockElements", []):
                if isinstance(be, dict) and be.get("QuestionID") == q_score_qid and be.get("SkipLogic"):
                    skip_rules.extend(be["SkipLogic"])

        self.assertEqual(len(skip_rules), 1)
        self.assertEqual(skip_rules[0].get("QuestionID"), q_score_qid)
        self.assertEqual(skip_rules[0].get("Condition"), "GreaterThanOrEqual")
        self.assertEqual(skip_rules[0].get("RightOperand"), "50")
        self.assertEqual(skip_rules[0].get("SkipToDestination"), "ENDOFBLOCK")

    def test_williams_latin_square_full_rows_ignore_batch_size(self) -> None:
        spec = {
            "survey": {"title": "Williams 4-Concept Full Row Regression", "tier": "free", "layout": "classic"},
            "macros": [
                {
                    "type": "concept_batcher",
                    "id": "wls4",
                    "mode": "williams_latin_square",
                    "batch_size": 2,  # Must be ignored for williams_latin_square
                    "even_presentation": True,
                    "concepts": [
                        {"id": f"c{i}", "title": f"Concept {i}", "description": f"Desc {i}"}
                        for i in range(1, 5)
                    ],
                    "evaluation_questions": [
                        {
                            "id": "rating",
                            "type": "mc_single",
                            "text": "Rate {{title}}",
                            "required": "force",
                            "choices": [{"id": "1", "label": "Low"}, {"id": "5", "label": "High"}],
                        }
                    ],
                    "include_timing": False,
                }
            ],
            "flow": [{"macro": "wls4"}],
        }
        qsf = qsf_compiler.compile_spec(spec, tier="free", layout="classic")
        fatals = fatal_issues(qsf_linter.lint_qsf(qsf, tier="free"))
        self.assertEqual(fatals, [], f"Unexpected FATALs:\n{format_issues(fatals)}")

        fl = get_element(qsf, "FL")["Payload"]
        rand = next(n for n in iter_flow_nodes(fl["Flow"]) if n.get("Type") == "BlockRandomizer")
        groups = [c for c in rand["Flow"] if c.get("Type") == "Group"]
        self.assertEqual(len(groups), 4, "Even N=4 Williams Latin Square must emit exactly 4 rows.")

        rows = [extract_block_sequence(g) for g in groups]
        concept_blocks = set(rows[0])
        self.assertEqual(len(concept_blocks), 4, f"Each Williams row must contain all 4 concepts: {rows}")
        for idx, row in enumerate(rows):
            self.assertEqual(len(row), 4, f"Row {idx} was truncated instead of visiting all 4 concepts: {row}")
            self.assertEqual(set(row), concept_blocks)

        # Positional balance (each concept appears once in each of the 4 positions)
        for pos in range(4):
            pos_counts = Counter(row[pos] for row in rows)
            self.assertEqual(set(pos_counts.values()), {1})

        # Immediate carryover balance (each of the 12 ordered pairs appears once)
        pair_counts: Counter[Tuple[str, str]] = Counter()
        for row in rows:
            for i in range(len(row) - 1):
                pair_counts[(row[i], row[i + 1])] += 1
        expected_pairs = {(a, b) for a in concept_blocks for b in concept_blocks if a != b}
        self.assertEqual(set(pair_counts.keys()), expected_pairs)
        self.assertEqual(set(pair_counts.values()), {1})

    def test_slider_and_star_rating_rows_and_stars_fields(self) -> None:
        spec = {
            "survey": {"title": "Slider Rows & Stars Regression", "tier": "free", "layout": "classic"},
            "blocks": {
                "ratings": {
                    "title": "Ratings",
                    "questions": [
                        {
                            "id": "q_slider_rows",
                            "type": "slider",
                            "text": "Rate each attribute from 0 to 100:",
                            "min": 0,
                            "max": 100,
                            "rows": [
                                {"id": "speed", "label": "Speed"},
                                {"id": "design", "label": "Design"},
                            ],
                        },
                        {
                            "id": "q_stars_7",
                            "type": "star_rating",
                            "text": "Give a star rating out of 7:",
                            "stars": 7,
                            "rows": [{"id": "overall", "label": "Overall quality"}],
                        },
                    ],
                }
            },
            "flow": [{"block": "ratings"}],
        }
        qsf = qsf_compiler.compile_spec(spec, tier="free", layout="classic")
        fatals = fatal_issues(qsf_linter.lint_qsf(qsf, tier="free"))
        self.assertEqual(fatals, [], f"Unexpected FATALs:\n{format_issues(fatals)}")

        slider_p = find_sq_by_tag_or_type(qsf, export_tag="q_slider_rows")[0]["Payload"]
        self.assertEqual(len(slider_p["Choices"]), 2)
        self.assertEqual(slider_p["Choices"]["1"]["Display"], "Speed")
        self.assertEqual(slider_p["Choices"]["2"]["Display"], "Design")

        stars_p = find_sq_by_tag_or_type(qsf, export_tag="q_stars_7")[0]["Payload"]
        self.assertEqual(len(stars_p["Choices"]), 1)
        self.assertEqual(stars_p["Choices"]["1"]["Display"], "Overall quality")
        self.assertEqual(stars_p["Configuration"].get("StarCount"), 7)


# ---------------------------------------------------------------------------
# 6. Expanded Coverage: Untested Macros, Question Types, Logic & Simple Layout
# ---------------------------------------------------------------------------


class TestExpandedMacrosQuestionTypesAndLogic(unittest.TestCase):
    def test_all_macros_question_types_logic_math_and_toc(self) -> None:
        spec = {
            "survey": {
                "title": "Comprehensive Coverage Study",
                "language": "EN",
                "tier": "free",
                "layout": "classic",
            },
            "embedded_data": [
                {"name": "cohort", "type": "nominal", "value": "alpha"},
                {"name": "weighted_score", "type": "scale", "value": ""},
            ],
            "scoring_categories": [
                {"id": "heart_score", "name": "HEART_Score", "description": "5-dimension HEART score"},
            ],
            "blocks": {
                "base_block": {
                    "title": "Base & Telemetry",
                    "questions": [
                        {"id": "q_meta", "type": "meta", "text": "Browser Meta"},
                        {
                            "id": "q_base",
                            "type": "mc_single",
                            "text": "Select your primary segment:",
                            "required": "force",
                            "choices": [
                                {"id": "opt_a", "label": "Alpha", "recode": 1},
                                {"id": "opt_b", "label": "Beta", "recode": 2},
                                {"id": "opt_c", "label": "Gamma", "recode": 3},
                            ],
                        },
                    ],
                },
                "toc_questions": {
                    "title": "Advanced Question Types",
                    "questions": [
                        {
                            "id": "q_mat_profile",
                            "type": "matrix_profile",
                            "text": "Evaluate each dimension on its tailored scale:",
                            "rows": [
                                {
                                    "id": "speed",
                                    "label": "Speed",
                                    "answers": [{"id": "slow", "label": "Slow"}, {"id": "fast", "label": "Fast"}],
                                },
                                {
                                    "id": "clarity",
                                    "label": "Clarity",
                                    "answers": [{"id": "foggy", "label": "Unclear"}, {"id": "sharp", "label": "Clear"}],
                                },
                            ],
                        },
                        {
                            "id": "q_mat_cs",
                            "type": "matrix_cs",
                            "text": "Allocate hours across workflows:",
                            "rows": [{"id": "r1", "label": "Planning"}, {"id": "r2", "label": "Review"}],
                            "answers": [{"id": "a1", "label": "Mon-Wed"}, {"id": "a2", "label": "Thu-Fri"}],
                        },
                        {
                            "id": "q_mat_te",
                            "type": "matrix_te",
                            "text": "Enter notes per platform:",
                            "rows": [{"id": "web", "label": "Web"}, {"id": "mob", "label": "Mobile"}],
                            "answers": [{"id": "pro", "label": "Pro"}, {"id": "con", "label": "Con"}],
                        },
                        {
                            "id": "q_sbs",
                            "type": "side_by_side",
                            "text": "Rate importance and satisfaction:",
                            "rows": [{"id": "sync", "label": "Sync"}, {"id": "search", "label": "Search"}],
                            "columns": [
                                {"title": "Importance", "answers": ["Low", "Medium", "High"]},
                                {"title": "Satisfaction", "answers": ["Poor", "Fair", "Great"], "multi": True},
                            ],
                        },
                        {
                            "id": "q_slider",
                            "type": "slider",
                            "text": "Confidence level:",
                            "min": 0,
                            "max": 100,
                            "rows": [{"id": "conf", "label": "Confidence"}],
                        },
                        {
                            "id": "q_slider_bars",
                            "type": "slider_bars",
                            "text": "Satisfaction bars:",
                            "min": 0,
                            "max": 10,
                            "rows": [{"id": "sat", "label": "Satisfaction"}],
                        },
                        {
                            "id": "q_star",
                            "type": "star_rating",
                            "text": "Overall stars:",
                            "stars": 5,
                            "rows": [{"id": "ov", "label": "Overall"}],
                        },
                        {
                            "id": "q_cs",
                            "type": "constant_sum",
                            "text": "Split 100 points across priorities:",
                            "total": 100,
                            "choices": [
                                {"id": "perf", "label": "Performance"},
                                {"id": "ux", "label": "Usability"},
                            ],
                        },
                        {
                            "id": "q_form",
                            "type": "te_form",
                            "text": "Contact details:",
                            "fields": [
                                {"id": "fname", "label": "First Name"},
                                {"id": "email", "label": "Work Email", "validation": "email"},
                            ],
                        },
                        {"id": "q_pw", "type": "te_password", "text": "Enter test access code:"},
                        {"id": "q_sig", "type": "signature", "text": "Sign consent:"},
                        {"id": "q_captcha", "type": "captcha", "text": "Human check:"},
                    ],
                },
                "branch_target": {
                    "title": "Multi-Set Branch Target",
                    "questions": [
                        {
                            "id": "q_branch_note",
                            "type": "db",
                            "text": "Weighted score: ${ed:weighted_score}",
                        }
                    ],
                },
            },
            "macros": [
                {
                    "type": "ab_factorial",
                    "id": "ab_test",
                    "factors": {
                        "pricing_frame": ["monthly", "annual"],
                        "social_proof": ["none", "badge"],
                    },
                    "cell_field": "ab_cell",
                    "cell_template": {
                        "title": "Cell {{pricing_frame}} / {{social_proof}}",
                        "questions": [
                            {
                                "id": "intent",
                                "type": "mc_single",
                                "text": "Intent for {{pricing_frame}} with {{social_proof}}?",
                                "required": "force",
                                "choices": [{"id": "no", "label": "No"}, {"id": "yes", "label": "Yes"}],
                            }
                        ],
                    },
                },
                {
                    "type": "concept_batcher",
                    "id": "batch_flat",
                    "mode": "flat_k_of_n",
                    "batch_size": 2,
                    "batch_field": "flat_batch",
                    "order_field": "flat_order",
                    "concepts": [
                        {"id": "f1", "title": "Flat 1", "description": "D1"},
                        {"id": "f2", "title": "Flat 2", "description": "D2"},
                        {"id": "f3", "title": "Flat 3", "description": "D3"},
                    ],
                    "evaluation_questions": [
                        {
                            "id": "like",
                            "type": "mc_single",
                            "text": "Like {{title}}?",
                            "choices": [{"id": "y", "label": "Yes"}, {"id": "n", "label": "No"}],
                        }
                    ],
                    "include_timing": False,
                },
                {
                    "type": "concept_batcher",
                    "id": "batch_grouped",
                    "mode": "grouped_batches",
                    "batch_size": 2,
                    "batch_field": "grouped_batch",
                    "order_field": "grouped_order",
                    "concepts": [
                        {"id": "g1", "title": "Group 1", "description": "D1"},
                        {"id": "g2", "title": "Group 2", "description": "D2"},
                        {"id": "g3", "title": "Group 3", "description": "D3"},
                        {"id": "g4", "title": "Group 4", "description": "D4"},
                    ],
                    "evaluation_questions": [
                        {
                            "id": "fit",
                            "type": "mc_single",
                            "text": "Fit for {{title}}?",
                            "choices": [{"id": "y", "label": "Yes"}, {"id": "n", "label": "No"}],
                        }
                    ],
                    "include_timing": False,
                },
                {
                    "type": "concept_batcher",
                    "id": "batch_bibd",
                    "mode": "bibd",
                    "batch_size": 2,
                    "batch_field": "bibd_batch",
                    "order_field": "bibd_order",
                    "concepts": [
                        {"id": "b1", "title": "BIBD 1", "description": "D1"},
                        {"id": "b2", "title": "BIBD 2", "description": "D2"},
                        {"id": "b3", "title": "BIBD 3", "description": "D3"},
                        {"id": "b4", "title": "BIBD 4", "description": "D4"},
                    ],
                    "evaluation_questions": [
                        {
                            "id": "val",
                            "type": "mc_single",
                            "text": "Value of {{title}}?",
                            "choices": [{"id": "y", "label": "Yes"}, {"id": "n", "label": "No"}],
                        }
                    ],
                    "include_timing": False,
                },
                {"type": "ux_scale", "id": "scale_umux", "scale": "UMUX_LITE", "product_name": "Acme"},
                {"type": "ux_scale", "id": "scale_csat", "scale": "CSAT", "product_name": "Acme"},
                {"type": "ux_scale", "id": "scale_nps", "scale": "NPS", "product_name": "Acme"},
                {
                    "type": "ux_scale",
                    "id": "scale_heart",
                    "scale": "HEART",
                    "product_name": "Acme",
                    "scoring_category": "heart_score",
                },
            ],
            "flow": [
                {"block": "base_block"},
                {"set_embedded": {"weighted_score": {"math": "q:q_base:recode * 10 + 5"}}},
                {
                    "branch": {
                        "description": "Multi-set AndIf/ElseIf check",
                        "if": {
                            "sets": [
                                {
                                    "all": [
                                        {"q": "q_base", "op": "selected", "choice": "opt_a"},
                                        {"ed": "cohort", "op": "eq", "value": "alpha"},
                                    ]
                                },
                                {
                                    "join": "and",
                                    "all": [{"q": "q_base", "op": "not_selected", "choice": "opt_c"}],
                                },
                                {
                                    "join": "or",
                                    "any": [
                                        {"q": "q_base", "op": "selected", "choice": "opt_b"},
                                        {"ed": "cohort", "op": "eq", "value": "beta"},
                                    ],
                                },
                            ]
                        },
                        "then": [{"block": "branch_target"}],
                    }
                },
                {"toc": {"show_sidebar": True, "conclusion": False, "children": [{"block": "toc_questions"}]}},
                {"macro": "ab_test"},
                {"macro": "batch_flat"},
                {"macro": "batch_grouped"},
                {"macro": "batch_bibd"},
                {"macro": "scale_umux"},
                {"macro": "scale_csat"},
                {"macro": "scale_nps"},
                {"macro": "scale_heart"},
                {"end_survey": {}},
            ],
        }

        qsf = qsf_compiler.compile_spec(spec, tier="free", layout="classic")
        fatals = fatal_issues(qsf_linter.lint_qsf(qsf, tier="free", layout="classic"))
        self.assertEqual(fatals, [], f"Expected 0 FATALs on comprehensive spec:\n{format_issues(fatals)}")

        # Verify all 5 HEART items + SCO scoring
        sco_cats = get_element(qsf, "SCO")["Payload"].get("ScoringCategories", [])
        heart_cat = next(c for c in sco_cats if "heart" in c.get("Name", "").lower())
        heart_sc_id = heart_cat["ID"]
        for tag in (
            "heart_happiness",
            "heart_engagement",
            "heart_adoption",
            "heart_retention",
            "heart_task_success",
        ):
            matches = find_sq_by_tag_or_type(qsf, export_tag=tag)
            self.assertEqual(len(matches), 1, f"Missing HEART scale item {tag!r}.")
            gd = matches[0]["Payload"].get("GradingData")
            self.assertTrue(
                isinstance(gd, list) and len(gd) == 5 and all(heart_sc_id in g.get("Grades", {}) for g in gd),
                f"HEART item {tag!r} missing GradingData for {heart_sc_id}: {gd}",
            )

        # Verify UMUX_LITE, CSAT, NPS export tags
        for tag in ("umux_capabilities", "umux_ease", "csat_overall", "nps_recommend"):
            self.assertEqual(len(find_sq_by_tag_or_type(qsf, export_tag=tag)), 1, f"Missing {tag!r}.")

        # Verify math expression formatting ($e{ ... } without nested ${)
        fl = get_element(qsf, "FL")["Payload"]
        math_vals = [
            ed.get("Value", "")
            for node in iter_flow_nodes(fl["Flow"])
            if node.get("Type") == "EmbeddedData"
            for ed in (node.get("EmbeddedData") or [])
            if ed.get("Field") == "weighted_score" and ed.get("Value")
        ]
        self.assertEqual(len(math_vals), 1)
        self.assertTrue(math_vals[0].startswith("$e{ ") and math_vals[0].endswith(" }"), math_vals[0])
        self.assertNotIn("${", math_vals[0])

        # Verify multi-set If / AndIf / ElseIf in BranchLogic
        branch = next(n for n in iter_flow_nodes(fl["Flow"]) if n.get("Type") == "Branch")
        set_types = [branch["BranchLogic"][str(i)]["Type"] for i in range(3)]
        self.assertEqual(set_types, ["If", "AndIf", "ElseIf"])

        # Verify TableOfContents node emitted
        tocs = [n for n in iter_flow_nodes(fl["Flow"]) if n.get("Type") == "TableOfContents"]
        self.assertEqual(len(tocs), 1)

        # Verify all advanced question types compiled
        self.assertTrue(find_sq_by_tag_or_type(qsf, question_type="Matrix", selector="Profile"))
        self.assertTrue(find_sq_by_tag_or_type(qsf, question_type="Matrix", selector="CS"))
        self.assertTrue(find_sq_by_tag_or_type(qsf, question_type="Matrix", selector="TE"))
        self.assertTrue(find_sq_by_tag_or_type(qsf, question_type="SBS", selector="SBSMatrix"))
        self.assertTrue(find_sq_by_tag_or_type(qsf, question_type="Slider", selector="HSLIDER"))
        self.assertTrue(find_sq_by_tag_or_type(qsf, question_type="Slider", selector="HBAR"))
        self.assertTrue(find_sq_by_tag_or_type(qsf, question_type="Slider", selector="STAR"))
        self.assertTrue(find_sq_by_tag_or_type(qsf, question_type="CS", selector="VRTL"))
        self.assertTrue(find_sq_by_tag_or_type(qsf, question_type="TE", selector="FORM"))
        self.assertTrue(find_sq_by_tag_or_type(qsf, question_type="TE", selector="PW"))
        self.assertTrue(find_sq_by_tag_or_type(qsf, question_type="Draw", selector="Signature"))
        self.assertTrue(find_sq_by_tag_or_type(qsf, question_type="Captcha", selector="V2"))
        self.assertTrue(find_sq_by_tag_or_type(qsf, question_type="Meta", selector="Browser"))

        # Simulate comprehensive survey
        sim = qsf_simulator.simulate_qsf(qsf, runs=200, seed=42)
        self.assertGreater(sim["completed"], 0)
        self.assertEqual(sim["unreachable_blocks"], [])
        self.assertEqual(sim["unreachable_questions"], [])
        self.assertEqual(sim["piped_text_warnings"], [])

    def test_simple_layout_skin_and_f4_guardrail(self) -> None:
        simple_spec = {
            "survey": {"title": "Simple Layout Study", "tier": "free", "layout": "simple"},
            "blocks": {
                "b1": {
                    "title": "Main",
                    "questions": [
                        {
                            "id": "q1",
                            "type": "mc_single",
                            "text": "How are you?",
                            "choices": [{"id": "good", "label": "Good"}, {"id": "great", "label": "Great"}],
                        }
                    ],
                }
            },
            "flow": [{"block": "b1"}],
        }
        qsf = qsf_compiler.compile_spec(simple_spec, tier="free", layout="simple")
        so = get_element(qsf, "SO")["Payload"]
        self.assertEqual(so.get("SkinType"), "component")
        self.assertEqual(so.get("Skin", {}).get("templateId"), "*simple")
        self.assertEqual(fatal_issues(qsf_linter.lint_qsf(qsf, tier="free", layout="simple")), [])

        # Matrix/Profile in layout="simple" should emit WARNING F4
        incompat_spec = copy.deepcopy(simple_spec)
        incompat_spec["blocks"]["b1"]["questions"].append(
            {
                "id": "q_prof",
                "type": "matrix_profile",
                "text": "Profile matrix",
                "rows": [{"id": "r1", "label": "Row 1", "answers": ["A", "B"]}],
            }
        )
        incompat_qsf = qsf_compiler.compile_spec(incompat_spec, tier="free", layout="simple")
        issues = qsf_linter.lint_qsf(incompat_qsf, tier="free", layout="simple")
        self.assertEqual(fatal_issues(issues), [])
        self.assertIn("F4", {i.code for i in issues if i.severity == "WARNING"})


# ---------------------------------------------------------------------------
# 7. Boundary & Security Hardening Tests
# ---------------------------------------------------------------------------


class TestBoundaryAndSecurityHardening(unittest.TestCase):
    def test_empty_ab_factorial_factor_raises_value_error(self) -> None:
        base_spec = {
            "survey": {"title": "Empty Factor", "tier": "free", "layout": "classic"},
            "macros": [
                {
                    "type": "ab_factorial",
                    "id": "bad_ab",
                    "factors": {"pricing": ["monthly"], "proof": []},
                    "cell_template": {
                        "title": "Cell",
                        "questions": [{"id": "q1", "type": "db", "text": "Hi"}],
                    },
                }
            ],
            "flow": [{"macro": "bad_ab"}],
        }
        with self.assertRaises(ValueError):
            qsf_compiler.compile_spec(base_spec, tier="free", layout="classic")

    def test_javascript_scheme_in_image_url_raises_value_error(self) -> None:
        spec = {
            "survey": {"title": "XSS Image URL", "tier": "free", "layout": "classic"},
            "macros": [
                {
                    "type": "concept_batcher",
                    "id": "xss_cb",
                    "mode": "flat_k_of_n",
                    "batch_size": 1,
                    "concepts": [
                        {
                            "id": "c1",
                            "title": "Bad Concept",
                            "description": "Unsafe image",
                            "image_url": "javascript:alert(1)",
                        }
                    ],
                    "evaluation_questions": [
                        {
                            "id": "q1",
                            "type": "mc_single",
                            "text": "Rate",
                            "choices": [{"id": "1", "label": "1"}],
                        }
                    ],
                }
            ],
            "flow": [{"macro": "xss_cb"}],
        }
        with self.assertRaises(ValueError):
            qsf_compiler.compile_spec(spec, tier="free", layout="classic")

    def test_javascript_scheme_in_redirect_url_raises_value_error(self) -> None:
        spec = {
            "survey": {"title": "XSS Redirect URL", "tier": "enterprise", "layout": "classic"},
            "blocks": {
                "b1": {"title": "B1", "questions": [{"id": "q1", "type": "db", "text": "Hi"}]}
            },
            "flow": [
                {"block": "b1"},
                {"end_survey": {"redirect_url": "javascript:alert(1)"}},
            ],
        }
        with self.assertRaises(ValueError):
            qsf_compiler.compile_spec(spec, tier="enterprise", layout="classic")

    def test_simulator_huge_min_chars_completes_fast_without_oom(self) -> None:
        spec = {
            "survey": {"title": "Huge MinChars", "tier": "free", "layout": "classic"},
            "blocks": {
                "b1": {
                    "title": "B1",
                    "questions": [
                        {
                            "id": "q_te",
                            "type": "te_single",
                            "text": "Write something:",
                            "validation": {"type": "min_chars", "min": 5},
                        }
                    ],
                }
            },
            "flow": [{"block": "b1"}],
        }
        qsf = qsf_compiler.compile_spec(spec, tier="free", layout="classic")
        te_sq = find_sq_by_tag_or_type(qsf, export_tag="q_te")[0]
        te_sq["Payload"]["Validation"]["Settings"]["MinChars"] = "10000000000"

        t0 = time.monotonic()
        sim = qsf_simulator.simulate_qsf(qsf, runs=10, seed=42)
        elapsed = time.monotonic() - t0
        self.assertEqual(sim["runs"], 10)
        self.assertLess(elapsed, 5.0, f"Simulator took too long ({elapsed:.2f}s) on huge MinChars.")

    def test_deeply_nested_flow_depth_80_handled_without_recursion_error(self) -> None:
        spec = {
            "survey": {"title": "Deep Nesting", "tier": "free", "layout": "classic"},
            "blocks": {
                "b1": {"title": "B1", "questions": [{"id": "q1", "type": "db", "text": "Hi"}]}
            },
            "flow": [{"block": "b1"}],
        }
        qsf = qsf_compiler.compile_spec(spec, tier="free", layout="classic")
        fl_payload = get_element(qsf, "FL")["Payload"]
        inner = fl_payload["Flow"]
        next_fl = 10
        for depth in range(80):
            inner = [
                {
                    "Type": "Group",
                    "FlowID": f"FL_{next_fl}",
                    "Description": f"Nest {depth}",
                    "Flow": inner,
                }
            ]
            next_fl += 1
        fl_payload["Flow"] = inner
        fl_payload["Properties"]["Count"] = next_fl

        # Neither linter nor simulator may crash with RecursionError
        issues = qsf_linter.lint_qsf(qsf, tier="free", layout="classic")
        self.assertIsInstance(issues, list)
        sim = qsf_simulator.simulate_qsf(qsf, runs=5, seed=42)
        self.assertIsInstance(sim, dict)

    def test_qsf_inspect_lint_exits_nonzero_on_broken_qsf_and_non_dict_json(self) -> None:
        inspect_script = SCRIPTS_DIR / "qsf_inspect.py"
        concept_spec = load_json(EXAMPLES_DIR / "concept-batching-study.json")
        broken_qsf = qsf_compiler.compile_spec(concept_spec, tier="free", layout="classic")
        get_elements(broken_qsf, "SQ")[0]["Payload"]["Language"] = {}  # FATAL D5

        with tempfile.TemporaryDirectory() as tmpdir:
            broken_path = Path(tmpdir) / "broken.qsf"
            broken_path.write_text(json.dumps(broken_qsf), encoding="utf-8")

            proc_broken = subprocess.run(
                [sys.executable, str(inspect_script), str(broken_path), "--lint", "--tier", "free"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(
                proc_broken.returncode,
                0,
                f"Expected non-zero exit code from qsf_inspect.py --lint on broken QSF.\n"
                f"STDOUT:\n{proc_broken.stdout}\nSTDERR:\n{proc_broken.stderr}",
            )
            self.assertIn("D5", proc_broken.stdout + proc_broken.stderr)

            list_path = Path(tmpdir) / "not_a_dict.qsf"
            list_path.write_text("[]", encoding="utf-8")

            for extra_args in ([], ["--lint"]):
                with self.subTest(args=extra_args):
                    proc_list = subprocess.run(
                        [sys.executable, str(inspect_script), str(list_path), *extra_args],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertNotEqual(
                        proc_list.returncode,
                        0,
                        f"Expected non-zero exit code for non-dict JSON with {extra_args}.",
                    )
                    self.assertNotIn("Traceback", proc_list.stderr)
                    self.assertNotIn("Traceback", proc_list.stdout)


if __name__ == "__main__":
    unittest.main()
