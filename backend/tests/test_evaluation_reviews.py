"""The evaluation review lifecycle (Run 5): accept, challenge, dismiss, review
history, the latest-accepted rule, audit events and retention.

Evaluations are produced by the real grading service with the fake provider and
synthetic submissions (the ``ctx`` fixture of ``test_grading``); nothing touches
the network.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.ai.types import AIError
from app.db.session import create_db_engine
from app.models import (
    Assignment,
    AuditEvent,
    Course,
    Evaluation,
    EvaluationItem,
    EvaluationReview,
)
from tests.test_grading import STRUCTURE, ctx, item, reply  # noqa: F401  (fixture)

QUESTIONS = [{"key": "1", "max_marks": 5}]


def evaluate(ctx, sid: str, marks: float = 5, **body) -> dict:  # noqa: F811
    verdict = "correct" if marks == 5 else "minor_error"
    issues = (
        []
        if marks == 5
        else [
            {
                "description": "Missing a step.",
                "kind": "omission",
                "severity": "minor",
                "marks_deducted": 5 - marks,
                "evidence": {"missing": True},
            }
        ]
    )
    ctx.fake.queue(reply(item("1", verdict, marks, issues=issues)))
    payload = {"questions": QUESTIONS, **body} if "supersedes_evaluation_id" not in body else body
    response = ctx.evaluate(sid, payload)
    assert response.status_code == 201, response.text
    return response.json()


def review(ctx, sid: str, eid: str, action: str, **body):  # noqa: F811
    return ctx.client.post(
        f"/api/submissions/{sid}/evaluations/{eid}/reviews", json={"action": action, **body}
    )


def result(ctx, assignment_id: str | None = None) -> dict:  # noqa: F811
    response = ctx.client.get(
        f"/api/assignments/{assignment_id or ctx.assignment_id}/accepted-evaluation"
    )
    assert response.status_code == 200, response.text
    return response.json()


def snapshot(ctx, evaluation_id: str) -> tuple:  # noqa: F811
    with ctx.factory() as s:
        row = s.execute(text("SELECT * FROM evaluations WHERE id = :i"), {"i": evaluation_id}).one()
        items = s.execute(
            text("SELECT * FROM evaluation_items WHERE evaluation_id = :i ORDER BY sequence"),
            {"i": evaluation_id},
        ).all()
    return tuple(row), [tuple(i) for i in items]


# ---------------------------------------------------------------- actions


def test_accept_records_a_review_and_leaves_the_evaluation_unchanged(ctx):  # noqa: F811
    sid = ctx.submission()
    evaluation = evaluate(ctx, sid)
    assert evaluation["review_state"] == "unreviewed"
    before = snapshot(ctx, evaluation["id"])

    response = review(ctx, sid, evaluation["id"], "accepted", comment="Looks right to me.")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["action"] == "accepted" and body["previous_state"] == "unreviewed"
    assert body["review_state"] == "accepted" and body["comment"] == "Looks right to me."

    assert snapshot(ctx, evaluation["id"]) == before  # the grading result is untouched
    detail = ctx.client.get(f"/api/evaluations/{evaluation['id']}").json()
    assert detail["review_state"] == "accepted" and detail["total_marks"] == 5.0
    history = ctx.client.get(f"/api/submissions/{sid}/evaluations").json()["evaluations"]
    assert history[0]["review_state"] == "accepted"

    current = result(ctx)
    assert current["status"] == "accepted"
    assert current["label"] == "Accepted by you (AI-assisted, not an official grade)"
    assert current["evaluation"]["id"] == evaluation["id"]
    assert current["evaluation"]["official"] is False
    assert current["accepted_review"]["id"] == body["id"]


def test_challenge_overall_and_per_item(ctx):  # noqa: F811
    sid = ctx.submission()
    ctx.fake.queue(reply(item("1.a", marks=2), item("1.b", marks=3)), reply(item("2", marks=5)))
    evaluation = ctx.evaluate(sid, {"questions": STRUCTURE}).json()
    response = review(
        ctx,
        sid,
        evaluation["id"],
        "challenged",
        comment="Two parts deserve another look.",
        item_challenges=[
            {"item_key": "1.b", "argument": "My answer is equivalent; see line 2."},
            {"item_key": "2", "argument": "The product rule was stated."},
        ],
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["review_state"] == "challenged"
    assert [c["item_key"] for c in body["item_challenges"]] == ["1.b", "2"]
    # a challenge alone does not produce a result for the assignment
    current = result(ctx)
    assert current["status"] == "not_accepted"
    assert current["evaluation"]["review_state"] == "challenged"


@pytest.mark.parametrize(
    ("body", "code", "fragment"),
    [
        ({"action": "challenged"}, "invalid_review", "needs an argument"),
        (
            {"action": "challenged", "item_challenges": [{"item_key": "9", "argument": "x"}]},
            "invalid_review",
            "'9' is not an item of this evaluation",
        ),
        (
            {
                "action": "challenged",
                "item_challenges": [
                    {"item_key": "1", "argument": "x"},
                    {"item_key": "1", "argument": "y"},
                ],
            },
            "invalid_review",
            "challenged twice",
        ),
        (
            {"action": "challenged", "item_challenges": [{"item_key": "1", "argument": "  "}]},
            "invalid_review",
            "give an argument",
        ),
        (
            {"action": "accepted", "item_challenges": [{"item_key": "1", "argument": "x"}]},
            "invalid_review",
            "only be given with the action 'challenged'",
        ),
    ],
)
def test_invalid_challenges(ctx, body, code, fragment):  # noqa: F811
    sid = ctx.submission()
    evaluation = evaluate(ctx, sid)
    response = ctx.client.post(
        f"/api/submissions/{sid}/evaluations/{evaluation['id']}/reviews", json=body
    )
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == code and fragment in error["message"]
    with ctx.factory() as s:
        assert s.scalar(select(func.count()).select_from(EvaluationReview)) == 0


def test_request_validation(ctx):  # noqa: F811
    sid = ctx.submission()
    evaluation = evaluate(ctx, sid)
    url = f"/api/submissions/{sid}/evaluations/{evaluation['id']}/reviews"
    for body in (
        {},
        {"action": "approve"},
        {"action": "accepted", "extra": 1},
        {"action": "accepted", "comment": "x" * 2001},
        {"action": "challenged", "item_challenges": [{"item_key": "1"}]},
    ):
        response = ctx.client.post(url, json=body)
        assert response.status_code == 422, body
        assert response.json()["error"]["code"] == "validation_error", body


def test_dismiss_removes_an_evaluation_from_the_result(ctx):  # noqa: F811
    sid = ctx.submission()
    older = evaluate(ctx, sid, 3)
    newer = evaluate(ctx, sid, 5)
    assert result(ctx)["evaluation"]["id"] == newer["id"]  # latest, unreviewed
    assert result(ctx)["evaluation"]["review_state"] == "unreviewed"
    assert review(ctx, sid, newer["id"], "dismissed").status_code == 201
    current = result(ctx)
    assert current["status"] == "not_accepted" and current["evaluation"]["id"] == older["id"]
    assert review(ctx, sid, older["id"], "dismissed").status_code == 201
    current = result(ctx)
    assert current == {
        "assignment_id": ctx.assignment_id,
        "evaluations_considered": 2,
        "status": "none",
        "label": None,
        "evaluation": None,
        "accepted_review": None,
    }
    # still in history, unchanged
    history = ctx.client.get(f"/api/submissions/{sid}/evaluations").json()["evaluations"]
    assert [h["review_state"] for h in history] == ["dismissed", "dismissed"]


# ---------------------------------------------------------------- transitions and history


def test_review_history_and_transitions(ctx):  # noqa: F811
    sid = ctx.submission()
    eid = evaluate(ctx, sid)["id"]
    steps = [
        ("accepted", 201, "unreviewed"),
        ("accepted", 409, None),  # already accepted
        ("challenged", 201, "accepted"),  # withdraws the acceptance
        ("challenged", 201, "challenged"),  # a further argument
        ("dismissed", 201, "challenged"),
        ("dismissed", 409, None),
        ("challenged", 409, None),  # a dismissed evaluation can only be accepted again
        ("accepted", 201, "dismissed"),
    ]
    for action, status, previous in steps:
        response = review(ctx, sid, eid, action, comment=f"{action} note")
        assert response.status_code == status, (action, response.text)
        if status == 201:
            assert response.json()["previous_state"] == previous
        else:
            error = response.json()["error"]
            assert error["code"] == "invalid_review_transition"
            assert error["details"]["current_state"] in {"accepted", "dismissed"}
            assert action not in error["details"]["allowed_actions"]

    history = ctx.client.get(f"/api/submissions/{sid}/evaluations/{eid}/reviews").json()
    assert history["review_state"] == "accepted"
    assert history["allowed_actions"] == ["challenged", "dismissed"]
    actions = [r["action"] for r in history["reviews"]]
    assert actions == ["accepted", "challenged", "challenged", "dismissed", "accepted"]
    sequences = [r["sequence"] for r in history["reviews"]]
    assert sequences == sorted(sequences) and len(set(sequences)) == 5
    assert history["reviews"][1]["comment"] == "challenged note"
    with ctx.factory() as s:
        assert s.scalar(select(func.count()).select_from(EvaluationReview)) == 5


def test_unreviewed_history_is_empty(ctx):  # noqa: F811
    sid = ctx.submission()
    eid = evaluate(ctx, sid)["id"]
    history = ctx.client.get(f"/api/submissions/{sid}/evaluations/{eid}/reviews").json()
    assert history == {
        "evaluation_id": eid,
        "review_state": "unreviewed",
        "allowed_actions": ["accepted", "challenged", "dismissed"],
        "reviews": [],
    }


def test_failed_evaluations_cannot_be_reviewed(ctx):  # noqa: F811
    sid = ctx.submission()
    ctx.fake.queue(AIError("unavailable", "Down.", provider="fake"))
    response = ctx.evaluate(sid, {"questions": QUESTIONS})
    failed_id = response.json()["error"]["details"]["evaluation_id"]
    for action in ("accepted", "challenged", "dismissed"):
        response = review(ctx, sid, failed_id, action, comment="x")
        assert response.status_code == 409
        error = response.json()["error"]
        assert error["code"] == "evaluation_not_reviewable"
        assert error["details"] == {"evaluation_state": "failed"}
    history = ctx.client.get(f"/api/submissions/{sid}/evaluations/{failed_id}/reviews").json()
    assert history["allowed_actions"] == [] and history["reviews"] == []
    assert result(ctx)["status"] == "none"  # a failed attempt is never shown as a result
    assert result(ctx)["evaluations_considered"] == 0


# ---------------------------------------------------------------- latest accepted rule


def test_latest_accepted_across_attempts_and_reassessments(ctx):  # noqa: F811
    first_attempt = ctx.submission("1: f'(x) = x")
    a = evaluate(ctx, first_attempt, 2)
    assert result(ctx)["status"] == "not_accepted"
    assert review(ctx, first_attempt, a["id"], "accepted").status_code == 201
    assert result(ctx)["evaluation"]["id"] == a["id"]

    # a reassessment does not replace the accepted result until it is accepted
    b = evaluate(ctx, first_attempt, 3, supersedes_evaluation_id=a["id"])
    assert result(ctx)["evaluation"]["id"] == a["id"]

    # a later attempt and its evaluation do not either
    second_attempt = ctx.submission("1: f'(x) = 2x")
    c = evaluate(ctx, second_attempt, 5)
    current = result(ctx)
    assert current["evaluation"]["id"] == a["id"] and current["evaluations_considered"] == 3
    assert current["evaluation"]["attempt_number"] == 1

    assert review(ctx, second_attempt, c["id"], "accepted").status_code == 201
    current = result(ctx)
    assert current["evaluation"]["id"] == c["id"]
    assert current["evaluation"]["attempt_number"] == 2
    assert current["evaluation"]["total_marks"] == 5.0

    # the most recent acceptance wins, even for an older evaluation
    assert review(ctx, first_attempt, b["id"], "accepted").status_code == 201
    assert result(ctx)["evaluation"]["id"] == b["id"]

    # withdrawing it falls back to the acceptance still standing
    assert review(ctx, first_attempt, b["id"], "challenged", comment="Too low").status_code == 201
    assert result(ctx)["evaluation"]["id"] == c["id"]
    assert review(ctx, second_attempt, c["id"], "dismissed").status_code == 201
    assert result(ctx)["evaluation"]["id"] == a["id"]
    assert review(ctx, first_attempt, a["id"], "dismissed").status_code == 201
    current = result(ctx)
    assert current["status"] == "not_accepted"
    assert current["evaluation"]["id"] == b["id"]  # newest completed one not dismissed
    assert current["evaluation"]["review_state"] == "challenged"


def test_result_is_per_assignment(ctx):  # noqa: F811
    sid = ctx.submission()
    eid = evaluate(ctx, sid)["id"]
    review(ctx, sid, eid, "accepted")
    with ctx.factory() as s, s.begin():
        other = Assignment(
            course_id=ctx.course_id,
            provider_key="user:ps9",
            title="PS 9",
            instructions="Question 1. Integrate x.",
        )
        s.add(other)
        s.flush()
        other_id = other.id
    assert result(ctx, other_id)["status"] == "none"
    assert result(ctx)["evaluation"]["id"] == eid
    response = ctx.client.get("/api/assignments/missing/accepted-evaluation")
    assert response.status_code == 404


# ---------------------------------------------------------------- associations


def test_evaluation_must_belong_to_the_submission(ctx):  # noqa: F811
    sid = ctx.submission()
    eid = evaluate(ctx, sid)["id"]
    other_sid = ctx.submission("another attempt")
    for url in (
        f"/api/submissions/{other_sid}/evaluations/{eid}/reviews",
        f"/api/submissions/missing/evaluations/{eid}/reviews",
        f"/api/submissions/{sid}/evaluations/missing/reviews",
    ):
        response = ctx.client.post(url, json={"action": "accepted"})
        assert response.status_code == 404, url
        assert response.json()["error"]["code"] == "not_found"
        assert ctx.client.get(url).status_code == 404
    with ctx.factory() as s:
        assert s.scalar(select(func.count()).select_from(EvaluationReview)) == 0


# ---------------------------------------------------------------- audit


def test_review_actions_are_audited_without_content(ctx):  # noqa: F811
    secret = "My private reasoning about line 2"
    sid = ctx.submission()
    eid = evaluate(ctx, sid)["id"]
    review(
        ctx,
        sid,
        eid,
        "challenged",
        comment=secret,
        item_challenges=[{"item_key": "1", "argument": secret}],
    )
    review(ctx, sid, eid, "accepted")
    with ctx.factory() as s:
        events = s.scalars(
            select(AuditEvent)
            .where(AuditEvent.event_type == "evaluation_reviewed")
            .order_by(AuditEvent.created_at)
        ).all()
        reviews = s.scalars(select(EvaluationReview).order_by(EvaluationReview.sequence)).all()
    assert [e.entity_id for e in events] == [eid, eid]
    assert [e.entity_type for e in events] == ["evaluation", "evaluation"]
    assert events[0].event_data == {
        "review_id": reviews[0].id,
        "action": "challenged",
        "previous_state": "unreviewed",
        "submission_id": sid,
        "assignment_id": ctx.assignment_id,
        "has_comment": True,
        "item_challenge_count": 1,
    }
    assert events[1].event_data["action"] == "accepted"
    assert events[1].event_data["has_comment"] is False
    dump = json.dumps([e.event_data for e in events])
    assert secret not in dump and "f'(x)" not in dump and "Rationale" not in dump


def test_rejected_actions_are_not_audited(ctx):  # noqa: F811
    sid = ctx.submission()
    eid = evaluate(ctx, sid)["id"]
    review(ctx, sid, eid, "accepted")
    assert review(ctx, sid, eid, "accepted").status_code == 409
    with ctx.factory() as s:
        count = s.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(AuditEvent.event_type == "evaluation_reviewed")
        )
    assert count == 1


# ---------------------------------------------------------------- retention


def test_reviews_are_not_erased_by_cascades(ctx):  # noqa: F811
    sid = ctx.submission()
    eid = evaluate(ctx, sid)["id"]
    review(ctx, sid, eid, "accepted")
    with ctx.factory() as s:
        with pytest.raises(IntegrityError):
            s.execute(text("DELETE FROM evaluation_items WHERE evaluation_id = :i"), {"i": eid})
            s.execute(text("DELETE FROM evaluations WHERE id = :i"), {"i": eid})
            s.commit()
        s.rollback()
        assert s.scalar(select(func.count()).select_from(EvaluationReview)) == 1
        assert s.get(Evaluation, eid) is not None

    assert ctx.client.delete(f"/api/assignments/{ctx.assignment_id}").status_code == 409
    assert ctx.client.delete(f"/api/courses/{ctx.course_id}").status_code == 409
    with ctx.factory() as s:
        assert s.scalar(select(func.count()).select_from(EvaluationReview)) == 1


def test_confirmed_deletion_removes_reviews_explicitly_and_audits_counts(ctx):  # noqa: F811
    sid = ctx.submission()
    first = evaluate(ctx, sid, 3)
    second = evaluate(ctx, sid, 5, supersedes_evaluation_id=first["id"])
    review(ctx, sid, first["id"], "accepted")
    review(ctx, sid, first["id"], "dismissed")
    review(ctx, sid, second["id"], "accepted")
    response = ctx.client.delete(f"/api/assignments/{ctx.assignment_id}?delete_evaluations=true")
    assert response.status_code == 204, response.text
    with ctx.factory() as s:
        for model in (EvaluationReview, EvaluationItem, Evaluation):
            assert s.scalar(select(func.count()).select_from(model)) == 0
        event = s.scalars(
            select(AuditEvent).where(AuditEvent.event_type == "evaluations_deleted")
        ).one()
        assert event.event_data == {"count": 2, "review_count": 3}
        # the review audit trail survives the deletion
        reviewed = s.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(AuditEvent.event_type == "evaluation_reviewed")
        )
        assert reviewed == 3


# ---------------------------------------------------------------- migration


def test_migration_0010_upgrade_and_downgrade_keep_existing_data(database_url):
    from alembic import command
    from sqlalchemy import inspect

    from tests.conftest import make_alembic_config

    config = make_alembic_config(database_url)
    command.upgrade(config, "0009")
    engine = create_db_engine(database_url)
    with sessionmaker(bind=engine)() as s, s.begin():
        s.add(
            Course(
                provider="ocw",
                provider_course_uid="keep",
                course_number="1",
                title="Kept",
                original_url="https://ocw.mit.edu/courses/kept/",
            )
        )
    command.upgrade(config, "0010")
    assert "evaluation_reviews" in inspect(engine).get_table_names()
    command.downgrade(config, "0009")
    names = set(inspect(engine).get_table_names())
    assert "evaluation_reviews" not in names and "evaluations" in names
    command.upgrade(config, "head")
    with engine.connect() as c:
        assert c.execute(text("SELECT title FROM courses")).scalars().all() == ["Kept"]
    engine.dispose()
