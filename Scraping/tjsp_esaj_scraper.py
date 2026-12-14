import json
import re
import time
import random
from datetime import datetime
from typing import Any, Dict, List, Optional

import requests
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field, ValidationError

# ==============================================================================
# 1. CONFIGURAÇÃO DOS ENDPOINTS DO e-SAJ (TJSP)
# ==============================================================================
# 1º Grau: Consulta de Julgados de 1º Grau (CJPG)
URL_CJPG_PESQUISA = "https://esaj.tjsp.jus.br/cjpg/pesquisar.do"
URL_CJPG_TROCA_PAGINA = "https://esaj.tjsp.jus.br/cjpg/trocarDePagina.do"

# 2º Grau: Consulta de Jurisprudência de 2º Grau (CJSG)
URL_CJSG_PESQUISA = "https://esaj.tjsp.jus.br/cjsg/resultadoCompleta.do"
URL_CJSG_TROCA_PAGINA = "https://esaj.tjsp.jus.br/cjsg/trocaDePagina.do"

# Endpoint comum para download da íntegra em PDF/HTML (quando disponível via cdAcordao / cdDocumento)
URL_INTEIRO_TEOR_2G = "https://esaj.tjsp.jus.br/cjsg/getArquivo.do"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
}


# ==============================================================================
# 2. ESQUEMA DE VALIDAÇÃO (PYDANTIC) PARA PESQUISA JURIMÉTRICA
# ==============================================================================
class JulgadoTJSPSchema(BaseModel):
    sistema: str = "e-SAJ"
    instancia: str  # "1G" ou "2G"
    numeroProcesso: Optional[str] = None
    codigoDocumento: Optional[str] = None  # cdAcordao ou cdDocumento para baixar PDF
    classe: Optional[str] = None
    assunto: Optional[str] = None
    relatorOuMagistrado: Optional[str] = None
    orgaoJulgadorOuVara: Optional[str] = None
    comarca: Optional[str] = None
    dataJulgamento: Optional[str] = None
    dataDisponibilizacao: Optional[str] = None
    ementaOuResumo: Optional[str] = None
    urlInteiroTeor: Optional[str] = None


# ==============================================================================
# 3. PARSERS DE HTML (BEAUTIFULSOUP)
# ==============================================================================
def _limpar_texto(texto: Optional[str]) -> str:
    if not texto:
        return ""
    return re.sub(r"\s+", " ", texto).strip()


def parsear_resultados_cjsg_2g(html: str) -> List[Dict[str, Any]]:
    """
    Extrai os metadados estruturados da listagem HTML do CJSG (2º Grau).
    """
    soup = BeautifulSoup(html, "html.parser")
    blocos = soup.select("tr.fundocinza1")
    resultados = []

    for bloco in blocos:
        registro: Dict[str, Any] = {
            "sistema": "e-SAJ",
            "instancia": "2G",
        }

        # Número do processo e código do acórdão (usado para baixar o PDF da íntegra)
        link_proc = bloco.select_one("a.esajLinkLogin.downloadEmenta")
        if link_proc:
            registro["numeroProcesso"] = _limpar_texto(link_proc.get_text())
            cd_acordao = link_proc.get("cdacordao")
            cd_foro = link_proc.get("cdforo", "0")
            if cd_acordao:
                registro["codigoDocumento"] = cd_acordao
                registro["urlInteiroTeor"] = (
                    f"{URL_INTEIRO_TEOR_2G}?cdAcordao={cd_acordao}&cdForo={cd_foro}"
                )

        # Metadados tabulados (Classe/Assunto, Relator, Órgão Julgador, Data)
        linhas_meta = bloco.select("tr.ementaClass2")
        for tr in linhas_meta:
            texto_linha = _limpar_texto(tr.get_text())
            if texto_linha.startswith("Classe/Assunto:"):
                partes = texto_linha.replace("Classe/Assunto:", "").split("/")
                registro["classe"] = partes[0].strip() if len(partes) > 0 else None
                registro["assunto"] = partes[1].strip() if len(partes) > 1 else None
            elif texto_linha.startswith("Relator(a):"):
                registro["relatorOuMagistrado"] = texto_linha.replace("Relator(a):", "").strip()
            elif texto_linha.startswith("Comarca:"):
                registro["comarca"] = texto_linha.replace("Comarca:", "").strip()
            elif texto_linha.startswith("Órgão julgador:"):
                registro["orgaoJulgadorOuVara"] = texto_linha.replace("Órgão julgador:", "").strip()
            elif texto_linha.startswith("Data do julgamento:"):
                registro["dataJulgamento"] = texto_linha.replace("Data do julgamento:", "").strip()
            elif texto_linha.startswith("Data de publicação:"):
                registro["dataDisponibilizacao"] = texto_linha.replace("Data de publicação:", "").strip()
            elif texto_linha.startswith("Ementa:"):
                # O texto completo da ementa costuma estar no div oculto/expandido
                div_ementa = tr.select_one("div[align='justify']")
                registro["ementaOuResumo"] = _limpar_texto(
                    div_ementa.get_text() if div_ementa else texto_linha.replace("Ementa:", "")
                )

        resultados.append(registro)

    return resultados


