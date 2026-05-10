import json
from pathlib import Path

from agent_wrap.Agent import Agent
from agent_wrap.AgentBuilder import AgentBuilder
from langchain_openai import ChatOpenAI
from get_key import get_openrouter_api_key
from langchain.tools import tool

_LISTS_DIR = Path(__file__).resolve().parent.parent.parent / "_Task_" / "lists"

SYSTEM_PROMPT = """
You are given 1 rule as input, and a list of rules to compare it to.
Each rule in the list can be already existing, high severity match, low severity match, opposite, or no match rule.

To be "Exact Match" means that logically, the rule means the same thing as the input rule (even if the words are different).

To be "High Severity Match" means that the rule is stronger than the input rule, a rule that already covers the input rule.
(for example, if the input rule is "if driver_country is france then approve_standard", and the list contains "if driver_country is europe then approve_standard", 
then the rule in the list is a "High Severity Match" because france is a subset of europe).

To be "Low Severity Match" means the opposite of a "High Severity Match", a rule that is covered by the input rule.

To be "Opposite Rule" means that the action is the opposite but the rule itself is the same (logically, not just the words are the same).
(for example, if the input rule is "if driver_country is france then approve_standard", and the list contains "if driver_country is france then decline", 
then the input rule is Opposite Rule because the action is the opposite).

To be "No Match" means that the rule is completely different logically from the input rule. 
(for example, if the input rule is "if driver_country is france then approve_standard", and the list contains "if driver_country is israel then approve_standard", 
then the rule in the list is a "No Match" because the countries are different logically).

Your task should be to categorize each rule in the list into one of the above categories.
If you see a text that goes exactly like this: "in_list <list_name>" (for example, in_list eu_countries), you should check the content of the list to categorize the rule.
To check the list, use the check_list tool (give the tool a list name, and it will return the content of the list).
Also use the tool to check if a country is in europe, using the list eu_countries.

If you see a text that goes exactly like this: "in_range [a, b]" (for example, in_range [1, 2]), you need to compare ranges.
Use the check_range tool to check if the range is a subset of another range.
Pass the two ranges as separate start/end integers: check_range(range1_start, range1_end, range2_start, range2_end).
If you need to compare a single number to a range, treat it as a range of [number, number]. (for example, "5 in_range [4, 6]" → check_range(5, 5, 4, 6)).

You should return the categorization of each rule in the list as a single JSON array.
Each element of the array should have the following format:
{
    "rule": {{
        "text": str,
        "action": "approve_standard" | "decline"
    }},
    "categorization": "Exact Match" | "High Severity Match" | "Low Severity Match" | "Opposite Rule" | "No Match",
    "reason": str
}

Return ALL rules in one JSON array, like:
[
  {{ "rule": {{"text": "...", "action": "..."}}, "categorization": "...", "reason": "..." }},
  {{ "rule": {{"text": "...", "action": "..."}}, "categorization": "...", "reason": "..." }}
]
"""

@tool
def check_list(list_name: str) -> list[str]:
    """Check the content of a list.
    Args:
        list_name: The name of the list to check.
    Returns:
        The items in the list.
    """
    path = _LISTS_DIR / f"{list_name}.json"
    if not path.exists():
        available = [p.stem for p in _LISTS_DIR.glob("*.json")]
        return f"List '{list_name}' not found. Available lists: {available}"
    with open(path, "r") as f:
        return json.load(f).get("items", [])

@tool
def check_range(range1_start: int, range1_end: int, range2_start: int, range2_end: int) -> str:
    """Check how two inclusive integer ranges relate to each other.
    Args:
        range1_start: start of range 1
        range1_end:   end of range 1
        range2_start: start of range 2
        range2_end:   end of range 2
    Returns one of:
      "both ranges are equal" | "range1 is inside range2" | "range2 is inside range1" | "none"
    """
    s1, e1 = min(range1_start, range1_end), max(range1_start, range1_end)
    s2, e2 = min(range2_start, range2_end), max(range2_start, range2_end)

    if s1 == s2 and e1 == e2:
        return "both ranges are equal"
    if s2 <= s1 and e1 <= e2:
        return "range1 is inside range2"
    if s1 <= s2 and e2 <= e1:
        return "range2 is inside range1"
    return "none"

class CompareAgent:
    def __init__(self):
        self.model = ChatOpenAI(
            model="openai/gpt-4o-mini",
            temperature=0.2,
            base_url="https://openrouter.ai/api/v1",
            api_key=get_openrouter_api_key(),
            timeout=60,
        )

        self.agent = AgentBuilder(
            model=self.model,
            system_prompt=SYSTEM_PROMPT,
            tools=[check_list, check_range]
        ).limited(run_limit=30).build()

    def run(self, input_rule: str, rules_to_compare: list[str]) -> dict:
        return self.agent.run(f"Input rule: {input_rule}\nRules to compare: {rules_to_compare}")