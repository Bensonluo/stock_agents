"""The language an LLM writes for a reader.

Written once and pasted into every prompt whose text reaches a reader, so the
page's language does not depend on the language the prompt happens to be
written in.
"""

# Follows the user's query; a query with no language of its own (bare symbols,
# a code) reads as Chinese, the way the UI does.
OUTPUT_LANGUAGE_RULE = (
    "Write every sentence for the reader in the language of the user's query; "
    "when the query gives no language cue (bare symbols or codes), write in "
    "Simplified Chinese. Keep symbols, numbers and field names as given."
)
