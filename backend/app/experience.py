"""Read-only learning and teaching views, scoped to the signed-in participant."""

from fastapi import APIRouter
from sqlalchemy import func, select

from app.models import Course, Enrollment, Lesson, Review, Work
from app.routes import DB, Actor, Limit, Offset, Teacher, course_view, row, work_view

router = APIRouter(prefix="/v1")


@router.get("/journey", tags=["Learning"])
def journey(actor: Actor, db: DB, limit: Limit = 20, offset: Offset = 0):
    # Unlike the review queue, this endpoint is always personal, including for
    # accounts that also hold a reviewer or administrator role.
    owned = Work.author_id == actor.id
    counts = dict(db.execute(select(Work.status, func.count(Work.id)).where(owned).group_by(Work.status)).all())
    review_count = select(func.count(Review.id)).where(Review.work_id == Work.id).correlate(Work).scalar_subquery()
    entries = db.execute(
        select(Work, Lesson.title, Course.id, Course.title, review_count)
        .outerjoin(Lesson, Work.lesson_id == Lesson.id)
        .outerjoin(Course, Lesson.course_id == Course.id)
        .where(owned).order_by(Work.created_at.desc(), Work.id.desc()).limit(limit).offset(offset)
    )
    enrolled = Enrollment.user_id == actor.id
    enrollments = db.execute(
        select(Enrollment, Course).join(Course, Course.id == Enrollment.course_id)
        .where(enrolled).order_by(Enrollment.created_at.desc(), Enrollment.id.desc()).limit(limit).offset(offset)
    )
    return {
        "items": [{**work_view(work), "lesson_title": lesson_title, "course_id": course_id,
                   "course_title": course_title, "review_count": reviews}
                  for work, lesson_title, course_id, course_title, reviews in entries],
        "enrollments": [{"course_id": enrollment.course_id, "title": course.title,
                         "enrolled_at": enrollment.created_at} for enrollment, course in enrollments],
        "summary": {
            "enrolled_courses": db.scalar(select(func.count(Enrollment.id)).where(enrolled)),
            "submitted": sum(counts.values()),
            "under_review": sum(counts.get(status, 0) for status in ("submitted", "pending", "challenged")),
            "completed": counts.get("settled", 0),
            "needs_revision": counts.get("rejected", 0),
        },
        "limit": limit, "offset": offset,
    }


@router.get("/teaching/overview", tags=["Education"])
def teaching_overview(actor: Teacher, db: DB, limit: Limit = 20, offset: Offset = 0):
    owned = Course.teacher_id == actor.id
    lesson_count = select(func.count(Lesson.id)).where(Lesson.course_id == Course.id).correlate(Course).scalar_subquery()
    enrollment_count = select(func.count(Enrollment.id)).where(Enrollment.course_id == Course.id).correlate(Course).scalar_subquery()
    submissions = select(func.count(Work.id)).join(Lesson, Work.lesson_id == Lesson.id).where(Lesson.course_id == Course.id).correlate(Course)
    course_rows = db.execute(
        select(Course, lesson_count, enrollment_count, submissions.scalar_subquery(),
               submissions.where(Work.status == "settled").scalar_subquery())
        .where(owned).order_by(Course.created_at.desc(), Course.id.desc()).limit(limit).offset(offset)
    )
    work_rows = db.execute(
        select(Work, Lesson, Course).join(Lesson, Work.lesson_id == Lesson.id)
        .join(Course, Lesson.course_id == Course.id).where(owned)
        .order_by(Work.created_at.desc(), Work.id.desc()).limit(limit).offset(offset)
    )
    work_counts = dict(db.execute(
        select(Work.status, func.count(Work.id)).join(Lesson, Work.lesson_id == Lesson.id)
        .join(Course, Lesson.course_id == Course.id).where(owned).group_by(Work.status)
    ).all())
    return {
        "courses": [{**course_view(course), "lesson_count": lessons, "enrollment_count": enrolled,
                     "submission_count": submitted, "completed_count": completed}
                    for course, lessons, enrolled, submitted, completed in course_rows],
        # Teaching permission does not grant access to private student answers,
        # evidence, names, emails or profile details. Independent review uses
        # the existing reviewer-authorized work endpoints.
        "submissions": [{**row(work, "id", "lesson_id", "status", "created_at", "eligible_at", "settled_at"),
                         "lesson_title": lesson.title, "course_id": course.id, "course_title": course.title}
                        for work, lesson, course in work_rows],
        "summary": {
            "courses": db.scalar(select(func.count(Course.id)).where(owned)),
            "learners": db.scalar(select(func.count(func.distinct(Enrollment.user_id)))
                                  .join(Course, Enrollment.course_id == Course.id).where(owned)),
            "submissions": sum(work_counts.values()),
            "completed": work_counts.get("settled", 0),
        },
        "limit": limit, "offset": offset,
    }
