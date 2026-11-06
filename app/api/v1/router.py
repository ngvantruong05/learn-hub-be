from fastapi import APIRouter

from app.api.v1.endpoints import attempts, generations, health, materials, quizzes, users

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(users.router)
api_router.include_router(quizzes.router)
api_router.include_router(generations.router)
api_router.include_router(attempts.router)
api_router.include_router(materials.router)
