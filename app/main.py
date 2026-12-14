from contextlib import asynccontextmanager

from fastapi import FastAPI

# Variável global para armazenar o modelo na memória
ml_models = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Inicialização
    neo4j_client.connect()
    ai_pipeline.initialize_local_model()  # no-op se AI_PROVIDER != "local"
    yield
    # Encerramento
    neo4j_client.disconnect()



app = FastAPI(title="Aura Lex AI Engine", lifespan=lifespan)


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
    return {"status": "ok", "message": "API rodando com sucesso"}
