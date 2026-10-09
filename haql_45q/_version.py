"""Single source of truth for haql-45q version numbers.

Mirrors the other haql tools' convention: ``__version__`` is the distribution
and ``RULESET_VERSION`` is the meaning of the findings. haql-45q reuses the
haql-qc RULESET_VERSION for the parts of a run that inherit qc rules and
carries its own 45Q-layer ruleset version so a finding stays interpretable
after the rule set moves on.
"""

__version__ = "0.1.0"

RULESET_VERSION = "1.0.0"

TOOL = "haql-45q"