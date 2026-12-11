# Deep requirements-discovery specification for the AI-agentic QA platform

## The missing design decision

The system must not begin with “generate test cases.” It must first construct a defensible understanding of the customer’s product, document set, terminology, requirements, actors, workflows, data, risks, and evidence gaps.

The correct lifecycle is:

```text
Customer documents + application context
  → document-family and template detection
  → whole-document context map
  → section contribution analysis
  → atomic requirement extraction
  → requirement identity, classification, and deduplication
  → requirement reconciliation and missing-information analysis
  → acceptance-criteria design
  → traceable test-intent design
  → test-case generation and quality review
  → BDD scenario and binding generation
  → approved execution
  → evidence, defect, coverage, and change impact
```

An LLM may help at every stage, but it cannot be the source of truth. The source of truth is the versioned document model, requirement graph, approval history, executable runner result, and evidence store.

This specification uses **100 high-value questions across the product lifecycle**, grouped into ten phases. A literal 100 questions for every phase would create a 1,000-question workshop and would repeat the same architecture decisions. The 100 questions below are the decision set that should be answered before building each corresponding phase.

## Operating model: what “human document understanding” means

A human QA lead does not read each section in isolation. The reader continuously maintains a mental model of:

- What the product is trying to achieve.
- Who uses it and what each actor may do.
- Which facts are requirements and which are explanations.
- Which rule changes behavior across multiple workflows.
- Which table defines valid data or boundary values.
- Which non-functional constraint changes test design.
- Which security or compliance statement creates mandatory controls.
- Which section clarifies or contradicts another section.
- Which requirement is duplicated under a different name.
- Which acceptance condition is missing.
- Which sentence is an assumption rather than a commitment.
- Which test can prove the requirement and what evidence would prove it.

The platform should make this reasoning explicit through a context map, not hide it in a prompt.

## The phase model

| Phase | Main question | Primary artifact | Decision gate |
|---|---|---|---|
| 1. Intake and document family detection | What did the customer give us and how should it be read? | Document set manifest | Every source is classified and versioned |
| 2. Whole-document context mapping | What is this product, process, and operating context? | Context map | Context has citations and unresolved questions |
| 3. Section contribution analysis | What does each section contribute to behavior and testing? | Section contribution map | Every meaningful section has a disposition |
| 4. Requirement identification | Which statements are atomic requirements? | Requirement candidates | Each candidate has source evidence and type |
| 5. Identity, classification, and deduplication | Which requirements are the same, related, conflicting, or distinct? | Requirement graph | Duplicates and conflicts are reviewable |
| 6. Gap, assumption, and quality analysis | What is missing, ambiguous, risky, or untestable? | Gap and assumption register | No silent assumptions enter execution |
| 7. Acceptance-criteria design | How do we prove each approved requirement? | Acceptance criteria | Each criterion is observable and traceable |
| 8. Test design and BDD mapping | What tests cover each criterion and what is executable? | Test intents, cases, scenarios, bindings | Coverage and binding gates pass |
| 9. Execution and evidence | What actually happened in a permitted environment? | Runs, evidence, defects | Results come only from runners |
| 10. Roles, exports, governance, and evolution | Who reviews, consumes, exports, and maintains the model? | Policies, reports, change impact | Ownership and lifecycle are defined |

# Phase 1: intake and document-family detection

## What the system must do

The customer may upload one BRD, a BRD plus annexures, a template with empty fields, several versions, a PRD, user stories, spreadsheets, API files, designs, policies, test cases, or a folder with unrelated attachments. The system must identify what each file is before interpreting its content.

A document manifest should include `document_id`, `revision_id`, filename, MIME type, detected type, template family, language, owner, effective date, supersedes relationship, confidentiality label, access policy, content hash, parser status, and source quality.

The system should recognize common template families without assuming that headings alone determine meaning:

- BRD and business requirements documents.
- PRD and product requirements documents.
- SRS and functional specification.
- User-story export.
- Use-case specification.
- Non-functional requirements catalogue.
- Security, privacy, compliance, and audit requirements.
- Data dictionary and field catalogue.
- Process map and SOP.
- API contract or OpenAPI specification.
- UI design or Figma export.
- Existing test plan, case library, or Gherkin repository.
- Release notes, change request, defect report, or support ticket.

If the file is not recognized, the system should classify it as `unknown` and ask the user to confirm its role rather than forcing it into a BRD.

## Intake agents

**Intake classifier:** identifies file type, template family, language, version clues, and likely role. Read-only.

**Document relationship agent:** proposes `supersedes`, `amends`, `references`, `annex_of`, `duplicate_of`, and `unrelated_to` links. Read-only until approved.

**Privacy and safety scanner:** detects secrets, personal data, credentials, malware indicators, and restricted content. It can quarantine or redact; it cannot delete originals.

**Human intake reviewer:** confirms document family, project, confidentiality, and version relationship.

## Intake UI

