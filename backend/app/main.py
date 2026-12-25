from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import DataError

from app.commentator import commentator
from app.config import settings
from app.migrations import require_current_schema

from app.routes.ask_route import router as ask_router
from app.routes.auth_routes import router as auth_router
from app.routes.match_route import router as match_router
from app.routes.ball_route import router as ball_router
from app.routes.chat_route import router as chat_router
from app.routes.prediction_route import router as prediction_router
from app.routes.simulation_route import router as simulation_router
from app.services.ai import ai
from app.services.moderation import moderator
from app.simulator import simulator
from app.websocket_manager import hub


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Alembic owns the tables, so stop early if a migration is missing.
    require_current_schema()
    moderator.start()
    ai.start()
    commentator.start()
    if settings.simulator_enabled:
        simulator.start()
    yield
    await simulator.stop()
    await commentator.stop()
    await ai.stop()
    await moderator.stop()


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
    # Lets the website say how long to wait after too many messages.
    expose_headers=["Retry-After"],
)

# Register API routes
app.include_router(auth_router)
app.include_router(match_router)
app.include_router(ball_router)
app.include_router(simulation_router)
app.include_router(prediction_router)
app.include_router(chat_router)
app.include_router(ask_router)


# PostgreSQL refuses some text that SQLite accepts, such as a NUL character.
# That is a mistake in the request, not in the server.
@app.exception_handler(DataError)
def refuse_unstorable_value(_request, _error):
    return JSONResponse(
        {"detail": "The request contains a value that cannot be stored"}, 422)


# Anyone may watch. Nothing a client sends here is acted on.
@app.websocket("/ws")
async def live_feed(websocket: WebSocket):
    await hub.serve(websocket)


@app.get("/")
def home():
    return {"message": "Welcome to Krikbuzz Live API"}


@app.get("/api/health")
def health_check():
    return {"status": "ok"}