def parsear_resultados_cjpg_1g(html: str) -> List[Dict[str, Any]]:
    """
    Extrai os metadados estruturados da listagem HTML do CJPG (1º Grau - Sentenças).
    """
    soup = BeautifulSoup(html, "html.parser")
    blocos = soup.select("tr.fundocinza1")
    resultados = []

    for bloco in blocos:
        registro: Dict[str, Any] = {
            "sistema": "e-SAJ",
            "instancia": "1G",
        }

        link_doc = bloco.select_one("a[name^='conteudo']") or bloco.select_one("span.fonteNegrito")
        if link_doc:
            registro["numeroProcesso"] = _limpar_texto(link_doc.get_text())

        for tr in bloco.select("tr.fonte"):
            texto = _limpar_texto(tr.get_text())
            if texto.startswith("Classe:"):
                registro["classe"] = texto.replace("Classe:", "").strip()
            elif texto.startswith("Assunto:"):
                registro["assunto"] = texto.replace("Assunto:", "").strip()
            elif texto.startswith("Magistrado:"):
                registro["relatorOuMagistrado"] = texto.replace("Magistrado:", "").strip()
            elif texto.startswith("Comarca:"):
                registro["comarca"] = texto.replace("Comarca:", "").strip()
            elif texto.startswith("Foro:"):
                registro["comarca"] = f"{registro.get('comarca', '')} - {texto.replace('Foro:', '').strip()}".strip(" -")
            elif texto.startswith("Vara:"):
                registro["orgaoJulgadorOuVara"] = texto.replace("Vara:", "").strip()
            elif texto.startswith("Data de Disponibilização:"):
                registro["dataDisponibilizacao"] = texto.replace("Data de Disponibilização:", "").strip()

        # Texto da sentença exibido no resumo expandido
        div_texto = bloco.select_one("div[id^='textAreaDados']") or bloco.select_one("div[align='justify']")
        if div_texto:
            registro["ementaOuResumo"] = _limpar_texto(div_texto.get_text())

        resultados.append(registro)

    return resultados


# ==============================================================================
# 4. COLETORES COM CONTROLE DE SESSÃO E RATE-LIMITING
# ==============================================================================
URL_CJSG_FORMULARIO = "https://esaj.tjsp.jus.br/cjsg/consultaCompleta.do"

