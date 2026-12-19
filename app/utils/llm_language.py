"""The language an LLM writes for a reader.

Written once and pasted into every prompt whose text reaches a reader, so the
page's language does not depend on the language the prompt happens to be
written in.
"""

import re

# Follows the user's query; a query with no language of its own (bare symbols,
# a code) reads as Chinese, the way the UI does.
OUTPUT_LANGUAGE_RULE = (
    "Write every sentence for the reader in the language of the user's query; "
    "when the query gives no language cue (bare symbols or codes), write in "
    "Simplified Chinese. Keep symbols, numbers and field names as given."
)


def report_language(query: str, symbols=()) -> str:
    """``"en"`` or ``"zh"``: the language a report's own sentences are written in.

    English when the query states English words beside the symbols. A query
    that only names symbols, or gives none, is no language cue and reads as
    Chinese, the way the UI does.
    """
    if not query or any("\u4e00" <= ch <= "\u9fff" for ch in query):
        return "zh"
    rest = query
    for symbol in symbols:
        if symbol:
            rest = re.sub(re.escape(str(symbol)), " ", rest, flags=re.IGNORECASE)
    return "en" if re.search(r"[A-Za-z]{3,}", rest) else "zh"


def write_in(lang: str) -> str:
    """One sentence telling an LLM which language a report was asked in."""
    return "Write in English." if lang == "en" else "Write in Simplified Chinese."
