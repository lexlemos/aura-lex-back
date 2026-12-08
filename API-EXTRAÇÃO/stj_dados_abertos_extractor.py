import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from pydantic import BaseModel, Field, ValidationError

# ==============================================================================
# 1. CONFIGURAÇÃO DO PORTAL DE DADOS ABERTOS DO STJ (CKAN API)
# ==============================================================================
# O Portal de Dados Abertos do STJ (dadosabertos.web.stj.jus.br) utiliza plataforma CKAN.
# A API CKAN permite listar todos os conjuntos de dados (datasets) e baixar os arquivos
# JSON/CSV em lote (íntegras de decisões terminativas, espelhos de acórdãos, etc.).
CKAN_BASE_URL = "https://dadosabertos.web.stj.jus.br/api/3/action"

# Slugs principais conhecidos no portal de Dados Abertos do STJ:
DATASETS_STJ = {
    "espelhos_acordaos": "espelhos-de-acordaos",
    "integras_decisoes_terminativas": "integras-de-decisoes-terminativas-e-acordaos-do-diario-da-justica"
}

HEADERS = {
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (JurimetriaSTJLoader/1.0)"
}


# ==============================================================================
# 2. DEFINIÇÃO E VALIDAÇÃO DO ESQUEMA DOS DADOS ABERTOS DO STJ (PYDANTIC)
# ==============================================================================
class DecisaoSTJSchema(BaseModel):
    id: Optional[str] = None
    numeroProcesso: Optional[str] = Field(default=None, alias="processo")
    numeroRegistro: Optional[str] = None
    siglaClasse: Optional[str] = None
    descricaoClasse: Optional[str] = None
    nomeOrgaoJulgador: Optional[str] = None
    ministroRelator: Optional[str] = None
    dataDecisao: Optional[str] = None
    dataPublicacao: Optional[str] = None
    ementa: Optional[str] = None
    decisao: Optional[str] = None
    inteiroTeor: Optional[str] = None
    tipoDocumento: Optional[str] = None

    model_config = {
        "populate_by_name": True,
        "extra": "allow"  # Mantém metadados específicos de cada pacote anual/mensal
    }


# ==============================================================================
# 3. DESCOBERTA VIA CKAN API E DOWNLOAD EM LOTE
# ==============================================================================
def listar_datasets_disponiveis() -> List[str]:
    """
    Consulta o catálogo CKAN do STJ para listar todos os pacotes de dados abertos.
    """
    url = f"{CKAN_BASE_URL}/package_list"
    resp = requests.get(url, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    return resp.json().get("result", [])


def obter_recursos_dataset(dataset_id: str) -> Dict[str, Any]:
    """
    Obtém os metadados e URLs de download direto (JSON/CSV/ZIP) de um dataset do STJ.
    """
    url = f"{CKAN_BASE_URL}/package_show"
    resp = requests.get(url, headers=HEADERS, params={"id": dataset_id}, timeout=30)
    resp.raise_for_status()
    return resp.json().get("result", {})


def baixar_recurso_lote(url_recurso: str, pasta_destino: str = "dados_abertos_stj") -> Path:
    """
    Faz o download em streaming de um arquivo de lote (JSON/CSV) do STJ.
    """
    Path(pasta_destino).mkdir(parents=True, exist_ok=True)
    nome_arquivo = url_recurso.split("/")[-1] or f"stj_lote_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    caminho_arquivo = Path(pasta_destino) / nome_arquivo

    print(f"Baixando recurso em lote: {url_recurso}...")
    with requests.get(url_recurso, headers=HEADERS, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(caminho_arquivo, "wb") as f:
            for chunk in r.iter_content(chunk_size=8192):
                f.write(chunk)

    print(f"Download concluído: {caminho_arquivo}")
    return caminho_arquivo


# ==============================================================================
# 4. VALIDAÇÃO DE ESQUEMA DO LOTE JSON BAIXADO
# ==============================================================================
def validar_lote_json_stj(caminho_json: Path, limite_amostra: Optional[int] = 100) -> Dict[str, Any]:
    """
    Lê um arquivo JSON baixado do portal do STJ, valida os registros contra DecisaoSTJSchema
    e gera relatório de conformidade estrutural.
    """
    with open(caminho_json, "r", encoding="utf-8") as f:
        conteudo = json.load(f)

    # Os arquivos JSON do STJ costumam vir como lista de objetos ou dicionário com chave raiz
    if isinstance(conteudo, list):
        registros = conteudo
    elif isinstance(conteudo, dict):
        registros = next((v for v in conteudo.values() if isinstance(v, list)), [])
    else:
        registros = []

    amostra = registros[:limite_amostra] if limite_amostra else registros
    validos = []
    erros = []

    for idx, item in enumerate(amostra):
        try:
            doc = DecisaoSTJSchema(**item)
            validos.append(doc.model_dump())
        except ValidationError as e:
            erros.append({"indice": idx, "erros": e.errors()})

    return {
        "metadata_validacao": {
            "fonte": "STJ - Portal de Dados Abertos (CKAN)",
            "arquivo_origem": str(caminho_json),
            "data_processamento": datetime.now().isoformat(),
            "total_registros_arquivo": len(registros),
            "total_avaliado": len(amostra),
            "total_validos": len(validos),
            "total_erros": len(erros)
        },
        "amostra_validada": validos,
        "erros_esquema": erros
    }


if __name__ == "__main__":
    print("1. Listando pacotes disponíveis no Portal de Dados Abertos do STJ...")
    try:
        pacotes = listar_datasets_disponiveis()
        print(f"Pacotes encontrados ({len(pacotes)}): {pacotes}")

        # Seleciona o primeiro pacote relevante disponível (priorizando espelhos ou íntegras)
        dataset_alvo = next(
            (p for p in pacotes if "acordao" in p or "decisoes" in p),
            pacotes[0] if pacotes else None
        )

        if dataset_alvo:
            print(f"\n2. Consultando recursos do dataset: '{dataset_alvo}'...")
            info_dataset = obter_recursos_dataset(dataset_alvo)
            recursos = info_dataset.get("resources", [])

            # Filtra recursos em formato JSON
            recursos_json = [r for r in recursos if str(r.get("format", "")).upper() == "JSON"]
            print(f"Total de arquivos JSON disponíveis neste dataset: {len(recursos_json)}")

            if recursos_json:
                # Baixa o recurso JSON mais recente da lista como exemplo
                ultimo_recurso = recursos_json[-1]
                url_download = ultimo_recurso.get("url")
                arquivo_baixado = baixar_recurso_lote(url_download)

                print("\n3. Validando estrutura do lote JSON baixado...")
                relatorio = validar_lote_json_stj(arquivo_baixado, limite_amostra=50)
                arquivo_validado = "amostra_validada_stj.json"
                with open(arquivo_validado, "w", encoding="utf-8") as f:
                    json.dump(relatorio, f, ensure_ascii=False, indent=2)

                meta = relatorio["metadata_validacao"]
                print(f"Validação concluída: {meta['total_validos']}/{meta['total_avaliado']} registros válidos.")
                print(f"Amostra validada salva em: {arquivo_validado}")
    except requests.RequestException as e:
        print(f"Erro ao conectar à API CKAN do STJ: {e}")
