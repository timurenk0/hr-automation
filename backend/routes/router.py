from fastapi import APIRouter

from ai.router import router as ai_router
from pdf.router import router as pdf_router
from routes.health import router as health_router
from scraper.router import router as scraper_router


router = APIRouter(prefix="/api")
router.include_router(pdf_router)
router.include_router(health_router)
router.include_router(scraper_router)
router.include_router(ai_router)
