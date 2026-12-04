import pytest

from app.agent.knowledge import grounded_answer

OUT_OF_KB = [
    "What is the capital of France?",
    "Do you repair iPhone screens for free?",
    "What is the price of a laptop battery replacement?",
    "Who is the owner of this studio?",
    "Do you offer a warranty on repairs?",
    "Can I pay by credit card or UPI?",
    "Is there parking near the studio?",
    "Do you provide home pickup service?",
]

IN_KB = [
    ("What time do you open on Sunday?", "hours-and-booking-policy"),
    ("What are your opening hours?", "hours-and-booking-policy"),
    ("what are your hours", "hours-and-booking-policy"),
    ("Are you open on Sundays?", "hours-and-booking-policy"),
    ("mujhe batao studio kab khula hai", "hours-and-booking-policy"),
    ("How much does a consultation cost?", "services"),
    ("How much is a device diagnostic?", "services"),
    ("How long is an express repair?", "services"),
]


@pytest.mark.parametrize("question", OUT_OF_KB)
def test_out_of_knowledge_base_questions_are_not_answered(question):
    assert grounded_answer(question) is None


@pytest.mark.parametrize("question,source", IN_KB)
def test_in_knowledge_base_questions_are_grounded_in_the_right_section(question, source):
    answer = grounded_answer(question)
    assert answer is not None
    assert answer["sources"][0]["id"] == source
