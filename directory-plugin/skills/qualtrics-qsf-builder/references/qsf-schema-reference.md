# Qualtrics `.qsf` Live-Calibrated Schema Reference

Every JSON structure below was live-verified against Qualtrics 2026 imports (`HTTP 201`), Preview walkthroughs, round-trip re-exports, and Data & Analysis CSV exports.

---

## 1. Minimal Portable `.qsf` Skeleton

A `.qsf` file is UTF-8 JSON (no BOM) with **exact two top-level keys**: `SurveyEntry` (17 exact PascalCase keys) and `SurveyElements` (ordered `BL`, `FL`, `PROJ`, `QC`, `RS`, optional `SC`, `SCO`, `SO`, all `SQ`s, **`STAT` LAST**).

```json
{
  "SurveyEntry": {
    "SurveyID": "SV_000000000000001",
    "SurveyName": "Study Title",
    "SurveyDescription": null,
    "SurveyOwnerID": "UR_000000000000001",
    "SurveyBrandID": "qualtrics",
    "DivisionID": null,
    "SurveyLanguage": "EN",
    "SurveyActiveResponseSet": "RS_000000000000001",
    "SurveyStatus": "Inactive",
    "SurveyStartDate": "0000-00-00 00:00:00",
    "SurveyExpirationDate": "0000-00-00 00:00:00",
    "SurveyCreationDate": "2026-01-01 00:00:00",
    "CreatorID": "UR_000000000000001",
    "LastModified": "2026-01-01 00:00:00",
    "LastAccessed": "0000-00-00 00:00:00",
    "LastActivated": "0000-00-00 00:00:00",
    "Deleted": null
  },
  "SurveyElements": [
    {
      "SurveyID": "SV_000000000000001",
      "Element": "BL",
      "PrimaryAttribute": "Survey Blocks",
      "SecondaryAttribute": null,
      "TertiaryAttribute": null,
      "Payload": {
        "0": {
          "Type": "Default",
          "Description": "Default Question Block",
          "ID": "BL_000000000000001",
          "BlockElements": [{ "Type": "Question", "QuestionID": "QID1" }],
          "Options": { "BlockLocking": "false", "RandomizeQuestions": "false", "BlockVisibility": "Expanded" }
        },
        "1": {
          "Type": "Trash",
          "Description": "Trash / Unused Questions",
          "ID": "BL_000000000000099",
          "BlockElements": [],
          "Options": { "BlockLocking": "false", "RandomizeQuestions": "false", "BlockVisibility": "Collapsed" }
        }
      }
    },
    {
      "SurveyID": "SV_000000000000001",
      "Element": "FL",
      "PrimaryAttribute": "Survey Flow",
      "SecondaryAttribute": null,
      "TertiaryAttribute": null,
      "Payload": {
        "Type": "Root",
        "FlowID": "FL_1",
        "Flow": [{ "Type": "Block", "ID": "BL_000000000000001", "FlowID": "FL_2", "Autofill": [] }],
        "Properties": { "Count": 2, "RemovedFieldsets": [] }
      }
    },
    {
      "SurveyID": "SV_000000000000001",
      "Element": "PROJ",
      "PrimaryAttribute": "CORE",
      "SecondaryAttribute": null,
      "TertiaryAttribute": "1.1.0",
      "Payload": { "ProjectCategory": "CORE", "SchemaVersion": "1.1.0" }
    },
    {
      "SurveyID": "SV_000000000000001",
      "Element": "QC",
      "PrimaryAttribute": "Survey Question Count",
      "SecondaryAttribute": "1",
      "TertiaryAttribute": null,
      "Payload": null
    },
    {
      "SurveyID": "SV_000000000000001",
      "Element": "RS",
      "PrimaryAttribute": "RS_000000000000001",
      "SecondaryAttribute": "Default Response Set",
      "TertiaryAttribute": null,
      "Payload": null
    },
    {
      "SurveyID": "SV_000000000000001",
      "Element": "SCO",
      "PrimaryAttribute": "Scoring",
      "SecondaryAttribute": null,
      "TertiaryAttribute": null,
      "Payload": {
        "ScoringCategories": [],
        "ScoringCategoryGroups": [],
        "ScoringSummaryCategory": null,
        "ScoringSummaryAfterQuestions": 0,
        "ScoringSummaryAfterSurvey": 0,
        "DefaultScoringCategory": null,
        "AutoScoringCategory": null
      }
    },
    {
      "SurveyID": "SV_000000000000001",
      "Element": "SO",
      "PrimaryAttribute": "Survey Options",
      "SecondaryAttribute": null,
      "TertiaryAttribute": null,
      "Payload": {
        "BackButton": "true",
        "SaveAndContinue": "true",
        "SurveyProtection": "PublicSurvey",
        "BallotBoxStuffingPrevention": "false",
        "NoIndex": "Yes",
        "SecureResponseFiles": "true",
        "SurveyExpiration": "None",
        "SurveyTermination": "DefaultMessage",
        "Header": "",
        "Footer": "",
        "ProgressBarDisplay": "Text",
        "PartialData": "+1 week",
        "ValidationMessage": "",
        "PreviousButton": "",
        "NextButton": "",
        "SurveyTitle": "Study Title",
        "SkinLibrary": "qualtrics",
        "SkinType": "templated",
        "Skin": { "brandingId": null, "templateId": "*base", "overrides": null },
        "NewScoring": 1,
        "SurveyMetaDescription": "",
        "AnonymizeResponse": "No"
      }
    },
    {
      "SurveyID": "SV_000000000000001",
      "Element": "SQ",
      "PrimaryAttribute": "QID1",
      "SecondaryAttribute": "Welcome to the survey.",
      "TertiaryAttribute": null,
      "Payload": {
        "QuestionText": "<p>Welcome to the survey.</p>",
        "DefaultChoices": false,
        "DataExportTag": "intro",
        "QuestionType": "DB",
        "Selector": "TB",
        "DataVisibility": { "Private": false, "Hidden": false },
        "Configuration": { "QuestionDescriptionOption": "UseText" },
        "QuestionDescription": "Welcome to the survey.",
        "ChoiceOrder": [],
        "Validation": { "Settings": { "Type": "None" } },
        "Language": [],
        "QuestionID": "QID1"
      }
    },
    {
      "SurveyID": "SV_000000000000001",
      "Element": "STAT",
      "PrimaryAttribute": "Survey Statistics",
      "SecondaryAttribute": null,
      "TertiaryAttribute": null,
      "Payload": { "MobileCompatible": true, "ID": "Survey Statistics" }
    }
  ]
}
```

