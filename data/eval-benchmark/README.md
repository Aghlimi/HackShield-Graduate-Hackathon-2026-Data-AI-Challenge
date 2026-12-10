# Synthetic regression benchmark

20 labelled cases derived from the repository's synthetic claim pack. They cover clean coverage, missing evidence, temporal contradictions, amount inflation, policy expiry, exclusions, duplicate claims, invalid types, corrupt images and unsupported policies.

Every claim, amount, date and identifier is fictional. The benchmark is reproducible with `python scripts/build_benchmark.py`; it is a regression set, not a claim of real-world accuracy.
