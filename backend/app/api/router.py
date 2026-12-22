"""Collects every route module under the ``/api`` prefix."""

from fastapi import APIRouter

from app.api.routes import ai, courses, evaluations, health, imports, study, submissions

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
api_router.include_router(imports.router)
api_router.include_router(courses.router)
api_router.include_router(submissions.router)
api_router.include_router(ai.router)
api_router.include_router(study.router)
api_router.include_router(evaluations.router)