---

## 2. Verified `SQ` Type / Selector / SubSelector Matrix

| Research Type | `QuestionType` | `Selector` | `SubSelector` | Key Verified Fields |
|---|---|---|---|---|
| MC Single / Multi (Vert, Horiz, Col) | `"MC"` | `"SAVR"`/`"SAHR"`/`"SACOL"`/`"MAVR"`/`"MAHR"`/`"MACOL"` | `"TX"` | Cols add `Configuration.NumColumns`. "Other": `"TextEntry": "true"`, optional `"TextEntryForceResponse": true`. Exclusive: `"ExclusiveAnswer": true`. |
| MC Dropdown / Select Box / Multi-Select | `"MC"` | `"DL"` / `"SB"` / `"MSB"` | *(omit)* | Standard `Choices` dict + `ChoiceOrder`. |
| Net Promoter Score (0–10) | `"MC"` | `"NPS"` | *(omit)* | `Choices` is a **0-indexed array** (`[{"Display":"0"}..{"Display":"10"}]`), `ColumnLabels: [{"Display":"..."},{"Display":"..."}]`, `NextChoiceId: 11`. |
| Matrix Likert (Single/Multi/Carousel/DL/DND) | `"Matrix"` | `"Likert"` | `"SingleAnswer"` / `"MultipleAnswer"` / `"SACV"` / `"DL"` / `"DND"` | `Choices` = rows, `Answers` = cols, `Configuration.MobileFirst: true`, `RecodeValues` keys on **cols**, `ChoiceDataExportTags` keys on **rows**. |
| Matrix MaxDiff | `"Matrix"` | `"MaxDiff"` | *(omit)* | Set `"ExclusiveAnswer": true` on **every row and every column**. |
| Matrix Bipolar | `"Matrix"` | `"Bipolar"` | *(omit)* | `Choices[k].Display`: `"Left:Right"` (colon-delimited), `Answers`: `"1"`..`"N"`, `AnswerColumns: N`. |
| Matrix Profile | `"Matrix"` | `"Profile"` | `"SingleAnswer"` | **2D `Answers[rowId][colId]`** + `AnswerColumns`. |
| Matrix Constant Sum / Text Entry | `"Matrix"` | `"CS"` / `"TE"` | `"WTB"` / `"Long"` | `CS` adds `ClarifyingSymbolType: "None"`, `Validation.Settings.EnforceRange`. |
| Text Entry (SL / ML / Essay / Form / PW) | `"TE"` | `"SL"` / `"ML"` / `"ESTB"` / `"FORM"` / `"PW"` | ***(MUST OMIT)*** | `QuestionDescription <= 80` chars. `FORM` uses `Choices` with `"TextEntry": "on"`, `TextEntryLength`, `TextEntryValidation`. |
| Descriptive Text / Graphic | `"DB"` | `"TB"` / `"PTB"` / `"GRB"` | *(omit on TB/PTB; `"WOTXB"`/`"WTXB"` on GRB)* | `ChoiceOrder: []`. |
| Rank Order (Drag & Drop) | `"RO"` | `"DND"` | `"TX"` | Supports static `Choices` or Carry Forward `DynamicChoices`. |
| Slider / Bars / Star Rating | `"Slider"` | `"HSLIDER"` / `"HBAR"` / `"STAR"` | *(omit)* | `CSSliderMin`, `CSSliderMax`, `GridLines`, `NumDecimals`, `ShowValue`, `MobileFirst`; `STAR` adds `StarCount`, `StarType`. |
| Constant Sum | `"CS"` | `"VRTL"` | `"TX"` | `Validation.Settings`: `{"EnforceRange": "ON", "Type": "ChoicesTotal", "ForceResponse": "OFF", "ChoiceTotal": "100"}`, `Labels: []`, `ClarifyingSymbolType: "None"`. |
| Side-by-Side | `"SBS"` | `"SBSMatrix"` | *(omit)* | `NumberOfQuestions` + `AdditionalQuestions: {"1": <Matrix>, "2": <Matrix>}` with `QuestionID: "QIDx#1"`. |
| Pick, Group, and Rank (Card Sort) | `"PGR"` | `"DragAndDrop"` | `"NoColumns"` | `Configuration: {Stack: false, StackItemsInGroups: false}`, `Groups: ["Group 1", ...]`, `NumberOfGroups`, `NextAnswerId: len(Groups)+1`. |
| Page Timer / Browser Meta / Signature / Captcha | `"Timing"` / `"Meta"` / `"Draw"` / `"Captcha"` | `"PageTimer"` / `"Browser"` / `"Signature"` / `"V2"` | *(omit)* | `Timing`: `MinSeconds`/`MaxSeconds` + 4 fixed choices. `Meta`: 7 choices with `"TextEntry": 1`. |

