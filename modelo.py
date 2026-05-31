# Tem que abrir o terminal e instalar as bibliotecas necessárias antes de rodar o código:
# pip install accelerate

import os
import re
import json
import torch
import webbrowser
from neo4j import GraphDatabase
from transformers import AutoModelForCausalLM, AutoTokenizer
from pyvis.network import Network

# Fase 1 - Configuração Inicial do Grafo 

# Aqui precisei trocar O prefixo para 'neo4j+ssc' pois a rede local não ta tão bem configurada como o Kaggle e evita falhas de verificação de certificado SSL no ambiente local
URI = "neo4j+ssc://0efb59c5.databases.neo4j.io"
AUTH = ("neo4j", "8-v79WmeZOM3yzI5cGeNy7PmoAGsi8ezgu9ubNjlZUs")
driver = GraphDatabase.driver(URI, auth=AUTH)

# Fase 2 - Carga e Estruturação do Grafo de Decisão Jurídica 

def criar_grafo_juridico(tx):
    query = """
    MERGE (l:Lei {nome: "Lei Geral de Proteção de Dados (Lei nº 13.709/2018)", url: "https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/L13709compilado.htm"})
    
    MERGE (a14:Artigo {id: "Art. 14", texto: "O tratamento de dados pessoais de crianças e adolescentes deverá ser realizado em seu melhor interesse, com consentimento específico de pelo menos um dos pais."})
    MERGE (l)-[:CONTEM]->(a14)
    
    MERGE (a33:Artigo {id: "Art. 33", texto: "A transferência internacional de dados pessoais somente é permitida para países que proporcionem grau de proteção de dados pessoais adequado ou quando o controlador oferecer garantias."})
    MERGE (l)-[:CONTEM]->(a33)
    
    MERGE (c1:Conceito {nome: "crianças"})
    MERGE (c2:Conceito {nome: "adolescentes"})
    MERGE (c3:Conceito {nome: "transferencia"})
    MERGE (c4:Conceito {nome: "internacional"})
    
    MERGE (a14)-[:TRATA_DE]->(c1)
    MERGE (a14)-[:TRATA_DE]->(c2)
    MERGE (a33)-[:TRATA_DE]->(c3)
    MERGE (a33)-[:TRATA_DE]->(c4)
    """
    tx.run(query)

print("\n1. Alimentando o banco de dados Neo4j...")
with driver.session() as session:
    session.execute_write(criar_grafo_juridico)

# --- 3. Carregando o Modelo Otimizado Qwen 2.5 (0.5B) ---
print("\n2. Carregando modelo Qwen 2.5 (0.5B)...")
MODEL_ID = "Qwen/Qwen2.5-0.5B-Instruct"

tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
device_map = "auto" if torch.cuda.is_available() else "cpu"

model = AutoModelForCausalLM.from_pretrained(
    MODEL_ID,
    dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
    device_map=device_map,
)
print("Modelo carregado com sucesso.")

# Fase 4 - Função de Geração de Resposta Otimizada para Riscos e Conformidade (Compliance)

def gerar_resposta(prompt, max_new_tokens=600):
    messages = [
        {
            "role": "system",
            "content": "Você é um advogado especialista em Direito Digital, LGPD e Gestão de Riscos Jurídicos. Sua função é responder a dúvidas e mapear riscos com base estritamente no contexto fornecido, de forma direta, formal e profissional.",
        },
        {"role": "user", "content": prompt},
    ]

    texto_formatado = tokenizer.apply_chat_template(
        messages, tokenize=False, add_generation_prompt=True
    )
    inputs = tokenizer(texto_formatado, return_tensors="pt").to(model.device)

    with torch.no_grad():
        outputs = model.generate(
            **inputs,
            max_new_tokens=max_new_tokens,
            temperature=0.2,
            do_sample=True,
            pad_token_id=tokenizer.eos_token_id,
        )

    return tokenizer.decode(
        outputs[0][inputs["input_ids"].shape[-1] :], skip_special_tokens=True
    )

# Fase 5 - Funções de Busca no Grafo para Contexto e Visualização

def buscar_contexto_no_grafo(tx, palavras_chave):
    query = """
    MATCH (c:Conceito)
    WHERE c.nome IN $palavras
    MATCH (a:Artigo)-[:TRATA_DE]->(c)
    MATCH (l:Lei)-[:CONTEM]->(a)
    RETURN DISTINCT l.nome AS lei, l.url AS url, a.id AS artigo, a.texto AS texto
    """
    resultado = tx.run(query, palavras=palavras_chave)
    return [record for record in resultado]

def buscar_caminho_visual(tx, palavras_chave):
    query = """
    MATCH (c:Conceito)
    WHERE c.nome IN $palavras
    MATCH (a:Artigo)-[:TRATA_DE]->(c)
    MATCH (l:Lei)-[:CONTEM]->(a)
    RETURN l.nome AS lei, a.id AS artigo, c.nome AS conceito
    """
    resultado = tx.run(query, palavras=palavras_chave)
    return [record for record in resultado]

# Fase 6 - Processamento da Consulta


# É AAAAAAAAAAAQUI QUE A GENTE FAZ A PERGUNTAAAAAAA!

pergunta = "O que a lei diz sobre o tratamento de dados de crianças e adolescentes? Sobre transferencia internacional, o que fazer?"

print("\n3. Processando a pergunta e extraindo termos para o Grafo...")
termos_pergunta = re.findall(r"\b\w+\b", pergunta.lower())

