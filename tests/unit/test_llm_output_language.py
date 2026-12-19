"""Every prompt whose text a reader sees says which language to write it in.

The UI is Chinese-first and the engines now state their sentences in Chinese;
an LLM writing prose for a reader follows its prompt's language, so a prompt
written in English hands an English paragraph to a Chinese page.
"""

from pathlib import Path

import pytest

from app.utils.llm_language import OUTPUT_LANGUAGE_RULE

ROOT = Path(__file__).resolve().parents[2] / "app"

# A module that asks the LLM for prose a reader sees, and the function holding it.
PROMPT_SITES = {
    "agents/report_agent.py": "_generate_llm_report",
    "agents/decision_agent.py": "_llm_decision_synthesis",
    "react_agent/prompts.py": "REASONING_SYSTEM_PROMPT",
}


@pytest.mark.parametrize(
    ("module", "holder"), sorted(PROMPT_SITES.items()), ids=lambda value: str(value)
)
def test_reader_facing_prompt_states_the_output_language(module: str, holder: str) -> None:
    source = (ROOT / module).read_text(encoding="utf-8")
    assert "from app.utils.llm_language import OUTPUT_LANGUAGE_RULE" in source
    assert source.count("OUTPUT_LANGUAGE_RULE") >= 2, holder


def test_rule_defaults_to_chinese_and_follows_the_query() -> None:
    assert "Simplified Chinese" in OUTPUT_LANGUAGE_RULE
    assert "user's query" in OUTPUT_LANGUAGE_RULE


def test_report_template_titles_the_report_for_a_chinese_reader() -> None:
    from app.react_agent.prompts import REASONING_SYSTEM_PROMPT

    assert '"title": "个股研究报告:SYMBOL"' in REASONING_SYSTEM_PROMPT
