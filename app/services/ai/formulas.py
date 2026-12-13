import re

# A single backslash before b, f, n, r or t is a valid JSON escape, so a LaTeX command
# such as \frac, \theta or \nu written that way arrives as a control character
_COMMAND_PREFIXES = {"\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r", "\t": "\\t"}
_FORMULA = re.compile(r"\$[^$]+\$")
_LOST_BACKSLASH = re.compile(r"[\b\f\n\r\t](?=[A-Za-z])")
_WRAPPED = re.compile(r"\$(.+)\$")


def repair_formulas(text: str) -> str:
    """Puts back the LaTeX commands inside $...$ that lost their backslash."""
    return _FORMULA.sub(lambda m: _LOST_BACKSLASH.sub(_restore, m.group()), text)


def unwrap_formula(text: str) -> str:
    """Drops the $ signs around a whole answer, as learners type answers without them."""
    match = _WRAPPED.fullmatch(text.strip())
    return match.group(1).strip() if match else text


def _restore(match: re.Match[str]) -> str:
    return _COMMAND_PREFIXES[match.group()]
