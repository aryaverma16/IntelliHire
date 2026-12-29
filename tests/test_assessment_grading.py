from backend.app.models import (
    WrittenAssessment,
    AssessmentQuestion,
    AssessmentSubmission,
    AssessmentAnswer,
)
from backend.app.assessment_grading import grade_objective_answers


def test_objective_grading():
    assessment = WrittenAssessment(
        total_marks=5,
        questions=[
            AssessmentQuestion(
                id=1,
                question_type="mcq",
                correct_answer="Python",
                marks=1,
            ),
            AssessmentQuestion(
                id=2,
                question_type="mcq",
                correct_answer="NumPy",
                marks=1,
            ),
            AssessmentQuestion(
                id=3,
                question_type="mcq",
                correct_answer="Pandas",
                marks=1,
            ),
            AssessmentQuestion(
                id=4,
                question_type="short_answer",
                correct_answer="Overfitting",
                marks=2,
            ),
        ],
    )

    submission = AssessmentSubmission(
        status="submitted",
        assessment=assessment,
        answers=[
            AssessmentAnswer(
                question_id=1,
                answer_text="Python",
            ),
            AssessmentAnswer(
                question_id=2,
                answer_text="Matplotlib",
            ),
            AssessmentAnswer(
                question_id=4,
                answer_text="Learning training data too closely.",
            ),
        ],
    )

    grade_objective_answers(submission)

    answers = {
        a.question_id: a
        for a in submission.answers
    }

    assert answers[1].awarded_marks == 1
    assert answers[2].awarded_marks == 0
    assert answers[3].awarded_marks == 0
    assert answers[4].awarded_marks is None

    grade_objective_answers(submission)
    assert len(submission.answers) == 4


import pytest

from backend.app.assessment_grading import (
    evaluate_short_answer,
    AssessmentGradingError,
)


class FakeGradingProvider:
    def __init__(self, response):
        self.response = response
        self.calls = 0

    def complete(self, **kwargs):
        self.calls += 1

        if isinstance(self.response, Exception):
            raise self.response

        return self.response


def make_short_question():
    return AssessmentQuestion(
        id=5,
        question_type="short_answer",
        question_text="What is overfitting?",
        correct_answer="Poor generalization to unseen data.",
        grading_criteria="Explain excessive learning of training data.",
        marks=2,
    )


@pytest.mark.parametrize("marks", [0, 1, 2])
def test_valid_ai_grade(marks):
    provider = FakeGradingProvider(
        f'{{"awarded_marks": {marks}, "feedback": "Evaluation completed."}}'
    )

    grade = evaluate_short_answer(
        make_short_question(),
        "Learning training data too closely.",
        provider=provider,
    )

    assert grade.awarded_marks == marks
    assert grade.feedback == "Evaluation completed."
    assert provider.calls == 1


@pytest.mark.parametrize("response", [
    '{"awarded_marks": 3, "feedback": "Invalid"}',
    '{"awarded_marks": -1, "feedback": "Invalid"}',
    '{"awarded_marks": 1.5, "feedback": "Invalid"}',
    '{"awarded_marks": "2", "feedback": "Invalid"}',
    '{"awarded_marks": 2}',
    '{"awarded_marks": 2, "feedback": ""}',
    'Invalid JSON',
])
def test_invalid_ai_grade(response):
    provider = FakeGradingProvider(response)

    with pytest.raises(AssessmentGradingError):
        evaluate_short_answer(
            make_short_question(),
            "Candidate answer",
            provider=provider,
        )


def test_empty_short_answer():
    provider = FakeGradingProvider(None)

    grade = evaluate_short_answer(
        make_short_question(),
        "   ",
        provider=provider,
    )

    assert grade.awarded_marks == 0
    assert provider.calls == 0


def test_grading_provider_failure():
    provider = FakeGradingProvider(
        RuntimeError("Provider unavailable")
    )

    with pytest.raises(AssessmentGradingError):
        evaluate_short_answer(
            make_short_question(),
            "Candidate answer",
            provider=provider,
        )


from backend.app.assessment_grading import grade_complete_assessment


def make_combined_submission():
    question = make_short_question()
    second_question = make_short_question()
    second_question.id = 6

    return AssessmentSubmission(
        status="submitted",
        assessment=WrittenAssessment(
            total_marks=5,
            questions=[
                AssessmentQuestion(
                    id=1,
                    question_type="mcq",
                    correct_answer="Python",
                    marks=1,
                ),
                question,
                second_question,
            ],
        ),
        answers=[
            AssessmentAnswer(
                question_id=1,
                answer_text="Python",
            ),
            AssessmentAnswer(
                question_id=5,
                answer_text="Learning training data too closely.",
            ),
            AssessmentAnswer(
                question_id=6,
                answer_text="Poor generalization.",
            ),
        ],
    )


def test_complete_assessment_grading():
    submission = make_combined_submission()

    provider = FakeGradingProvider(
        '{"awarded_marks": 2, "feedback": "Correct."}'
    )

    grade_complete_assessment(submission, provider=provider)

    assert submission.status == "graded"
    assert submission.total_score == 5
    assert provider.calls == 2

    grade_complete_assessment(submission, provider=provider)

    assert provider.calls == 2
    assert len(submission.answers) == 3


def test_complete_grading_partial_failure():
    submission = make_combined_submission()

    class PartialFailureProvider:
        def __init__(self):
            self.calls = 0

        def complete(self, **kwargs):
            self.calls += 1

            if self.calls == 2:
                raise RuntimeError("Provider unavailable")

            return '{"awarded_marks": 2, "feedback": "Correct."}'

    provider = PartialFailureProvider()

    with pytest.raises(AssessmentGradingError):
        grade_complete_assessment(submission, provider=provider)

    assert provider.calls == 2
    assert submission.status == "submitted"
    assert submission.total_score is None

    answers = {
        a.question_id: a for a in submission.answers
    }

    assert answers[1].awarded_marks == 1
    assert answers[5].awarded_marks is None
    assert answers[6].awarded_marks is None

    recovery_provider = FakeGradingProvider(
        '{"awarded_marks": 2, "feedback": "Correct."}'
    )

    grade_complete_assessment(
        submission, provider=recovery_provider
    )

    assert submission.status == "graded"
    assert submission.total_score == 5
