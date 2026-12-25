from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.migrations import require_current_schema

from app.routes.auth_routes import router as auth_router
from app.routes.match_route import router as match_router
from app.routes.ball_route import router as ball_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Alembic owns the tables, so stop early if a migration is missing.
    require_current_schema()
    yield


app = FastAPI(
    title="Krikbuzz Live API",
    description="Real-time cricket match centre",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API routes
app.include_router(auth_router)
app.include_router(match_router)
app.include_router(ball_router)


@app.get("/")
def home():
    return {"message": "Welcome to Krikbuzz Live API"}


@app.get("/api/health")
def health_check():
    return {"status": "ok"}
