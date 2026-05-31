from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from app.services import neo4j_client
from app.services import ai_pipeline
from app.routers import cases, analyze


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Inicialização
    neo4j_client.connect()
    ai_pipeline.initialize_local_model()  # no-op se AI_PROVIDER != "local"
    yield
    # Encerramento
    neo4j_client.disconnect()


app = FastAPI(
    title="Aura Lex AI Engine",
    description="API de análise jurídica com grafos de decisão (Neo4j) e IA (HuggingFace).",
    version="1.0.0",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# CORS — permite que o frontend Next.js (localhost:3000) acesse a API
# ---------------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        # Permite abrir o frontend-test.html direto do sistema de arquivos
        "null",
        "*",
    ],
    allow_credentials=False,  # credentials=False é obrigatório com allow_origins=["*"]
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
app.include_router(cases.router)
app.include_router(analyze.router)


# ---------------------------------------------------------------------------
# Endpoints utilitários
# ---------------------------------------------------------------------------
@app.get("/health", tags=["health"])
def health_check():
    return {"status": "ok", "message": "Aura Lex API rodando com sucesso"}