The first screen should be an intake workspace, not a chat box. It should show a file list, detected type, confidence, language, version clues, duplicate candidates, access label, parser status, and a “confirm role” action.

## Intake schema

```json
{
  "document_id": "doc_123",
  "revision_id": "rev_007",
  "filename": "Checkout_BRD_v4.docx",
  "document_family": "brd",
  "document_role": "primary_requirement_source",
  "language": "en",
  "effective_date": "2026-11-20",
  "supersedes_revision_id": "rev_006",
  "content_sha256": "sha256:...",
  "classification_confidence": 0.94,
  "access_policy": {"project_id": "checkout", "labels": ["internal"]},
  "status": "ready_for_mapping"
}
```

## Intake questions 1–10

1. What file types and document families must be supported at launch?
2. Can one customer upload a complete document set rather than a single file?
3. How should the system detect a customer’s custom BRD template?
4. Which fields are mandatory in the customer’s template, and which are optional?
5. How should a user correct a wrong document-family classification?
6. How are revisions, drafts, annexures, and superseded documents identified?
7. What evidence is required to decide that two files are duplicates?
8. How should access labels and confidential sections flow into retrieval filters?
9. Which secrets and personal data must be masked before model calls?
10. What must happen when parsing quality is too poor for reliable downstream use?

# Phase 2: whole-document context mapping

## What the system must do

Before extracting individual requirements, the system should build a context map that answers “what is this document about?” It should use the whole document, but it must preserve section-level evidence.

The context map should include:

- Product or process name.
- Business objective and measurable outcomes.
- Scope and exclusions.
- Actors, roles, permissions, and external systems.
- Current-state and target-state workflows.
- Domain vocabulary and synonyms.
- Functional domains and feature areas.
- Data entities and relationships.
- Lifecycle states and transitions.
- Business rules and calculations.
- Non-functional themes.
- Security and compliance themes.
- Release, geography, channel, platform, and environment context.
- Referenced standards, policies, or contracts.
- Open questions, contradictions, and assumptions.

The model should create a short context summary only as a navigational aid. It must not use that summary as the sole evidence for a requirement.

## How whole-document RAG should work

1. Parse every page, heading, paragraph, table, figure caption, list, and footnote into source spans.
2. Build a structural outline and a document-wide entity index.
3. Create section summaries with source-span references.
4. Build cross-section links for repeated IDs, terms, actors, entities, rules, and references.
5. Run a global context pass to propose the product context map.
6. Run a contradiction pass against the entire source set.
7. Ask a second model or deterministic rule engine to check whether each context statement is supported.
8. Present unresolved context as questions, not facts.

## Context agents

**Context cartographer:** builds product, process, actor, system, and domain maps.

**Terminology agent:** creates a glossary of canonical terms, aliases, abbreviations, forbidden ambiguities, and source locations.

**Cross-document reconciler:** compares multiple documents and identifies amendments, conflicts, and stale sections.

**Context critic:** attempts to disprove or weaken the proposed context map using counterevidence.

## Context UI

Use a “document intelligence” screen with four synchronized panes:

1. Document outline.
2. Context map.
3. Evidence panel showing cited spans.
4. Open questions and contradictions.

Users should be able to select “checkout,” “coupon,” or “admin” and see all contributing sections across the document set.

## Context schema

```json
{
  "context_map_id": "ctx_001",
  "scope": {"document_revision_ids": ["rev_007", "rev_008"]},
  "product": {"name": "Checkout", "purpose": "...", "source_span_ids": ["span_1"]},
  "actors": [
    {"id": "actor_buyer", "name": "Buyer", "source_span_ids": ["span_22"]}
  ],
  "systems": [
    {"id": "sys_payment", "name": "Payment gateway", "source_span_ids": ["span_71"]}
  ],
  "domains": ["cart", "coupon", "payment", "fulfilment"],
  "states": ["draft", "submitted", "paid", "cancelled"],
  "glossary_version": "gloss_004",
  "contradiction_ids": ["conflict_11"],
  "open_question_ids": ["question_09"],
  "status": "review_pending"
}
```

## Context questions 11–20

11. What minimum whole-document context is required before requirement extraction begins?
12. Which entities, actors, systems, and terms must be resolved globally?
13. How should the system distinguish a product name from a feature name?
14. How should synonyms such as “customer,” “buyer,” and “account holder” be handled?
15. Which sections define scope and exclusions for the entire document?
16. How should the system resolve references such as “as described above” or “see Annex B”?
17. How should context be merged across BRD, PRD, policy, API, and design documents?
18. How should contradictory definitions be displayed and escalated?
19. What confidence threshold allows a context statement to be used downstream?
20. Who approves the canonical glossary and context map?

# Phase 3: section contribution analysis

## What the system must do

A section may contribute no test case directly but still define context, data, a rule, a security constraint, or a non-functional quality attribute. The system must classify each section’s contribution rather than discard “non-requirement” text.

Each section should receive one or more dispositions:

