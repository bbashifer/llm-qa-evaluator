# Sanitized Model Comparison Case Study Artifact

This artifact summarizes an AI-assisted QA evaluation run without including the source course page, raw prompts, raw model responses, API keys, screenshots, or client-specific content.

## Evaluation Scope

- Run ID: `run_20260516_181622`
- Context mode: single_page
- Source pages in local input folder: 7
- Assessment configs in local input folder: 6
- Selected page name: [redacted]
- Selected page source path: [redacted]

## Models Tested

- anthropic/claude-sonnet-4.6
- google/gemini-2.5-flash
- openai/gpt-5.2

## Prompt Families Used

- course_page_text_review

## Model Results After Manual Validation

| Model | Findings | Valid issues | False positives | Useful suggestions | Duplicates | Too generic | Needs verification |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| anthropic/claude-sonnet-4.6 | 5 | 1 | 1 | 1 | 0 | 0 | 2 |
| google/gemini-2.5-flash | 3 | 0 | 2 | 1 | 0 | 0 | 0 |
| openai/gpt-5.2 | 5 | 1 | 2 | 1 | 0 | 0 | 1 |

## Manual Label Summary

- valid_issue: 2
- false_positive: 5
- useful_suggestion: 3
- needs_manual_verification: 3

## Finding Categories

- code_or_command: 4
- content_accuracy: 3
- clarity: 2
- screenshot_or_output: 1
- technical_accuracy: 1
- user_flow: 1
- functionality: 1

## Issue Types

- code: 4
- terminology: 2
- factual: 2
- clarity: 2
- contradiction: 1
- alt_text: 1
- other: 1

## Sanitized Examples

### Valid issue example

- Model: openai/gpt-5.2
- Prompt: course_page_text_review
- Category: screenshot_or_output
- Issue type: alt_text
- Severity: medium
- Sanitized summary: Alt text implies real example data, but the code uses random values
- Manual label: valid_issue
- Manual decision note: That's a good point, but it's not a top priority given our audience.

### False positive example

- Model: openai/gpt-5.2
- Prompt: course_page_text_review
- Category: content_accuracy
- Issue type: contradiction
- Severity: medium
- Sanitized summary: example visual description says no context, but the code adds a title
- Manual label: false_positive
- Manual decision note: The model didn't understand what was meant by context in this case.


## QA Interpretation

For this specific sample, `anthropic/claude-sonnet-4.6` appears most useful by a simple manual-label score that rewards valid issues and useful suggestions while penalizing false positives and generic findings.

The run demonstrates why LLM findings should be treated as candidate QA leads. In this sample, multiple findings were useful, but false positives were common and several items required manual verification.

## Confidentiality Notes

- The source course folder is intentionally excluded from git.
- Raw model requests and responses are intentionally excluded because they may contain copied course page text.
- Generated run folders and full reports remain local-only by default.
- This sanitized artifact keeps aggregate counts and high-level issue summaries only.

## Conclusion

LLMs were useful as a secondary QA aid for surfacing candidate issues, but final QA decisions required manual review, evidence checking, and context-aware judgment.