---

## 3. Logic, Skip Logic, Carry Forward & Validations

### Cross-Page vs. Same-Page Display Logic
- **Cross-page:** top-level key `"DisplayLogic"` with `"inPage": false`.
- **Same-page (no intervening Page Break):** top-level key **`"InPageDisplayLogic"`** with `"inPage": true`!
- **Choice / Matrix Row & Column Display Logic:** embed `"DisplayLogic"` inline inside `Choices["k"]` or `Answers["k"]`.
- **Compound & Multi-Set Logic:** Conditions `"1"+` inside a set use **`"Conjuction": "And" | "Or"`** (missing `n`). Set `"0"` uses `"Type": "If"`; Set `"1"+` uses `"Type": "ElseIf"` (`Or`) or `"Type": "AndIf"` (`And`).
- **Locators:** `q://QID1/SelectableChoice/1` (MC), `q://QID1/SelectableChoice/1/5` (Matrix row 1 col 5), `q://QID1/ChoiceTextEntryValue` (TE SL/ML/ESTB), `q://QID1/ChoiceTextEntryValue/4` (Other/Form field 4), `q://QID1/SelectedChoicesCount` (multi-select count).
- **Embedded Data condition:** `"LogicType": "EmbeddedField"` (NOT `"EmbeddedData"`), bare field name in `LeftOperand` (NOT `e://Field/...`).
- **Operators:** `"Selected"`, `"NotSelected"`, `"Displayed"`, `"NotDisplayed"`, `"EqualTo"`, `"NotEqualTo"`, `"GreaterThan"`, `"LessThan"`, **`"GreaterThanOrEqual"`**, **`"LessThanOrEqual"`** (NO `"To"`!), `"Contains"`, `"DoesNotContain"`, `"Empty"`, `"NotEmpty"`, `"MatchesRegex"`.