def coletar_tjsp_2g_esaj(
    termo_livre: str,
    paginas: int = 2,
    data_julgamento_inicio: str = "",  # DD/MM/AAAA
    data_julgamento_fim: str = "",     # DD/MM/AAAA
    delay_min: float = 2.0,
    delay_max: float = 4.5,
) -> Dict[str, Any]:
    session = requests.Session()
    session.headers.update(HEADERS)

    # 1. PASSO OBRIGATÓRIO: GET na tela inicial para gerar JSESSIONID válido
    resp_init = session.get(URL_CJSG_FORMULARIO, timeout=30)
    resp_init.raise_for_status()

    # Atualiza o Referer para simular o envio real do formulário no navegador
    session.headers.update({"Referer": URL_CJSG_FORMULARIO})

    payload_inicial = {
        "conversationId": "",
        "dados.buscaInteiroTeor": termo_livre,
        "dados.pesquisarComSinonimos": ["S", "S"],
        "dados.buscaEmenta": "",
        "dados.nuProcOrigem": "",
        "dados.nuRegistro": "",
        "agenteSelectedEntitiesList": "",
        "contadoragente": "0",
        "contadorMaioragente": "0",
        "codigoCr": "",
        "codigoTr": "",
        "nmAgente": "",
        "juizProlatorSelectedEntitiesList": "",
        "contadorjuizProlator": "0",
        "contadorMaiorjuizProlator": "0",
        "codigoJuizCr": "",
        "codigoJuizTr": "",
        "nmJuiz": "",
        "classesTreeSelection.values": "",
        "classesTreeSelection.text": "",
        "assuntosTreeSelection.values": "",
        "assuntosTreeSelection.text": "",
        "comarcaSelectedEntitiesList": "",
        "contadorcomarca": "0",
        "contadorMaiorcomarca": "0",
        "cdComarca": "",
        "nmComarca": "",
        "secoesTreeSelection.values": "",
        "secoesTreeSelection.text": "",
        "dados.dtJulgamentoInicio": data_julgamento_inicio,
        "dados.dtJulgamentoFim": data_julgamento_fim,
        "dados.dtRegistroInicio": "",
        "dados.dtRegistroFim": "",
        "dados.origensSelecionadas": "T",
        "tipoDecisaoSelecionados": "A",
        "dados.ordenarPor": "dtPublicacao",
    }

    registros_validos = []
    erros_validacao = []

    print(f"[TJSP e-SAJ 2G] Iniciando pesquisa: '{termo_livre}'...")
    resp = session.post(URL_CJSG_PESQUISA, data=payload_inicial, timeout=30)
    resp.raise_for_status()

    # Diagnóstico rápido caso o servidor retorne tela vazia ou aviso de validação
    if "tr class=\"fundocinza1\"" not in resp.text and "fundocinza1" not in resp.text:
        with open("debug_tjsp_resposta.html", "w", encoding="utf-8") as f:
            f.write(resp.text)
        print("[AVISO] Nenhum bloco de resultado encontrado. HTML salvo em 'debug_tjsp_resposta.html' para inspeção.")

    for pagina in range(1, paginas + 1):
        if pagina > 1:
            pausa = random.uniform(delay_min, delay_max)
            print(f"[TJSP e-SAJ 2G] Aguardando {pausa:.2f}s antes da página {pagina}...")
            time.sleep(pausa)
            resp = session.get(
                URL_CJSG_TROCA_PAGINA,
                params={"tipoDeDecisao": "A", "pagina": pagina, "conversationId": ""},
                timeout=30,
            )
            resp.raise_for_status()

        itens_pagina = parsear_resultados_cjsg_2g(resp.text)
        print(f"[TJSP e-SAJ 2G] Página {pagina}: {len(itens_pagina)} registros extraídos.")

        if not itens_pagina:
            break

        for item in itens_pagina:
            try:
                doc = JulgadoTJSPSchema(**item)
                registros_validos.append(doc.model_dump())
            except ValidationError as e:
                erros_validacao.append({"item": item, "erros": e.errors()})

    return {
        "metadata_extracao": {
            "tribunal": "TJSP",
            "sistema": "e-SAJ (CJSG 2º Grau)",
            "termo_busca": termo_livre,
            "data_extracao": datetime.now().isoformat(),
            "total_validos": len(registros_validos),
            "total_erros": len(erros_validacao),
        },
        "registros": registros_validos,
        "erros_esquema": erros_validacao,
    }


def baixar_pdf_acordao_2g(
    session: requests.Session, url_inteiro_teor: str, caminho_destino: str
) -> bool:
    """
    Faz o download do PDF da íntegra do acórdão utilizando a sessão autenticada/ativa.
    Nota: O e-SAJ pode acionar reCAPTCHA caso haja requisições em rajada para PDFs.
    """
    resp = session.get(url_inteiro_teor, timeout=30)
    if resp.status_code == 200 and "application/pdf" in resp.headers.get("Content-Type", ""):
        with open(caminho_destino, "wb") as f:
            f.write(resp.content)
        return True
    return False


if __name__ == "__main__":
    resultado = coletar_tjsp_2g_esaj(
        termo_livre="dano moral negativacao indevida",
        paginas=2,
        data_julgamento_inicio="01/01/2025",
        data_julgamento_fim="31/12/2025",
    )

    arquivo_saida = "amostra_tjsp_esaj_2g.json"
    with open(arquivo_saida, "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)

    print(f"Extração finalizada. Arquivo salvo em: {arquivo_saida}")