- `business_context`.
- `scope_or_exclusion`.
- `functional_requirement`.
- `business_rule`.
- `use_case_or_workflow`.
- `data_definition`.
- `non_functional_requirement`.
- `security_requirement`.
- `privacy_or_compliance_requirement`.
- `integration_contract`.
- `operational_requirement`.
- `test_constraint`.
- `example_or_illustration`.
- `assumption`.
- `open_question`.
- `reference_only`.
- `duplicate_or_superseded`.

The section analyzer should answer:

- What does this section say literally?
- What does it contribute to the context map?
- Which requirements or rules does it support?
- Which test types does it imply?
- Does it constrain data, environment, role, timing, performance, security, or evidence?
- Does it modify a statement elsewhere?
- Does it create an unresolved question?

## Section contribution agents

**Section analyst:** classifies the section and extracts contribution candidates.

**Cross-section linker:** links section claims to requirements, rules, entities, and other sections.

**Test-impact analyst:** proposes whether the section contributes functional, non-functional, security, data, integration, or operational test obligations.

**Human section reviewer:** can mark a section as relevant, irrelevant, or context-only and provide a rationale.

## Section contribution schema

```json
{
  "section_id": "section_43",
  "title": "Performance requirements",
  "classification": ["non_functional_requirement", "test_constraint"],
  "summary": "Checkout confirmation must be available within the stated target.",
  "contributions": [
    {
      "type": "non_functional_requirement",
      "candidate_text": "The confirmation response has a target latency.",
      "source_span_ids": ["span_431", "span_432"],
      "downstream_test_types": ["performance", "resilience"]
    }
  ],
  "related_section_ids": ["section_12", "section_28"],
  "disposition": "contributes_to_requirements",
  "review_status": "draft"
}
```

## Section questions 21–30

21. How should headings, numbering, tables, and visual layout affect section meaning?
22. Which section types are allowed to contribute requirements indirectly?
23. How should examples be distinguished from binding requirements?
24. How should a data dictionary section contribute boundary-value tests?
25. How should a performance section connect to the functional workflow it constrains?
26. How should security policy sections connect to roles and operations?
27. How should a “future scope” section prevent test generation for excluded behavior?
28. How should footnotes and appendices override or qualify the main text?
29. How should a section that contributes no test case still remain visible in the model?
30. What reviewer action is required when an agent marks a section as reference-only?

# Phase 4: requirement identification and classification

## What the system must do

The system should extract atomic requirements from prose, tables, lists, diagrams, use cases, API contracts, and structured story fields. It should preserve the literal statement and create a normalized requirement separately.

A requirement candidate must include:

- Stable internal ID.
- Customer-provided ID if present.
- Source document and source spans.
- Original text.
- Normalized statement.
- Subject, actor, action, object, condition, outcome, and constraint.
- Requirement class.
- Priority, risk, release, owner, and status if available.
- Related business rules.
- Related use cases and workflows.
- Related data entities.
- Related non-functional and security constraints.
- Evidence strength.
- Assumptions and open questions.

Use a controlled classification taxonomy:

- Functional.
- Business rule.
- Data.
- Interface or integration.
- Non-functional: performance, availability, reliability, usability, accessibility, localization, scalability, maintainability, observability, portability.
- Security: authentication, authorization, confidentiality, integrity, audit, secrets, session, privacy.
- Compliance or legal.
- Operational and support.
- Migration and backward compatibility.
- Test or evidence constraint.

A statement may have multiple classifications. “Only an authorized finance manager may approve a refund within two seconds” is authorization, functional, performance, and audit-relevant.

## Requirement extraction agents

**Requirement extractor:** proposes atomic candidates with literal and normalized text.

**Requirement typist:** classifies the candidate and explains the classification.

**Requirement decomposer:** splits compound requirements while preserving the parent relationship.

**Requirement critic:** tests whether the candidate is atomic, observable, testable, and not merely explanatory.

## Requirement schema

```json
{
  "requirement_id": "REQ-042",
  "customer_requirement_id": "BRD-3.4",
  "revision_id": "reqrev_042_v2",
  "statement_original": "The manager can approve a refund after reviewing the order.",
  "statement_normalized": "An authorized manager can approve a refund for an eligible order after review.",
  "classes": ["functional", "authorization", "business_rule"],
  "actor_ids": ["actor_manager"],
  "object_ids": ["entity_refund", "entity_order"],
  "workflow_ids": ["wf_refund"],
  "source_span_ids": ["span_1001"],
  "evidence_strength": "supported",
  "priority": "high",
  "risk": "high",
  "assumptions": [],
  "open_question_ids": ["question_311"],
  "status": "candidate"
}
```

## Requirement questions 31–40

