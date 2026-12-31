"""Validators that several commands and actions share.

Author: Sascha Speidel
Created: 2026-12-31
"""

import sys

import probatio

# Python also reads "inf" as a number, but JSON cannot store it. The log would lose the
# value and could not be loaded any more.
NOT_NEGATIVE = probatio.All(
    probatio.Coerce(float), probatio.Range(min=0, max=sys.float_info.max)
)