### Skip Logic (Lives in `BL.BlockElements[j].SkipLogic`, NOT `SQ`!)
```json
{
  "Type": "Question",
  "QuestionID": "QID5",
  "SkipLogic": [
    {
      "SkipLogicID": 1,
      "QuestionID": "QID5",
      "ChoiceLocator": "q://QID5/SelectableChoice/2",
      "Locator": "q://QID5/SelectableChoice/2",
      "Condition": "Selected",
      "SkipToDestination": "ENDOFBLOCK",
      "SkipToDescription": "Option 2 Is Selected",
      "Description": "Condition: Option 2 Is Selected"
    }
  ]
}
```
`"QuestionID"` is **strictly required** inside every `SkipLogic` object (omitting it fails import with `ESDEF10`). `SkipToDestination` is `"ENDOFBLOCK"`, `"ENDOFSURVEY"`, or `"QID<N>"`.

### Carry Forward (`DynamicChoices`)
```json
"Choices": { "1": { "Display": "None of these (optional static choice)" } },
"ChoiceOrder": ["1"],
"DynamicChoices": {
  "DynamicType": "ChoiceGroup",
  "Locator": "q://QID3/ChoiceGroup/SelectedChoicesTextEntry",
  "Type": "Dynamic"
},
"DynamicChoicesData": []
```
Use `SelectedChoices`, **`SelectedChoicesTextEntry`** (NOT `SelectedChoicesEnteredText`), `UnselectedChoices`, `DisplayedChoices`, `NotDisplayedChoices`, or `AllChoices`.

### Validations (`SQ.Payload.Validation.Settings`)
- Force / Request pairs: `ForceResponse: "ON"` + `ForceResponseType: "ON"` | `"RequestResponse"` + `"RequestResponse"` | `"OFF"` + `"ON"`.
- Native types (preferred — clean localized error messages):
  - Numeric: `"Type": "ContentType", "ContentType": "ValidNumber", "ValidNumber": {"Min": "18", "Max": "99", "NumDecimals": "0"}`
  - Email: `"Type": "ContentType", "ContentType": "ValidEmail"`
  - Min chars: `"Type": "MinChar", "MinChars": "5"`
  - Multi-select range: `"Type": "ChoiceRange", "MinChoices": "1", "MaxChoices": "3"`
  - Constant sum total: `"Type": "ChoicesTotal", "ChoiceTotal": "100", "EnforceRange": "ON"`
- `CustomValidation`: `Logic` is a `BooleanExpression` meaning **PASS/VALID**; `Message` must use `"subMessageID": "VE_FORCE_RESPONSE"` with `libraryID: null, messageID: null` (never `"VE_CUSTOM_VALIDATION_0"`).

---

## 4. Randomization, Batching, Loop & Merge, Survey Flow & Scoring

