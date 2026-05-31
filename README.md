# Como Rodar o Backend — Aura Lex

## Pré-requisitos

- Python 3.11+
- Neo4j rodando (AuraDB cloud **ou** Docker local)
- Conta no HuggingFace (opcional, para o modo `huggingface`)

---

## 1. Ambiente Virtual

```powershell
# No diretório do back
cd C:\Users\sampi\Documents\aura-lex-back

# Criar e ativar o venv
python -m venv venv
.\venv\Scripts\Activate

# Instalar dependências
pip install -r requirements.txt
```

---

## 2. Configurar o `.env`

Copie o arquivo de exemplo e preencha:

```powershell
Copy-Item .env.example .env
```

Abra `.env` e preencha:

```ini
# Neo4j — escolha uma das opções abaixo:
NEO4J_URI=neo4j+s://xxxx.databases.neo4j.io   # AuraDB (nuvem)
# NEO4J_URI=bolt://localhost:7687               # Docker local
NEO4J_USER=neo4j
NEO4J_PASS=sua_senha

# Modo de IA — veja opções abaixo
AI_PROVIDER=local
HF_TOKEN=
HF_MODEL=mistralai/Mistral-7B-Instruct-v0.2
LOCAL_MODEL=Qwen/Qwen2.5-0.5B-Instruct
```

---

## 3. Escolher o Modo de IA

### Modo A — `fallback` (mais rápido, sem IA real)

Análise por palavras-chave. Igual ao comportamento atual do front.
Ideal para testar a API sem configurar modelos.

```ini
AI_PROVIDER=fallback
```

### Modo B — `huggingface` (IA via API, sem GPU)

Chama a HuggingFace Inference API. Requer token gratuito.

> Obtenha em: https://huggingface.co/settings/tokens (tipo "Read")

```ini
AI_PROVIDER=huggingface
HF_TOKEN=hf_xxxxxxxxxxxxxxx
HF_MODEL=mistralai/Mistral-7B-Instruct-v0.2
```

> [!NOTE]
> O tempo de resposta varia de 5–20s. Na primeira chamada, o modelo pode estar "dormindo" na HF e demorar mais.

### Modo C — `local` (IA rodando na sua máquina)

Carrega o modelo com `transformers` + `torch`. Este é o modo que integra ao backend o Qwen usado no `modelo.py`; o modelo é baixado automaticamente na primeira vez.

```ini
AI_PROVIDER=local
HF_TOKEN=                 # opcional; use apenas para modelos privados/gated

# Modelos recomendados por hardware:
# Sem GPU (CPU only, lento mas funciona):
LOCAL_MODEL=Qwen/Qwen2.5-0.5B-Instruct

# Com GPU (8GB+ VRAM, rápido):
LOCAL_MODEL=mistralai/Mistral-7B-Instruct-v0.2
```

> [!IMPORTANT]
> O modelo é baixado para `~/.cache/huggingface` na primeira execução. Qwen 0.5B é a opção leve; Mistral-7B ocupa bem mais espaço e RAM/VRAM.

---

## 4. Neo4j com Docker (alternativa ao AuraDB)

Se preferir rodar o Neo4j localmente:

```powershell
docker run -d `
  --name neo4j-auralex `
  -p 7474:7474 -p 7687:7687 `
  -e NEO4J_AUTH=neo4j/password `
  neo4j:5
```

No `.env`:

```ini
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASS=password
```

Painel web em: http://localhost:7474

---

## 5. Popular o banco (seed)

Popula o Neo4j com os 2 casos de mock do frontend. Execute apenas uma vez.

```powershell
python seed.py
```

Saída esperada:

```
🌱 Iniciando seed do Neo4j...
✅ Neo4j conectado em bolt://localhost:7687
  📁 Criando caso: Recurso Ordinário Trabalhista
  ✅ Caso criado com 7 nós e 6 arestas.
  📁 Criando caso: Indenização por Danos Morais
  ✅ Caso criado com 7 nós e 6 arestas.
🎉 Seed concluído!
```

---

## 6. Subir o servidor

```powershell
uvicorn app.main:app --reload --port 8000
```

Saída esperada:

```
✅ Neo4j conectado em bolt://localhost:7687
🤖 Carregando modelo local...   # (apenas se AI_PROVIDER=local)
INFO: Uvicorn running on http://0.0.0.0:8000
```

---

## 7. Testar via Swagger

Abra no navegador: **http://localhost:8000/docs**

Ordem de teste sugerida:

1. `GET /cases` → deve retornar os 2 casos do seed
2. `POST /cases` com body `{"title": "Caso Teste"}` → criar novo caso
3. Pegar o `id` e o `nodes[0].id` retornados
4. `POST /cases/{id}/analyze` com:
   ```json
   {
     "prompt": "Houve subordinação jurídica e habitualidade na relação de trabalho?",
     "parent_node_id": "<id do nó raiz>"
   }
   ```
5. `DELETE /cases/{id}` → remover o caso teste

---

## Endpoints disponíveis

| Método   | URL                   | Descrição             |
| -------- | --------------------- | --------------------- |
| `GET`    | `/health`             | Status da API         |
| `GET`    | `/cases`              | Lista todos os casos  |
| `POST`   | `/cases`              | Cria novo caso        |
| `GET`    | `/cases/{id}`         | Detalha um caso       |
| `DELETE` | `/cases/{id}`         | Remove um caso        |
| `POST`   | `/cases/{id}/analyze` | Analisa prompt com IA |
