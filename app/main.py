from fastapi import FastAPI
from contextlib import asynccontextmanager

# Variável global para armazenar o modelo na memória
ml_models = {}

@asynccontextmanager
async def lifespan(app: FastAPI):
    # CÓDIGO QUE RODA AO LIGAR O SERVIDOR
    print("Iniciando servidor e conectando ao Neo4j...")
    # ml_models["llama"] = carregar_modelo_aqui()
    yield
    # CÓDIGO QUE RODA AO DESLIGAR O SERVIDOR
    print("Desligando servidor e limpando memória...")
    ml_models.clear()

app = FastAPI(
    title="Aura Lex AI Engine",
    lifespan=lifespan
)

@app.get("/health")
def health_check():
    return {"status": "ok", "message": "API rodando com sucesso"}