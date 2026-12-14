import json
import os
from datetime import datetime
from typing import Any

import requests
from pydantic import BaseModel, Field, ValidationError
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# ==============================================================================
# 1. CONFIGURAÇÃO, AUTENTICAÇÃO E SESSÃO RESILIENTE
# ==============================================================================
PUBLIC_API_KEY = os.getenv(
    "DATAJUD_API_KEY",
    "cDZHYzlZa0JadVREZDJCendQbXY6SkJlTzNjLV9TRENyQk1RdnFKZGRQdw=="
)

TRIBUNAL_ALIAS = "api_publica_tjse"
BASE_URL = f"https://api-publica.datajud.cnj.jus.br/{TRIBUNAL_ALIAS}/_search"

HEADERS = {
    "Authorization": f"APIKey {PUBLIC_API_KEY}",
    "Content-Type": "application/json"
}

def criar_sessao_http() -> requests.Session:
    session = requests.Session()
    retry_strategy = Retry(
        total=3,
        backoff_factor=2,  # Espera 2s, 4s, 8s entre tentativas
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["POST"]
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)
    session.mount("https://", adapter)
    return session


# ==============================================================================
# 2. DEFINIÇÃO E VALIDAÇÃO DO ESQUEMA (PYDANTIC)
# ==============================================================================
class CodigoNomeSchema(BaseModel):
    codigo: int | None = None
    nome: str | None = None


class OrgaoJulgadorSchema(BaseModel):
    codigo: int | None = None
    nome: str | None = None
    codigoMunicipioIBGE: int | None = None


class MovimentacaoSchema(BaseModel):
    codigo: int
    nome: str
    dataHora: str
    complementosTabelados: list[dict[str, Any]] | None = Field(default_factory=list)


class ProcessoJurimetriaSchema(BaseModel):
    numeroProcesso: str
    tribunal: str
    grau: str
    dataAjuizamento: str | None = None
    dataHoraUltimaAtualizacao: str | None = None
    nivelSigilo: int = 0
    classe: CodigoNomeSchema
    orgaoJulgador: OrgaoJulgadorSchema
    assuntos: list[CodigoNomeSchema] = Field(default_factory=list)
    movimentos: list[MovimentacaoSchema] = Field(default_factory=list)


# ==============================================================================
# 3. EXTRAÇÃO DE AMOSTRA OTIMIZADA (SEM SORT PESADO)
# ==============================================================================
def extrair_amostra_datajud(
    tamanho_amostra: int = 10,
    codigo_classe: int | None = None,
    grau: str | None = "G1"
) -> list[dict[str, Any]]:
    """
    Consulta a API Pública do DataJud de forma leve, projetando apenas os campos
    necessários e evitando ordenação global que causa timeout no cluster do CNJ.
    """
    must_clauses = []
    if codigo_classe:
        must_clauses.append({"match": {"classe.codigo": codigo_classe}})
    if grau:
        must_clauses.append({"match": {"grau": grau}})

    payload = {
        "size": tamanho_amostra,
        "_source": [
            "numeroProcesso",
            "tribunal",
            "grau",
            "dataAjuizamento",
            "dataHoraUltimaAtualizacao",
            "nivelSigilo",
            "classe",
            "orgaoJulgador",
            "assuntos",
            "movimentos"
        ],
        "query": {
            "bool": {
                "must": must_clauses if must_clauses else [{"match_all": {}}]
            }
        }
    }

    session = criar_sessao_http()
    response = session.post(BASE_URL, headers=HEADERS, json=payload, timeout=(10, 60))
    response.raise_for_status()
    dados = response.json()
    return dados.get("hits", {}).get("hits", [])


def processar_e_validar(hits: list[dict[str, Any]]) -> dict[str, Any]:
    processos_validos = []
    erros_validacao = []

    for hit in hits:
        source = hit.get("_source", {})
        try:
            processo_validado = ProcessoJurimetriaSchema(**source)
            processos_validos.append(processo_validado.model_dump())
        except ValidationError as e:
            erros_validacao.append({
                "numeroProcesso": source.get("numeroProcesso", "DESCONHECIDO"),
                "erros": e.errors()
            })

    return {
        "metadata_extracao": {
            "tribunal": TRIBUNAL_ALIAS,
            "data_extracao": datetime.now().isoformat(),
            "total_recebido": len(hits),
            "total_validado": len(processos_validos),
            "total_erros": len(erros_validacao)
        },
        "processos": processos_validos,
        "erros_esquema": erros_validacao
    }


if __name__ == "__main__":
    print(f"Iniciando extração de amostra em {TRIBUNAL_ALIAS}...")
    # Filtra G1 (1º Grau) para resposta rápida; passe codigo_classe=7 se quiser Procedimento Comum Cível
    hits_brutos = extrair_amostra_datajud(tamanho_amostra=15, grau="G1")
    resultado = processar_e_validar(hits_brutos)

    arquivo_saida = f"amostra_{TRIBUNAL_ALIAS}.json"
    with open(arquivo_saida, "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)

    print(f"Extração concluída. Validados: {resultado['metadata_extracao']['total_validado']}/{resultado['metadata_extracao']['total_recebido']}.")
    print(f"Arquivo salvo em: {arquivo_saida}")
