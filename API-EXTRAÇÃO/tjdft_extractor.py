import json
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

import requests
from pydantic import BaseModel, Field, ValidationError

# ==============================================================================
# 1. CONFIGURAÇÃO DA API PÚBLICA DO TJDFT (JURISDF)
# ==============================================================================
BASE_URL_TJDFT = "https://jurisdf.tjdft.jus.br/api/v1/pesquisa"

HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (JurimetriaPipeline/1.0)"
}


# ==============================================================================
# 2. DEFINIÇÃO E VALIDAÇÃO DO ESQUEMA (PYDANTIC)
# ==============================================================================
class AcordaoTJDFTSchema(BaseModel):
    uuid: Optional[str] = None
    numeroProcesso: Optional[str] = Field(default=None, alias="processo")
    relator: Optional[str] = Field(default=None, alias="nomeRelator")
    orgaoJulgador: Optional[str] = Field(default=None, alias="descricaoOrgaoJulgador")
    classe: Optional[str] = Field(default=None, alias="descricaoClasseCnj")
    dataJulgamento: Optional[str] = None
    dataPublicacao: Optional[str] = None
    ementa: Optional[str] = None
    decisao: Optional[str] = None
    inteiroTeorHtml: Optional[str] = Field(default=None, alias="inteiroTeor")

    model_config = {
        "populate_by_name": True,
        "extra": "allow"  # Preserva campos adicionais retornados pela API
    }


# ==============================================================================
# 3. FUNÇÃO DE EXTRAÇÃO PAGINADA COM FILTROS
# ==============================================================================
def buscar_jurisprudencia_tjdft(
    query: str,
    pagina: int = 0,
    tamanho: int = 20,
    relator: Optional[str] = None,
    orgao_julgador: Optional[str] = None,
    classe: Optional[str] = None,
    data_julgamento_inicio: Optional[str] = None,  # Formato esperado: YYYY-MM-DD
    data_julgamento_fim: Optional[str] = None      # Formato esperado: YYYY-MM-DD
) -> Dict[str, Any]:
    """
    Realiza requisição POST na API de Jurisprudência do TJDFT (JurisDF).
    """
    payload: Dict[str, Any] = {
        "query": query,
        "pagina": pagina,
        "tamanho": tamanho
    }

    # Montagem dinâmica dos filtros suportados pelo endpoint
    filtros: Dict[str, Any] = {}
    if relator:
        filtros["nomeRelator"] = [relator]
    if orgao_julgador:
        filtros["descricaoOrgaoJulgador"] = [orgao_julgador]
    if classe:
        filtros["descricaoClasseCnj"] = [classe]
    if data_julgamento_inicio or data_julgamento_fim:
        filtros["dataJulgamento"] = {}
        if data_julgamento_inicio:
            filtros["dataJulgamento"]["inicio"] = data_julgamento_inicio
        if data_julgamento_fim:
            filtros["dataJulgamento"]["fim"] = data_julgamento_fim

    if filtros:
        payload["filtros"] = filtros

    response = requests.post(BASE_URL_TJDFT, headers=HEADERS, json=payload, timeout=30)
    response.raise_for_status()
    return response.json()


def extrair_e_validar_lote(
    termo_busca: str,
    paginas: int = 2,
    tamanho_pagina: int = 10,
    **filtros_opcionais
) -> Dict[str, Any]:
    """
    Itera sobre as páginas solicitadas, valida cada registro e consolida o JSON final.
    """
    registros_validos = []
    erros_validacao = []
    total_encontrado_api = 0

    for pag in range(paginas):
        print(f"Consultando TJDFT | Termo: '{termo_busca}' | Página: {pag}...")
        resposta = buscar_jurisprudencia_tjdft(
            query=termo_busca,
            pagina=pag,
            tamanho=tamanho_pagina,
            **filtros_opcionais
        )

        if pag == 0:
            total_encontrado_api = resposta.get("total", resposta.get("totalRegistros", 0))

        registros = resposta.get("registros", resposta.get("hits", []))
        if not registros:
            break

        for item in registros:
            try:
                doc = AcordaoTJDFTSchema(**item)
                registros_validos.append(doc.model_dump())
            except ValidationError as e:
                erros_validacao.append({
                    "uuid": item.get("uuid", "DESCONHECIDO"),
                    "erros": e.errors()
                })

        time.sleep(0.5)  # Boas práticas para evitar rate-limiting

    return {
        "metadata_extracao": {
            "fonte": "TJDFT - JurisDF API v1",
            "endpoint": BASE_URL_TJDFT,
            "termo_busca": termo_busca,
            "filtros_aplicados": filtros_opcionais,
            "data_extracao": datetime.now().isoformat(),
            "total_disponivel_api": total_encontrado_api,
            "total_extraido_valido": len(registros_validos),
            "total_erros_esquema": len(erros_validacao)
        },
        "registros": registros_validos,
        "erros_esquema": erros_validacao
    }


if __name__ == "__main__":
    resultado = extrair_e_validar_lote(
        termo_busca="plano de saude negativa cobertura",
        paginas=2,
        tamanho_pagina=10,
        # Exemplos de filtros opcionais:
        # classe="APELAÇÃO CÍVEL",
        # data_julgamento_inicio="2024-01-01",
        # data_julgamento_fim="2024-12-31"
    )

    arquivo_saida = "amostra_tjdft_jurisdf.json"
    with open(arquivo_saida, "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)

    meta = resultado["metadata_extracao"]
    print(f"Concluído! Extraídos {meta['total_extraido_valido']} registros válidos (Total na base: {meta['total_disponivel_api']}).")
    print(f"Arquivo salvo em: {arquivo_saida}")
