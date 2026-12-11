"""Market-timing language in the user's own words (invariant 3, #197).

The agents' answers are checked by `ai.agent_checks.market_timing`; this looks at what the
user writes into their plan, where timing is phrased as a condition ("compro quando la borsa
scende", "dipende dal mercato"). A plan follows its calendar and thresholds only.
"""

import re

_MARKET = r"(mercat\w*|borsa|bors\w*|prezz\w*|tass\w*|quotazion\w*|rendiment\w*|azion\w*)"
_MOVE = (
    r"(scend\w*|sal\w*|cal\w*|bass\w*|alt\w*|croll\w*|ribass\w*|rialz\w*|giù|cresc\w*|"
    r"risal\w*|riprend\w*|miglior\w*|peggior\w*)"
)
_TIMING = [
    re.compile(p, re.I)
    for p in (
        rf"\b(quando|se|appena|finché|finche|dopo che|prima che)\b[^.;\n]{{0,30}}?\b{_MARKET}"
        rf"\b[^.;\n]{{0,20}}?\b{_MOVE}",
        rf"\b(aspett|attend)\w*\s+(che|un|una|il|i|la|le)\b[^.;\n]{{0,25}}?\b{_MOVE}",
        rf"\bdipende\s+(dal|dai|dalla|dalle|dall')\s*{_MARKET}",
        r"\b(sui|nei|durante i|con i)\s+(ribass\w*|cali|crolli|minimi)",
        r"\b(market timing|buy(ing)? the dip|momento giusto|trend|momentum|rally)\b",
    )
]


def timing_words(text: str) -> list[str]:
    """The phrases in `text` that time the market, if any."""
    return [m.group(0) for p in _TIMING if (m := p.search(text))]
