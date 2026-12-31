---
id: "2026-12-24_audit-questions-and-scoring"
title: "Fix the core questions and the scoring rules"
status: "Ready"
priority: "High"
created: "2026-12-24"
last_updated: "2026-12-29"
category: "features"
related_cips:
- "001A"
owner: "Christian Cabrera"
dependencies: []
tags:
- backlog
- evaluation
- baselines
---

# Task: Fix the core questions and the scoring rules

## Description

Write the fifteen core questions of CIP-001A precisely enough that code can ask and score them.
Every baseline, the service systems and DOAgent answer the same questions.
The questions are grouped by dimension and by record or link.
The rules are fixed before any result is seen.

## Acceptance Criteria

- [x] Each question states its inputs, the form of its answer, and which studies it applies to.
- [ ] Each question has an exact reference answer on the scripted game, taken from the rules and from no recorder.
- [x] An answer is scored as correct, wrong, or no answer because the evidence is missing.
- [x] The scoring says how a partly correct list is treated.
- [x] The group decision question says which agents produced the decision and what each one voted.
- [ ] The withholding replay stays a scenario extra, with its own score.
- [x] The scoring says what counts when the correct answer is that nothing happened.
- [x] The earlier questions of CIP-0015 are mapped to the new ones, and any that are dropped are listed with a reason.
- [x] A test shows that removing evidence gives no answer, and not a wrong answer.
- [x] The final wording is recorded in CIP-001A before the baselines are scored.
- [ ] Each question names its dimension: accountability, traceability, or explainability.
- [ ] Each question names its type: record or link.
- [ ] Results are reported per question, grouped by dimension.

## Implementation Notes

The scripted study of CIP-0015 already asks 18 questions per deal and compares each answer with the rules.
Reuse its reference answers where they fit.
The scoring code must not import DOAgent, MARBLE or any baseline.
The design is shown and approved before the code is written.

## Related

- CIP: [001A](../../cip/cip001A_baselines-from-related-work.md)
- CIP: [0015](../../cip/cip0015_recording-policies-information-channels.md)

## Progress Updates

### 2026-12-24

Task created after CIP-001A was accepted.

The seven questions are defined in `experiments/information_flow/audit_questions.py`.
The scoring is in `experiments/information_flow/audit_scoring.py`.
The exact answers for one deal are in `experiments/information_flow/hidden_profile/audit_reference.py`.
The reference answers cover questions 1 to 4, 6 and 7.
Question 5 needs the removed fact runs, so its reference answers come with that task.
That one criterion therefore stays open.

### 2026-12-28

The seven questions are grouped by dimension.
Accountability holds questions 2, 3 and 6.
Traceability holds questions 1 and 4.
Explainability holds questions 5 and 7.
Results stay per question, and they are grouped by dimension.

### 2026-12-29

The core accountability questions are now these three.
Which agents produced the group decision, and what did each one vote?
Who sent this named information?
What did this agent do at this step, and which options did they have?
The reading-permission question is dropped from the core set.
The remaining core questions for traceability and explainability are still being agreed.

### 2026-12-29, later

The core set is now fifteen questions, grouped by dimension and by record or link.
Traceability includes which agents had been shown the named information before they decided.
The questions are chosen for interpretability, not to favour DOAgent.
Fact labels in free text come from a language model, checked by a person.
Scenario extras stay only for the withholding replay, Traitors roles and private channels, and the HiddenBench wrong-vote diagnosis.
The code still asks the previous seven questions.
