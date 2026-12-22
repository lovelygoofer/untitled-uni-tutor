"""AI-assisted assignment evaluation (docs/specs/grading.md).

* ``structure``: the user-confirmed question structure and its validation;
* ``inputs``: what an evaluation is based on, read through the existing
  submission, resource and extraction infrastructure;
* ``prompts``: per-question prompts with fenced, cited sources;
* ``validation``: deterministic checks of the model's reply;
* ``service``: orchestration, totals and confidence in code, persistence.
"""