with driver.session() as session:
    resultado_grafo = session.execute_read(buscar_contexto_no_grafo, termos_pergunta)
    caminhos = session.execute_read(buscar_caminho_visual, termos_pergunta)

if len(resultado_grafo) > 0:
    contextos_formatados = []
    for registro in resultado_grafo:
        bloco = f"Fonte: {registro['lei']} ({registro['artigo']})\nURL Origem: {registro['url']}\nTexto Legal:\n{registro['texto']}"
        contextos_formatados.append(bloco)

    contexto_agrupado = "\n\n---\n\n".join(contextos_formatados)

    # Prompt reestruturado focado no mapeamento e análise de conformidade
    prompt_final = f"""
Com base nos trechos da lei abaixo, analise a situação descrita na pergunta do usuário.

Você deve estruturar sua resposta OBRIGATORIAMENTE nestes 3 tópicos:
1. Resposta Direta: Responda à dúvida do usuário com base na lei fornecida.
2. Análise de Riscos: Identifique os riscos legais ou de conformidade (compliance) inerentes a essa situação caso a lei não seja devidamente cumprida.
3. Referências: Liste a "Fonte" e a "URL Origem" exatamente como descritas no contexto.

Regras Estritas:
- Baseie-se APENAS no contexto fornecido. Não invente sanções ou artigos fora do texto.
- Responda em Português do Brasil de forma corporativa e analítica.

Contexto Recuperado do Banco de Dados:
{contexto_agrupado}

Situação/Pergunta do Usuário para Análise:
{pergunta}
"""

    print("\n4. Enviando contexto estruturado para a IA...")
    resposta_ia = gerar_resposta(prompt_final)


    print("RESPOSTA FINAL DO  BANCO VETORIAL (NEO4J) + QWEN 2.5 (IA)")

    print(resposta_ia)

    # Incluindo bloco de referências formatado no final da resposta
    print("\n**Referências**")
    for registro in resultado_grafo:
        print(f"* Fonte: {registro['lei']} ({registro['artigo']}) - {registro['url']}")

    # Fase 7 -GERAÇÃO DA INTERFACE VISUAL DO GRAFO (PYVIS)

    print("\n5. Gerando visualização interativa do Grafo de Decisão...")

    net = Network(
        height="100vh", 
        width="100%",
        heading="Mapa de Decisao Juridica",
        directed=True
    )
    net.toggle_physics(True)

    for cam in caminhos:
        lei_nome = cam["lei"]
        artigo_id = cam["artigo"]
        conceito_nome = cam["conceito"]

        net.add_node(lei_nome, label="LGPD (Lei 13.709)", title=lei_nome, color="#2b5c8f", shape="ellipse")
        net.add_node(artigo_id, label=artigo_id, title=f"Nó de Decisão: {artigo_id}", color="#2ecc71", shape="database")
        net.add_node(conceito_nome, label=f"Termo: {conceito_nome}", title="Conceito", color="#e67e22", shape="box")

        net.add_edge(lei_nome, artigo_id, title="CONTÉM")
        net.add_edge(artigo_id, conceito_nome, title="TRATA DE")

    arquivo_html = "grafo_decisao.html"
    net.save_graph(arquivo_html)

    # Header tava printando 2x, tratamento via Regex para remover a duplicação de cabeçalhos nativa do Pyvis

    with open(arquivo_html, "r", encoding="utf-8") as f:
        html = f.read()
    
    html = re.sub(r'<center>.+?<h1>.+?</h1>.+?</center>', '', html, count=1, flags=re.DOTALL)
    
    with open(arquivo_html, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"\n[MAPA GERADO] Abrindo {arquivo_html} no navegador...")
    webbrowser.open(f"file://{os.path.abspath(arquivo_html)}")

    # Fase 8 - GERAÇÃO DO JSON DE SAÍDA DO GRAFO (ESTRUTURA DE ÁRVORE)

    def gerar_lista_arvore_por_indices(caminhos_grafo):
        lista_elementos = []
        nos_adicionados = set()

        if caminhos_grafo:
            nome_lei = caminhos_grafo[0]["lei"]
            lista_elementos.append(
                {
                    "id": nome_lei,
                    "label": "LGPD (Lei 13.709)",
                    "tipo": "Lei",
                    "pai": None,
                }
            )
            nos_adicionados.add(nome_lei)

        for cam in caminhos_grafo:
            lei_nome = cam["lei"]
            artigo_id = cam["artigo"]
            conceito_nome = cam["conceito"]

            if artigo_id not in nos_adicionados:
                lista_elementos.append(
                    {
                        "id": artigo_id,
                        "label": artigo_id,
                        "tipo": "Artigo",
                        "pai": lei_nome,
                    }
                )
                nos_adicionados.add(artigo_id)

            if conceito_nome not in nos_adicionados:
                lista_elementos.append(
                    {
                        "id": conceito_nome,
                        "label": f"Termo: {conceito_nome}",
                        "tipo": "Conceito",
                        "pai": artigo_id,
                    }
                )
                nos_adicionados.add(conceito_nome)

        return lista_elementos

    lista_json = gerar_lista_arvore_por_indices(caminhos)
    
    print("SAÍDA JSON DO GRAFO (ESTRUTURA DE ÁRVORE)")
    print(json.dumps(lista_json, indent=4, ensure_ascii=False))

else:
    print("Erro: Nenhum conceito correspondente foi encontrado no grafo de decisão.")

driver.close()