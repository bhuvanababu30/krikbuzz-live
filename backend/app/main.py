from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import Base, engine
from app import models

from app.routes.auth_routes import router as auth_router
from app.routes.match_route import router as match_router
from app.routes.ball_route import router as ball_router

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Krikbuzz Live API",
    description="Real-time cricket match centre",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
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