- **Choice Anchoring (`SQ.Payload.Randomization`):** `"Type": "Advanced"`, `"Advanced": {"FixedOrder": ["{~Randomized~}", "{~Randomized~}", "3", "4"], "RandomizeAll": ["1", "2"], "RandomSubSet": [], "ScaleReversal": [], "TotalRandSubset": 0, "Undisplayed": []}`, `"ConsistentScaleReversal": false`, `"EvenPresentation": false`, `"TotalRandSubset": ""`.
- **Block Question Randomization (`BL.Payload[k].Options`):** `"RandomizeQuestions"` enum is `"false" | "RandomWithXPerPage" | "RandomWithOnlyX" | "Advanced"` (NEVER `"RandomAll"` or `"None"`). `"EvenPresentation"` is a **sibling** of `"Advanced"` under `Options.Randomization`. Manual `Page Break` entries are ignored when question randomization is active—use `QuestionsPerPage: "1"`.
- **Survey Flow `BlockRandomizer`:** `{"Type": "BlockRandomizer", "FlowID": "FL_8", "SubSet": 1, "EvenPresentation": true, "Flow": [...]}`. Same `BL_xxx` block ID may be reused across mutually exclusive `Group`s (each with a unique `FlowID`) for Williams Latin Squares & BIBD.
- **Loop & Merge (`BL.Payload[k].Options`):**
  - Static: `"Looping": "Static"`, `"LoopingOptions": {"Static": {"1": {"1": "Alpha", "2": "Fast"}}, "Randomization": "None" | "All" | "Subset", "TotalRandSubset": 2}`.
  - Question-driven: `"Looping": "Question"`, `"LoopingOptions": {"QID": "QID8", "Locator": "q://QID8/ChoiceGroup/SelectedChoicesTextEntry", "ChoiceGroupLocator": "q://QID8/ChoiceGroup/SelectedChoicesTextEntry", "Static": {"1": {"2": ""}}, "Randomization": "Subset", "TotalRandSubset": 2}`.
- **Embedded Data (`FL`):** URL params use `"Type": "Recipient"` with `"Value"` omitted. Official `VariableType` enum: `"String"`, `"Nominal"` (Text Set), `"MultiValueNominal"`, `"Ordinal"` (Number Set), `"Scale"` (Number), `"Date"`, `"FilterOnly"`.
- **Screen-Out `EndSurvey` (`FL` + `SC`):**
  - `FL` node: `{"Type": "EndSurvey", "FlowID": "FL_6", "EndingType": "Advanced", "Options": {"Advanced": "true", "SurveyTermination": "DefaultMessage", "CountQuotas": "No", "Screenout": "Yes", "ScreenOutName": "Role Ineligible"}}`.
  - Companion `SurveyElement`: `{"SurveyID": "...", "Element": "SC", "PrimaryAttribute": "Screen-Out", "SecondaryAttribute": null, "TertiaryAttribute": null, "Payload": {"FL_6": 0, "ID": "Screen-Out"}}`.
- **Scoring (`SCO` + `SQ.GradingData`):** Declare `{"ID": "SC_...", "Name": "SUS_Score", "Description": "..."}` in `SCO.Payload.ScoringCategories`, attach `[{"ChoiceID": "1", "Grades": {"SC_...": "4"}, "index": 0}]` on scored `SQ`s, and pipe `${gr://SC_.../Score}` / `${gr://SC_.../Items}`.
- **Multi-Language (`i18n`):** Add `"AvailableLanguages": {"EN": [], "ES": []}` in `SO.Payload`, and `"Language": {"ES": {"QuestionText": "...", "Choices": {"1": {"Display": "..."}}}}` on translated `SQ`s (`"Language": []` on untranslated `SQ`s).
- **Piped Text & `$e{ }` Math:** `${q://QID1/ChoiceGroup/SelectedChoices}`, `${e://Field/name}`, `${lm://Field/1}`, `${lm://CurrentLoopNumber}`, `${lm://TotalLoops}`, `${gr://SC_.../Score}`, `${rand://int/1:100}`. Inside `$e{ ... }`, put a single ASCII space around every token and **strip inner `${}`** (e.g. `$e{ round( q://QID2/SelectedChoicesRecode * 10 , 2 ) }`).
