"""Release and detection-model versions (launch plan task 2.4).

- ``RELEASE`` is the application release (semantic versioning), the same as the package
  version in ``pyproject.toml``.
- ``MODEL_VERSION`` is the detection release: the detectors, rules, prompts and checkpoints.
  ``1.0`` is the set of systems evaluated once at Milestone 8 (E-012). Any change to them is a
  new model version, developed and evaluated on dev only (launch plan rule 2).

Release notes per version: ``docs/RELEASES.md``. ``web/src/version.ts`` repeats both values for
the UI; ``tests/test_release.py`` keeps every copy in step.
"""

from privymed import __version__

RELEASE = __version__
# The server's default hybrid (19 types, PKLI upgrade) and the in-browser demo (E-024).
MODEL_VERSION = "2.0"
# Model v1.2 (RoBERTa hybrid, 9 types) stays available on the server as "hybrid_v1".
MODEL_VERSION_V1 = "1.2"
