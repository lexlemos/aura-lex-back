import json
import random
import re
import time
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from pydantic import BaseModel, ValidationError

# ==============================================================================
# 1. CONFIGURAÇÃO DOS ENDPOINTS DO TJMG (PORTAL DE JURISPRUDÊNCIA)
# ==============================================================================
BASE_URL_TJMG = "https://www5.tjmg.jus.br/jurisprudencia/"

# 2º Grau: Espelho de Acórdãos e Decisões Monocráticas
URL_2G_FORM = urljoin(BASE_URL_TJMG, "formEspelhoAcordao.do")
URL_2G_PESQUISA = urljoin(BASE_URL_TJMG, "pesquisaPalavrasEspelhoAcordao.do")

# 1º Grau: Sentenças
URL_SENTENCAS_FORM = urljoin(BASE_URL_TJMG, "sentenca.do")
URL_SENTENCAS_PESQUISA = urljoin(BASE_URL_TJMG, "pesquisaSentenca.do")

# Turmas Recursais (inclusive PJe)
URL_TR_FORM = urljoin(BASE_URL_TJMG, "decisaoTurmaRecursal.do")
URL_TR_PESQUISA = urljoin(BASE_URL_TJMG, "pesquisaDecisaoTurmaRecursal.do")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
}


# ==============================================================================
# 2. ESQUEMA DE VALIDAÇÃO (PYDANTIC) UNIFICADO PARA JURIMETRIA
# ==============================================================================
class JulgadoTJMGSchema(BaseModel):
    tribunal: str = "TJMG"
    categoria: str  # "2G_ACORDAO", "1G_SENTENCA" ou "TURMA_RECURSAL"
    numeroProcesso: Optional[str] = None
    numeroRegistro: Optional[str] = None
    relatorOuMagistrado: Optional[str] = None
    orgaoJulgadorOuComarca: Optional[str] = None
    dataJulgamento: Optional[str] = None
    dataPublicacao: Optional[str] = None
    ementaOuResumo: Optional[str] = None
    urlInteiroTeor: Optional[str] = None


# ==============================================================================
# 3. PARSERS DE HTML (BEAUTIFULSOUP)
# ==============================================================================
def _limpar_texto(texto: Optional[str]) -> str:
    if not texto:
        return ""
    return re.sub(r"\s+", " ", texto).strip()


def parsear_resultados_tjmg_2g(html: str) -> List[Dict[str, Any]]:
    """
    Extrai metadados e link para inteiro teor da listagem de Acórdãos/Monocráticas (2º Grau).
    """
    soup = BeautifulSoup(html, "html.parser")
    # O portal Struts do TJMG estrutura cada resultado em blocos 'caixa_processo' ou tabelas de espelho
    blocos = soup.select("div.caixa_processo") or soup.select("table.tabela_formulario")
    resultados = []

    for bloco in blocos:
        texto_bloco = bloco.get_text("\n")
        if "Processo:" not in texto_bloco and "Relator" not in texto_bloco and "Ementa:" not in texto_bloco:
            continue

        registro: Dict[str, Any] = {
            "tribunal": "TJMG",
            "categoria": "2G_ACORDAO",
        }

        # Extração via regex resiliente sobre as linhas do bloco
        m_proc = re.search(r"Processo:\s*([0-9.\-/]+)", texto_bloco)
        if m_proc:
            registro["numeroProcesso"] = m_proc.group(1).strip()

        m_rel = re.search(r"Relator\(a\):\s*(.+)", texto_bloco)
        if m_rel:
            registro["relatorOuMagistrado"] = _limpar_texto(m_rel.group(1))

        m_orgao = re.search(r"Órgão Julgador / Câmara:\s*(.+)", texto_bloco)
        if m_orgao:
            registro["orgaoJulgadorOuComarca"] = _limpar_texto(m_orgao.group(1))

        m_julg = re.search(r"Data de Julgamento:\s*(\d{2}/\d{2}/\d{4})", texto_bloco)
        if m_julg:
            registro["dataJulgamento"] = m_julg.group(1)

        m_pub = re.search(r"Data da Publicação da Súmula:\s*(\d{2}/\d{2}/\d{4})", texto_bloco)
        if m_pub:
            registro["dataPublicacao"] = m_pub.group(1)

        # Ementa
        div_ementa = bloco.select_one("div.corpo_ementa") or bloco.select_one("td.corpo")
        if div_ementa:
            registro["ementaOuResumo"] = _limpar_texto(div_ementa.get_text())
        else:
            m_ementa = re.search(r"Ementa:\s*(.+?)(?:Súmula:|Inteiro Teor|$)", texto_bloco, re.DOTALL)
            if m_ementa:
                registro["ementaOuResumo"] = _limpar_texto(m_ementa.group(1))

        # Link para o arquivo/página de Inteiro Teor
        for link in bloco.select("a[href]"):
            href = link.get("href", "")
            texto_link = _limpar_texto(link.get_text()).lower()
            if "inteiroteor" in href.lower() or "inteiro teor" in texto_link or "acordao" in href.lower():
                registro["urlInteiroTeor"] = urljoin(BASE_URL_TJMG, href)
                break

        resultados.append(registro)

    return resultados


