# Portfolio Case Study: AI-Assisted QA Review for Technical Course Content

## Summary

I built a local QA evaluation workflow for reviewing technical course content with multiple LLMs. The point of the project was not to automate QA blindly. The point was to use LLMs as secondary reviewers, compare their candidate findings, and manually validate which findings were real issues.

This portfolio sample does not include the original course page, raw model prompts, raw model responses, API keys, screenshots, or client-specific course details. The public files show the workflow, validation method, and sanitized results.

## Problem

Technical course pages can contain issues that are easy to miss in a normal content review:

- code snippets may not fully match the explanation;
- screenshots, output descriptions, or alt text may not match the actual instructions;
- terminology and capitalization may drift across a page;
- references to earlier or later lessons may need cross-page validation;
- model-generated QA feedback may sound plausible while still being wrong.

The core QA challenge is separating real defects from false positives. A useful AI-assisted workflow needs evidence, reproducibility, and human validation.

## Workflow

1. Load a local course or assessment folder.
2. Inspect the real file structure before building the review context.
3. Select one course page for a controlled model comparison.
4. Send the same structured QA prompt to multiple models through OpenRouter.
5. Save raw request and response metadata locally for reproducibility.
6. Normalize each model response into a shared finding schema.
7. Create a manual review CSV.
8. Manually label each finding.
9. Generate a sanitized comparison report for portfolio use.

## Manual Validation

Every model finding was treated as a candidate QA lead, not as a final defect.

I manually classified each finding with labels such as:

| Label | Meaning |
| --- | --- |
| `valid_issue` | Confirmed issue that should be fixed. |
| `false_positive` | Plausible model claim that was wrong in context. |
| `useful_suggestion` | Optional improvement, not a required fix. |
| `duplicate` | Same issue already captured by another finding. |
| `too_generic` | Comment was too broad to be actionable. |
| `needs_manual_verification` | Requires checking the rendered page, notebook execution, or cross-page context. |
| `not_enough_evidence` | Not enough source evidence to confirm the claim. |

This manual step is the main QA value of the workflow. It prevents model output from being treated as truth and turns the comparison into a reliability check.

## Result

One controlled run reviewed a single technical course page with three models.

| Model | Candidate findings | Valid issues | False positives | Useful suggestions | Needs verification |
| --- | ---: | ---: | ---: | ---: | ---: |
| `anthropic/claude-sonnet-4.6` | 5 | 1 | 1 | 1 | 2 |
| `google/gemini-2.5-flash` | 3 | 0 | 2 | 1 | 0 |
| `openai/gpt-5.2` | 5 | 1 | 2 | 1 | 1 |

Manual validation summary:

| Manual label | Count | Interpretation |
| --- | ---: | --- |
| `valid_issue` | 2 | Real issues confirmed by manual review. |
| `false_positive` | 5 | Model output looked plausible but was incorrect in context. |
| `useful_suggestion` | 3 | Not required fixes, but potentially helpful improvements. |
| `needs_manual_verification` | 3 | Requires checking the rendered page, notebook execution, or course context. |

The run produced 13 candidate findings. Only 2 were confirmed as valid issues. This made the workflow useful for surfacing QA leads, while also showing why manual validation is required.

## Short Interpretation

For this sample, `anthropic/claude-sonnet-4.6` was the most useful model by a simple manual-label score: it produced one confirmed issue, one useful suggestion, and fewer false positives than the other models in this run.

This does not mean that this model is always the best choice. The result applies only to this page, this prompt, and this sample. A stronger conclusion would require testing more pages, more course types, and repeated runs.

## What This Proves

This project demonstrates that I can use AI tools critically in a QA workflow:

- compare multiple LLMs on the same source material;
- design prompts that produce structured, reviewable QA findings;
- preserve raw run artifacts locally for reproducibility;
- normalize model output into CSV/JSON for manual review;
- separate valid issues from false positives and vague suggestions;
- protect confidential source material in public portfolio artifacts;
- explain model usefulness without overstating the result.

## What I Would Tell a Client

LLMs can be useful as an additional QA pass for technical course content, especially when checking clarity, terminology, code/explanation alignment, and places that need verification. They are not reliable enough to replace manual QA.

All final findings still require evidence, source review, and context-aware judgment.

## Limitations

- This sample used one selected course page.
- The source course material is not public.
- Raw prompts and model responses are kept local because they may contain copied course content.
- Model performance should not be generalized from one run.
- Some findings require checking the rendered student-facing page or executing code.

## Appendix

The generated sanitized report is included as supporting evidence, not as the main portfolio narrative:

- [`model_comparison_sanitized.md`](model_comparison_sanitized.md)
- `model_comparison_sanitized.html`

These appendix files include aggregate counts, high-level examples, and model comparison tables. They intentionally exclude raw source text and raw model output.