31. What makes a statement atomic enough to receive one stable requirement ID?
32. How should compound sentences be split without losing business meaning?
33. How should “shall,” “must,” “should,” and “may” affect obligation strength?
34. How should tables with one requirement per row be parsed?
35. How should use-case steps become requirements without duplicating the use case?
36. How should API operations become functional and contract requirements?
37. How should non-functional requirements attach to multiple functional requirements?
38. How should a requirement with no actor be represented and flagged?
39. How should customer-provided IDs be preserved when the document changes?
40. What evidence is sufficient to mark a requirement as supported rather than inferred?

# Phase 5: identity, classification, reconciliation, and deduplication

## What the system must do

Duplicate removal must not be a destructive “delete similar text” operation. It should create a candidate relationship and let the reviewer decide whether two requirements are:

- Exact duplicate.
- Paraphrase duplicate.
- Parent and child.
- Overlapping but distinct.
- Related prerequisite.
- Same requirement in different releases.
- Conflict.
- Superseded.
- Unrelated false positive.

The graph should retain all original source statements. A canonical requirement can point to multiple source claims. If two claims conflict, both must remain visible.

## Deduplication strategy

Use multiple signals:

1. Exact normalized ID match.
2. Same customer ID across versions.
3. Lexical similarity after terminology normalization.
4. Embedding similarity.
5. Same actor, action, object, condition, and outcome.
6. Same workflow and business rule references.
7. Same table key or API operation.
8. Model judgment with an explicit relation label.
9. Human decision.

Never merge solely on embedding distance. The merge proposal must show the evidence and the differences.

## Reconciliation agents

**Identity resolver:** links external IDs and stable internal IDs.

**Duplicate analyst:** proposes relation type and similarity rationale.

**Conflict analyst:** compares conditions, values, roles, dates, environments, and exceptions.

**Canonicalization agent:** proposes a canonical requirement wording without erasing source text.

**Change analyst:** compares revisions and marks added, changed, removed, and ambiguous requirements.

## Deduplication schema

```json
{
  "relation_id": "rel_900",
  "left_requirement_id": "REQ-042",
  "right_requirement_id": "REQ-118",
  "relation_type": "overlap_candidate",
  "signals": {
    "id_match": false,
    "lexical_similarity": 0.82,
    "semantic_similarity": 0.91,
    "same_actor": true,
    "same_object": true,
    "same_workflow": true
  },
  "difference_summary": "REQ-118 adds an amount limit.",
  "recommendation": "keep_as_child_requirement",
  "review_status": "pending"
}
```

## Deduplication questions 41–50

41. What is the approved relation vocabulary for two similar requirements?
42. Which fields must match before a duplicate proposal is credible?
43. How should different values or limits prevent an unsafe merge?
44. How should one broad requirement and several detailed requirements be linked?
45. How should duplicate test cases be handled independently of duplicate requirements?
46. How should conflicts be shown without choosing a winner automatically?
47. What is the human approval rule for merging customer IDs?
48. How should release-specific variants avoid false duplicates?
49. How should superseded requirements affect existing tests and runs?
50. What audit record is required after a merge, split, or rejection?

# Phase 6: missing information, assumptions, and requirement quality

## What the system must do

The agent should not fill missing requirements with plausible behavior. It should create a quality finding with severity, evidence, affected downstream artifacts, and a question for the customer.

Quality findings should include:

- Missing actor.
- Missing trigger.
- Missing success outcome.
- Missing failure behavior.
- Missing authorization rule.
- Missing data definition.
- Missing boundary or limit.
- Missing timing or performance target.
- Missing availability or recovery expectation.
- Missing audit requirement.
- Missing privacy or retention behavior.
- Missing integration failure behavior.
- Ambiguous term.
- Contradictory statement.
- Untestable wording.
- Incomplete acceptance condition.
- Unsupported inferred rule.
- Stale reference.
- Unclear environment or release.

The system should score quality separately from confidence. A highly confident model interpretation can still describe a low-quality requirement.

## Quality agents

**Completeness critic:** checks required fields by requirement class.

**Testability critic:** asks whether a test can observe the result.

**Assumption detector:** identifies inferred actors, values, states, and behavior.

**Risk analyst:** scores impact and likelihood using project policy.

**Question writer:** turns gaps into concise customer questions with context and examples.

## Quality finding schema

```json
{
  "finding_id": "gap_311",
  "requirement_id": "REQ-042",
  "type": "missing_authorization_rule",
  "severity": "high",
  "impact": "Cannot generate a trustworthy negative permission test.",
  "source_span_ids": ["span_1001"],
  "question": "Which roles may approve a refund, and what should other roles see?",
  "assumption_if_waived": null,
  "blocks": ["AC-042-04", "TC-042-NEG-01"],
  "status": "open"
}
```

## Quality questions 51–60

51. Which fields are mandatory for each requirement class?
52. What makes an acceptance criterion observable rather than aspirational?
53. How should missing behavior be distinguished from explicit non-scope?
54. What assumptions may be proposed, and which require customer confirmation?
55. How should the system calculate requirement quality separately from model confidence?
56. Which gaps block test generation, and which permit a draft with warnings?
57. How should security and privacy gaps receive higher default severity?
58. How should performance requirements be flagged when they lack workload and percentile?
59. How should ambiguous terms be detected using the project glossary?
60. What customer-facing format should open questions use to obtain fast answers?