def parsear_resultados_sentencas_1g(html: str) -> List[Dict[str, Any]]:
    """
    Extrai metadados das sentenças de 1º Grau (sentenca.do).
    """
    soup = BeautifulSoup(html, "html.parser")
    blocos = soup.select("div.caixa_processo") or soup.select("tr.linha_par, tr.linha_impar")
    resultados = []

    for bloco in blocos:
        texto_bloco = bloco.get_text("\n")
        if not texto_bloco.strip():
            continue

        registro: Dict[str, Any] = {
            "tribunal": "TJMG",
            "categoria": "1G_SENTENCA",
        }

        m_proc = re.search(r"([0-9]{7}-[0-9]{2}\.[0-9]{4}\.[0-9]\.[0-9]{2}\.[0-9]{4}|[0-9.\-/]{15,25})", texto_bloco)
        if m_proc:
            registro["numeroProcesso"] = m_proc.group(1).strip()

        m_comarca = re.search(r"Comarca:\s*(.+)", texto_bloco)
        if m_comarca:
            registro["orgaoJulgadorOuComarca"] = _limpar_texto(m_comarca.group(1))

        m_mag = re.search(r"Magistrado\(a\):\s*(.+)", texto_bloco)
        if m_mag:
            registro["relatorOuMagistrado"] = _limpar_texto(m_mag.group(1))

        m_data = re.search(r"Data:\s*(\d{2}/\d{2}/\d{4})", texto_bloco)
        if m_data:
            registro["dataJulgamento"] = m_data.group(1)

        registro["ementaOuResumo"] = _limpar_texto(texto_bloco)[:1500]

        for link in bloco.select("a[href]"):
            href = link.get("href", "")
            if "sentenca" in href.lower() or "inteiro" in href.lower():
                registro["urlInteiroTeor"] = urljoin(BASE_URL_TJMG, href)
                break

        if registro.get("numeroProcesso") or registro.get("urlInteiroTeor"):
            resultados.append(registro)

    return resultados


# ==============================================================================
# 4. COLETOR COM SESSÃO INICIALIZADA (GET -> POST) E PAGINAÇÃO
# ==============================================================================
def coletar_tjmg_2g(
    palavras: str,
    paginas: int = 2,
    data_julgamento_inicio: str = "",  # DD/MM/AAAA
    data_julgamento_fim: str = "",     # DD/MM/AAAA
    delay_min: float = 2.0,
    delay_max: float = 4.0,
) -> Dict[str, Any]:
    """
    Realiza a pesquisa em lote no 2º Grau do TJMG (Acórdãos e Decisões Monocráticas).
    Inicializa cookies via GET antes de submeter o formulário Struts.
    """
    session = requests.Session()
    session.headers.update(HEADERS)

    # 1. Inicializa sessão e cookies no formulário do TJMG
    resp_init = session.get(URL_2G_FORM, timeout=30)
    resp_init.raise_for_status()
    session.headers.update({"Referer": URL_2G_FORM})

    registros_validos = []
    erros_validacao = []

    print(f"[TJMG 2G] Iniciando pesquisa: '{palavras}'...")

    for pagina in range(1, paginas + 1):
        if pagina > 1:
            pausa = random.uniform(delay_min, delay_max)
            print(f"[TJMG 2G] Aguardando {pausa:.2f}s antes da página {pagina}...")
            time.sleep(pausa)

        params = {
            "palavras": palavras,
            "pesquisarPor": "ementa",  # Pode ser alterado para 'inteiroTeor'
            "orderByData": "2",        # Ordenação por data de julgamento decrescente
            "codigoOrgaoJulgador": "",
            "codigoComarca": "",
            "dataJulgamentoInicial": data_julgamento_inicio,
            "dataJulgamentoFinal": data_julgamento_fim,
            "dataPublicacaoInicial": "",
            "dataPublicacaoFinal": "",
            "linhasPorPagina": "10",
            "paginaNumero": str(pagina),
            "pesquisaPalavras": "Pesquisar",
        }

        resp = session.get(URL_2G_PESQUISA, params=params, timeout=30)
        resp.raise_for_status()

        if pagina == 1 and "caixa_processo" not in resp.text:
            with open("debug_tjmg_resposta.html", "w", encoding="utf-8") as f:
                f.write(resp.text)
            print("[AVISO] Estrutura HTML inesperada. Resposta salva em 'debug_tjmg_resposta.html'.")

        itens_pagina = parsear_resultados_tjmg_2g(resp.text)
        print(f"[TJMG 2G] Página {pagina}: {len(itens_pagina)} registros extraídos.")

        if not itens_pagina:
            break

        for item in itens_pagina:
            try:
                doc = JulgadoTJMGSchema(**item)
                registros_validos.append(doc.model_dump())
            except ValidationError as e:
                erros_validacao.append({"item": item, "erros": e.errors()})

    return {
        "metadata_extracao": {
            "tribunal": "TJMG",
            "sistema": "Portal Jurisprudência TJMG (www5 - 2º Grau)",
            "termo_busca": palavras,
            "data_extracao": datetime.now().isoformat(),
            "total_validos": len(registros_validos),
            "total_erros": len(erros_validacao),
        },
        "registros": registros_validos,
        "erros_esquema": erros_validacao,
    }


def baixar_inteiro_teor_tjmg(
    session: requests.Session, url_inteiro_teor: str, caminho_destino: str
) -> bool:
    """
    Baixa o arquivo/HTML da íntegra do acórdão ou sentença a partir da URL extraída.
    """
    resp = session.get(url_inteiro_teor, timeout=30)
    if resp.status_code == 200 and len(resp.content) > 500:
        with open(caminho_destino, "wb") as f:
            f.write(resp.content)
        return True
    return False


if __name__ == "__main__":
    resultado = coletar_tjmg_2g(
        palavras="dano moral negativação indevida",
        paginas=2,
        data_julgamento_inicio="",
        data_julgamento_fim="",
    )

    arquivo_saida = "amostra_tjmg_2g.json"
    with open(arquivo_saida, "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)

    print(f"Extração finalizada. Arquivo salvo em: {arquivo_saida}")
