import asyncio
import unittest

from giu_mcp.server import INSTRUCTIONS, mcp


def prompt_text(name, args):
    return asyncio.run(mcp.get_prompt(name, args)).messages[0].content.text


class Registration(unittest.TestCase):
    def test_tools(self):
        names = {t.name for t in asyncio.run(mcp.list_tools())}
        self.assertLessEqual({"portal_new_grades", "grading_rules", "save_grading_rules", "grade_calculator"}, names)
        self.assertEqual(len(names), 18)

    def test_prompts(self):
        prompts = {p.name: p for p in asyncio.run(mcp.list_prompts())}
        self.assertEqual(prompts["what_do_i_need"].title, "What do I need on the final?")
        self.assertEqual(prompts["do_i_need"].title, "Do I need this quiz or assignment?")
        text = prompt_text("do_i_need", {"course": "DSA", "item": "Quiz 3"})
        self.assertIn("Quiz 3", text)
        self.assertIn("grade_calculator", text)
        self.assertIn("grading_rules", prompt_text("what_do_i_need", {"course": "Databases", "target": "B+"}))
        self.assertIn("portal_new_grades", prompt_text("weekly_briefing", {}))

    def test_instructions(self):
        for phrase in ("Never do grade arithmetic yourself", "portal_new_grades only when", "save_grading_rules"):
            self.assertIn(phrase, INSTRUCTIONS)