# Phase 7: mapping requirements to acceptance criteria

## What the system must do

The mapping must be explicit and many-to-many:

```text
Source span
  → customer requirement ID
  → canonical requirement revision
  → business rule / use case / context
  → acceptance criterion revision
  → Gherkin scenario or structured criterion
  → test intent
  → test case revision
  → binding
  → run result
  → evidence / defect
```

A requirement may have multiple acceptance criteria. One acceptance criterion may support multiple related requirements. Every mapping edge should carry relation type, source revision, creator, confidence, and approval.

Acceptance criteria should cover the right dimensions for the requirement class:

| Requirement class | Typical acceptance dimensions |
|---|---|
| Functional | Happy path, alternate path, invalid input, failure, recovery |
| Business rule | Valid, invalid, boundary, precedence, conflict, calculation |
| Authorization | Allowed role, denied role, object scope, audit event |
| Data | Required, format, range, null, duplicate, consistency |
| Integration | Contract, timeout, retry, partial response, idempotency |
| Performance | Workload, percentile, threshold, degradation, recovery |
| Security | Authentication, authorization, session, confidentiality, integrity, audit |
| Accessibility | Keyboard, focus, labels, contrast, screen-reader outcome |
| Compliance | Retention, consent, deletion, evidence, segregation of duties |

## Acceptance-criteria agents

**Criteria planner:** chooses dimensions from requirement class and risk.

**Criteria writer:** drafts plain-language, structured, and BDD criteria.

**Criteria critic:** checks that each criterion is observable, non-duplicative, and source-grounded.

**Coverage linker:** links each criterion to the requirement and identifies uncovered requirement clauses.

**Human product owner:** approves business behavior.

**Human QA lead:** approves testability and coverage.

## Acceptance-criteria schema

```json
{
  "criterion_id": "AC-042-04",
  "requirement_id": "REQ-042",
  "revision_id": "acre_v3",
  "kind": "authorization_negative",
  "given": "A user without refund approval permission is signed in.",
  "when": "The user submits an eligible refund request.",
  "then": "The request is rejected and the attempt is recorded in the audit log.",
  "source_span_ids": ["span_1001", "span_1009"],
  "coverage": ["authorization", "audit"],
  "quality": {"observable": true, "complete": false},
  "open_question_ids": ["gap_311"],
  "status": "review_pending"
}
```

## Mapping questions 61–70

61. Can every acceptance criterion point to one or more source spans?
62. Can every requirement show its covered and uncovered clauses?
63. Which acceptance-criteria dimensions are mandatory by requirement type?
64. How should one criterion cover multiple related requirements without hiding ownership?
65. How should criteria inherit actors, data, roles, and rules from the requirement graph?
66. How should criteria change when a requirement revision changes?
67. What is the difference between a business acceptance criterion and a QA test condition?
68. When should the system generate Scenario Outline and Examples instead of separate scenarios?
69. How should the user approve a criterion while leaving one open question unresolved?
70. What traceability report proves that no approved requirement clause is uncovered?

# Phase 8: test design, BDD, and test-case quality

## What the system must do

Test generation should be a controlled design activity. First generate test intents, then expand only approved intents into cases. The system should not create hundreds of variations merely because a model can.

A test intent should include:

- Covered acceptance criteria.
- Requirement and business-rule links.
- Variation type.
- Risk and priority.
- Test level and technique.
- Data class.
- Environment.
- Manual or automation suitability.
- Expected evidence.
- Duplicate candidates.

A test case should include:

- Preconditions.
- Test data and data provenance.
- Ordered steps.
- Expected result per step.
- Cleanup.
- Roles and permissions.
- Positive, negative, boundary, recovery, security, performance, or accessibility tag.
- Source and traceability links.
- Quality findings and assumptions.
- Binding status.

BDD generation must use a parser/compiler and preserve the difference between Gherkin text and executable step definitions. A generated step with no approved binding is `undefined`, not “passed.”

## Test-design agents

**Test strategy agent:** chooses test levels, techniques, and coverage dimensions.

**Test-intent agent:** proposes a small set of candidate tests and duplicate scores.

**Case writer:** expands approved intents into structured cases.

**BDD writer:** creates feature, rule, scenario, outline, examples, tags, and source links.

**Binding assistant:** maps steps to approved functions, API operations, or UI actions.

**Case critic:** checks missing preconditions, weak expected results, vague actions, data gaps, and excessive redundancy.

**Coverage analyst:** calculates requirement, criterion, risk, and execution coverage.

## Test-quality schema

```json
{
  "test_case_id": "TC-042-NEG-01",
  "revision_id": "tcrev_08",
  "title": "Reject refund approval for a user without permission",
  "test_type": ["functional", "authorization", "negative"],
  "requirement_ids": ["REQ-042"],
  "criterion_ids": ["AC-042-04"],
  "preconditions": ["The user is authenticated without refund permission."],
  "test_data_refs": ["data_user_no_refund_permission"],
  "steps": [
    {"order": 1, "action": "Open an eligible refund", "expected": "The refund is displayed", "binding_status": "bound"},
    {"order": 2, "action": "Submit the refund", "expected": "The request is rejected and audited", "binding_status": "unbound"}
  ],
  "assumptions": [],
  "quality_findings": ["gap_311"],
  "status": "draft"
}
```

## Test-design questions 71–80

71. Which test techniques are mandatory for each requirement class and risk level?
72. How many candidate intents should the agent propose before human selection?
73. How should the system detect duplicate tests with different wording?
74. What makes an expected result precise enough to execute and review?
75. How should missing test data be represented without inventing values?
76. How should manual steps, API actions, and UI bindings coexist in one case?
77. How should Gherkin scenarios inherit requirement, criterion, and risk metadata?
78. How should undefined, ambiguous, pending, skipped, and failed steps be reported?
79. What review is required before a generated binding becomes executable code?
80. How should the UI show a quality score without pretending it is a proof of correctness?

# Phase 9: execution, evidence, change impact, and defects

## What the system must do

Execution must be separate from generation. A runner receives an approved test revision, environment policy, data policy, and run plan. It returns results and raw evidence.

The run model must preserve:

- Approved test and binding revisions.
- Source and requirement revisions.
- Environment, build, commit, browser, device, and runner versions.
- Start and end times.
- Attempt number and retry relationship.
- Step-level status.
- Raw result files.
- Screenshots, video, traces, logs, network and API metadata.
- Defect links.
- Agent plans and tool calls if an agent initiated the run.

Change impact analysis should identify:

- Requirements changed since the last approved revision.
- Acceptance criteria affected.
- Tests whose source or linked rule changed.
- Bindings likely to be stale.
- Runs that no longer prove the latest behavior.
- Defects whose context changed.

## Execution agents

**Run planner:** selects approved tests based on changed requirements, risk, environment, and suite policy.

**Executor:** starts only an approved run and cannot modify the test.

**Evidence collector:** normalizes artifacts and verifies completeness.

**Failure analyst:** clusters failures and proposes hypotheses from evidence.

**Defect writer:** drafts a defect with exact requirement, criterion, step, evidence, and environment links.

**Repair agent:** creates an isolated diff, reruns, and requests approval; it never silently mutates an approved test.

## Execution API states

```text
approved_test_revision
  → run_plan_draft
  → run_plan_approval_pending
  → queued
  → running
  → result_ingestion
  → evidence_validation
  → completed | failed | cancelled
```

## Execution questions 81–90

81. Which environments are permitted for agent-initiated execution?
82. Which actions are destructive and require a separate approval?
83. What evidence is mandatory for each runner and test type?
84. How should retries preserve the original failed attempt?
85. How should flaky tests be identified without hiding failures?
86. How should result imports prove they belong to the approved revision?
87. How should a defect link to the exact failed step and source requirement?
88. When a requirement changes, which tests become stale automatically?
89. How should repair proposals be compared with the original binding?
90. What is the minimum reproducibility record for a release decision?

# Phase 10: QA roles, domain context, exports, human-in-loop, and governance

## Role-aware context

The same artifact should be presented differently to different roles.

| Role | Primary context | Main decisions | Preferred UI and export |
|---|---|---|---|
| Product owner | Business objective, scope, actors, outcomes | Accept behavior and priority | BRD, requirement review, acceptance report |
| Business analyst | Rules, workflows, data, contradictions | Normalize and clarify requirements | Context map, traceability matrix, open-question pack |
| QA lead | Risk, coverage, test strategy, quality gaps | Approve coverage and release readiness | Test plan, coverage, risk report |
| Manual tester | Preconditions, steps, data, expected results | Execute and annotate cases | Test-case CSV/XLSX/PDF, run console |
| Automation engineer | Bindings, fixtures, runners, code conventions | Approve executable mapping | `.feature`, Python, Playwright, API collections |
| Developer | Failure evidence, logs, traces, changed requirement | Diagnose and fix | Defect JSON/Jira, evidence bundle |
| Security reviewer | Roles, threats, secrets, audit, privacy | Accept security criteria and controls | Security test pack, audit report |
| Performance engineer | Workload, percentile, environment, thresholds | Approve performance plan | k6/JMeter-style plan, metrics contract |
| Compliance/audit | Source, approval, evidence, retention | Verify process and history | Immutable audit export |
| Engineering manager | Release risk, trend, cost, bottlenecks | Decide readiness and investment | Dashboard, executive report, API |

## Human-in-loop controls

Human review must be placed where judgment or side effects matter:

- Confirm document role and revision relationships.
- Approve canonical context and glossary.
- Resolve duplicates and conflicts.
- Answer missing-information questions.
- Approve requirements and acceptance criteria.
- Select test-intent candidates.
- Approve BDD scenarios and bindings.
- Approve run plan and environment.
- Accept failure diagnosis and defect draft.
- Approve repair diff and rerun.
- Approve release-readiness result.

The product should support review modes:

- Inline field review.
- Side-by-side source review.
- Bulk approve for high-confidence, low-risk items.
- Mandatory review for high-risk or inferred items.
- Four-eyes approval for security, compliance, and production-like execution.
- Comment, mention, assign, and request clarification.
- Waive with reason and expiration.
- Escalate to a domain expert.
- Reopen when a source revision changes.

## Export strategy

Exports should be generated from the canonical model, not directly from model text:

- BRD and requirement register: Markdown, DOCX, PDF, JSON.
- Acceptance criteria: Markdown, CSV/XLSX, JSON, BDD `.feature`.
- Test cases: CSV/XLSX, JSON, PDF, TestRail/qTest/QA Touch adapters.
- Automation: `.feature`, Playwright, pytest, API collections, CI manifest.
- Traceability: CSV/XLSX, HTML, JSON, graph export.
- Results: JUnit XML, Cucumber Messages, JSON, evidence ZIP.
- Defects: Jira, GitHub, GitLab, Azure DevOps, Linear adapters.
- Audit: signed JSONL, CSV, PDF report.

Every export should include source revision, generated artifact revision, model/prompt version where applicable, approval history, and export timestamp.

## Governance questions 91–100

91. Which role owns each approval state and artifact type?
92. Which items may be bulk-approved, and what confidence and risk limits apply?
93. Which roles must participate in four-eyes approval?
94. Which domain glossaries and approved examples are tenant-specific?
95. Which exports must be machine-readable, human-readable, or legally auditable?
96. How should export adapters preserve stable IDs and traceability links?
97. What must happen when a source revision invalidates an approved artifact?
98. Which agent actions require user confirmation every time versus once per conversation?
99. How long should prompts, retrieved context, tool calls, evidence, and approvals be retained?
100. What measurable release gate proves the system improved QA rather than only generating more artifacts?

# Agent orchestration design

## Orchestration pattern

Use a durable state machine with role-specific agents. Do not use a free-form multi-agent conversation as the workflow engine.

```text
phase_start
  → load_policy
  → load_source_revisions
  → build_context_packet
  → agent_propose
  → deterministic_validate
  → evidence_validate
  → quality_validate
  → human_review
  → commit_revision
  → emit_downstream_events
```

Each agent receives:

- A narrow task.
- Allowed source IDs.
- Allowed graph traversal depth.
- Project glossary version.
- Output schema.
- Tool allowlist.
- Side-effect level.
- Token and time budget.
- Stop conditions.
- Escalation conditions.

Each result returns:

```json
{
  "status": "draft | needs_review | blocked | complete",
  "artifacts": [],
  "source_span_ids": [],
  "assumptions": [],
  "open_questions": [],
  "quality_findings": [],
  "tool_calls": [],
  "model_version": "...",
  "prompt_version": "...",
  "context_hash": "sha256:..."
}
```

## Agent routing rules

- If the document is unclassified, route only to intake agents.
- If context has unresolved high-severity contradictions, block final generation and route to reconciliation.
- If a requirement lacks an actor or outcome, route to quality analysis before criteria generation.
- If a requirement is inferred, route to human review before it can become approved.
- If a criterion has no source link, reject it automatically.
- If a test has an unbound step, allow drafting but block execution.
- If a run targets a restricted environment, require explicit approval and policy check.
- If a repair changes a binding or assertion, require diff review and isolated rerun.
- If a source revision changes, mark downstream artifacts stale and calculate impact.

## Agent capability matrix

| Agent | Reads | Writes | Tools | Cannot do |
|---|---|---|---|---|
| Intake classifier | Files and metadata | Classification proposal | Parser, OCR | Publish requirement |
| Context cartographer | Whole document set | Context draft | Search, graph read | Invent unsupported fact |
| Section analyst | Section plus parents | Contribution map | Search, graph read | Delete section |
| Requirement extractor | Source spans | Requirement drafts | Search, schema validator | Merge silently |
| Duplicate analyst | Requirement graph | Relation proposals | Similarity, graph read | Delete source |
| Quality critic | Requirement and context | Findings and questions | Rules, retrieval | Waive its own finding |
| Criteria planner | Approved requirement | Coverage plan | Glossary, policy | Approve business behavior |
| Criteria writer | Coverage plan and evidence | Criteria drafts | Retrieval, schema validator | Cite inaccessible source |
| Test designer | Approved criteria | Test intents and cases | Existing-case search | Start execution |
| BDD writer | Approved criteria and cases | Feature revisions | Gherkin parser | Claim executable binding |
| Binding assistant | Steps, catalog, repo | Binding proposal/diff | Code search, compiler | Commit without approval |
| Run planner | Approved tests and policy | Run plan | Environment inventory | Start restricted run |
| Executor | Approved plan | Run state | Runner gateway | Modify test artifact |
| Failure analyst | Results and evidence | Hypotheses and defect draft | Search, clustering | Mark a test passed |
| Repair agent | Failed test and evidence | Isolated patch | Branch, runner | Silent mutation |

# Recommended API surface for the missing discovery layer

```text
POST /v1/documents
GET  /v1/documents/{id}/revisions/{revision}/structure
POST /v1/context-maps:generate
GET  /v1/context-maps/{id}
POST /v1/sections/{id}/analyze-contribution
POST /v1/requirements:extract
POST /v1/requirements/{id}:classify
POST /v1/requirements:deduplicate
POST /v1/requirements:reconcile
POST /v1/requirements/{id}/quality-check
GET  /v1/quality-findings?status=open
POST /v1/requirements/{id}/acceptance-criteria:generate
POST /v1/acceptance-criteria/{id}:approve
POST /v1/test-intents:generate
POST /v1/test-cases:expand
POST /v1/gherkin:validate
POST /v1/bindings:suggest
POST /v1/runs:plan
POST /v1/runs/{id}:approve
POST /v1/runs/{id}:start
POST /v1/runs/{id}/results
GET  /v1/traceability/{requirement_id}
GET  /v1/change-impact?source_revision_id=...
POST /v1/exports
```

Every endpoint should support:

- Tenant and project scope.
- Idempotency key for writes.
- Expected revision or content hash.
- Pagination and cursor.
- Problem-details errors.
- Audit event.
- Actor and agent identity.
- Correlation ID.
- Source and artifact revision references.

# React information architecture

## Workspace navigation

```text
Project
  ├── Intake
  ├── Document intelligence
  │   ├── Outline
  │   ├── Context map
  │   ├── Section contributions
  │   └── Contradictions and questions
  ├── Requirements
  │   ├── Register
  │   ├── Duplicates and conflicts
  │   └── Quality findings
  ├── Acceptance criteria
  ├── Test design
  │   ├── Candidate intents
  │   ├── Test cases
  │   └── BDD features
  ├── Bindings and automation
  ├── Runs and evidence
  ├── Traceability and change impact
  ├── Agents and approvals
  └── Exports and audit
```

## The critical review screen

The most important screen is the “requirement cockpit.” It should show:

- Requirement ID and customer ID.
- Original source text.
- Normalized statement.
- Section contribution and context links.
- Classification chips.
- Source citations with page and section.
- Related rules, actors, data, and workflows.
- Quality findings and assumptions.
- Acceptance criteria list.
- Test intents and cases.
- Gherkin scenarios and binding status.
- Latest run result and evidence.
- Change history and stale-artifact warnings.
- Approvals and unresolved questions.

The user should never have to navigate five disconnected modules to answer “why does this test exist?”

# Build gates before implementation

## Gate 1: representative customer corpus

Collect at least five document sets from different industries and templates. Each set should include a BRD or equivalent, a functional section, a non-functional section, a security or compliance section, data definitions, tables, references, and at least one revision.

Annotate:

- Section types.
- Requirement IDs.
- Functional/non-functional/security/data labels.
- Duplicate and conflict relations.
- Acceptance criteria.
- Missing information and assumptions.
- Expected test coverage.

## Gate 2: measurable evaluation

Measure separately:

- Document classification accuracy.
- Source-span recall and coordinate accuracy.
- Requirement extraction precision and recall.
- Classification accuracy.
- Duplicate relation precision.
- Contradiction detection recall.
- Citation validity.
- Acceptance-criteria coverage.
- Test-case quality.
- Binding resolution rate.
- Human edit distance.
- Execution result integrity.

## Gate 3: customer review usability

A product owner should be able to approve or reject a requirement and criterion in under a minute. A QA lead should be able to locate uncovered requirements and unbound steps without reading every generated case. An automation engineer should be able to identify exactly what is missing to execute a scenario.

## Gate 4: safety and governance

Before enabling agents, pass tests for:

- Prompt injection in a BRD.
- Cross-tenant retrieval.
- Unauthorized tool calls.
- Secret leakage.
- Stale revision approval.
- Destructive execution.
- Silent repair mutation.
- False pass reporting.
- Evidence deletion or replacement.

# Final product position

The platform should not market “upload any document and get perfect tests.” It should promise a controlled reasoning process:

1. The system identifies what the customer provided.
2. It builds whole-document context with citations.
3. It explains what each section contributes.
4. It extracts and classifies atomic requirements.
5. It preserves IDs, duplicates, conflicts, revisions, and assumptions.
6. It maps requirements to observable acceptance criteria.
7. It generates test intents before detailed cases.
8. It separates Gherkin from executable bindings.
9. It runs only approved revisions through controlled runners.
10. It proves results with immutable evidence.

That is the difference between an AI test-case generator and an AI-agentic QA engineering system.
