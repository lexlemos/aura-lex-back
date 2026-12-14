"""
Pipeline de IA para análise jurídica — Aura Lex.

Modos de operação (controlados pela variável AI_PROVIDER no .env):

  huggingface  → HuggingFace Inference API (serverless, sem GPU, requer HF_TOKEN)
  local        → transformers + torch rodando localmente (requer GPU ou RAM suficiente)
  fallback     → análise por palavras-chave, zero dependência de IA

O modo é lido no startup e o modelo local (se aplicável) é carregado uma vez
na memória pelo lifespan do FastAPI via initialize_local_model().
"""

import os
import re
import json
import uuid
import httpx
from dotenv import load_dotenv
from app.schemas import DecisionNode, ReferenceItem

load_dotenv()

# ---------------------------------------------------------------------------
# Configuração via .env
# ---------------------------------------------------------------------------

AI_PROVIDER = os.getenv("AI_PROVIDER", "fallback").lower()   # huggingface | local | fallback
HF_TOKEN    = os.getenv("HF_TOKEN", "")
HF_MODEL    = os.getenv("HF_MODEL", "mistralai/Mistral-7B-Instruct-v0.2")
LOCAL_MODEL = os.getenv("LOCAL_MODEL", "TinyLlama/TinyLlama-1.1B-Chat-v1.0")

HF_API_URL = f"https://api-inference.huggingface.co/models/{HF_MODEL}"

# Pipeline local (carregado pelo lifespan se AI_PROVIDER=local)
_local_pipeline = None

# ---------------------------------------------------------------------------
# Prompt de sistema (compartilhado entre os modos)
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = (
    "Você é um assistente jurídico brasileiro. "
    "Dado um texto jurídico, retorne SOMENTE um objeto JSON válido "
    "(sem markdown, sem explicações) com esta estrutura:\n"
    '{"type":"decision"|"result","title":"<máx 30 chars>","description":"<2-4 frases>","references":[{"type":"law"|"jurisprudence"|"doctrine","title":"ex: Art. 927, CC","url":"<opcional>"}]}\n'
    "type=result se indica sentença/extinção/procedência/improcedência final. "
    "type=decision se indica questão a decidir. "
    "references deve ter 1 a 3 itens. Retorne APENAS o JSON."
)

# ---------------------------------------------------------------------------
# Inicialização do modelo local (chamada pelo lifespan do FastAPI)
# ---------------------------------------------------------------------------

def initialize_local_model():
    """
    Carrega o modelo local em memória.
    Deve ser chamado no lifespan do FastAPI quando AI_PROVIDER=local.
    """
    global _local_pipeline
    if AI_PROVIDER != "local":
        return

    try:
        from transformers import pipeline as hf_pipeline
        import torch

        device = 0 if torch.cuda.is_available() else -1
        device_name = f"GPU (cuda:{device})" if device >= 0 else "CPU"
        print(f"🤖 Carregando modelo local '{LOCAL_MODEL}' em {device_name}...")

        _local_pipeline = hf_pipeline(
            "text-generation",
            model=LOCAL_MODEL,
            device=device,
            torch_dtype=torch.float16 if device >= 0 else torch.float32,
            token=HF_TOKEN or None,
        )
        print(f"✅ Modelo local '{LOCAL_MODEL}' carregado.")
    except Exception as e:
        print(f"❌ Falha ao carregar modelo local: {e}")
        print("   Usando modo fallback por palavras-chave.")
        _local_pipeline = None


# ---------------------------------------------------------------------------
# Função principal — ponto de entrada público
# ---------------------------------------------------------------------------

async def analyze_legal_prompt(prompt: str) -> DecisionNode:
    """
    Analisa um prompt jurídico e retorna um DecisionNode estruturado.
    O modo de operação é determinado por AI_PROVIDER no .env.
    """
    node_id = f"node-ai-{uuid.uuid4().hex[:12]}"

    if AI_PROVIDER == "huggingface":
        return await _analyze_via_hf_api(node_id, prompt)

    if AI_PROVIDER == "local":
        return _analyze_via_local_model(node_id, prompt)

    # AI_PROVIDER=fallback (ou qualquer valor desconhecido)
    return _fallback_analyze(node_id, prompt)


# ---------------------------------------------------------------------------
# Modo 1: HuggingFace Inference API
# ---------------------------------------------------------------------------

async def _analyze_via_hf_api(node_id: str, prompt: str) -> DecisionNode:
    if not HF_TOKEN:
        print("⚠️  HF_TOKEN não configurado. Usando fallback.")
        return _fallback_analyze(node_id, prompt)

    full_prompt = f"<s>[INST] {SYSTEM_PROMPT}\n\nTexto jurídico: {prompt} [/INST]"
    payload = {
        "inputs": full_prompt,
        "parameters": {
            "max_new_tokens": 512,
            "temperature": 0.2,
            "return_full_text": False,
        },
    }
    headers = {"Authorization": f"Bearer {HF_TOKEN}"}

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(HF_API_URL, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()

        if isinstance(data, list) and data:
            raw_text = data[0].get("generated_text", "")
        elif isinstance(data, dict):
            raw_text = data.get("generated_text", "")
        else:
            raw_text = ""

        parsed = _extract_json(raw_text)
        if parsed:
            return _build_node(node_id, parsed)

        print("⚠️  HF API não retornou JSON válido. Usando fallback.")
    except Exception as e:
        print(f"⚠️  HF API falhou ({e}). Usando fallback.")

    return _fallback_analyze(node_id, prompt)


# ---------------------------------------------------------------------------
# Modo 2: Inferência local com transformers
# ---------------------------------------------------------------------------

def _analyze_via_local_model(node_id: str, prompt: str) -> DecisionNode:
    if _local_pipeline is None:
        print("⚠️  Modelo local não disponível. Usando fallback.")
        return _fallback_analyze(node_id, prompt)

    # TinyLlama usa o formato ChatML
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user",   "content": f"Texto jurídico: {prompt}"},
    ]

    try:
        # Tentar usar apply_chat_template se disponível
        tokenizer = _local_pipeline.tokenizer
        if hasattr(tokenizer, "apply_chat_template"):
            formatted = tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
        else:
            formatted = (
                f"<s>[INST] {SYSTEM_PROMPT}\n\nTexto jurídico: {prompt} [/INST]"
            )

        output = _local_pipeline(
            formatted,
            max_new_tokens=512,
            temperature=0.2,
            do_sample=True,
            pad_token_id=_local_pipeline.tokenizer.eos_token_id,
        )
        raw_text = output[0]["generated_text"]

        # Remover o prompt da saída (modelos locais costumam retornar o input + output)
        if formatted in raw_text:
            raw_text = raw_text[len(formatted):]

        parsed = _extract_json(raw_text)
        if parsed:
            return _build_node(node_id, parsed)

        print("⚠️  Modelo local não retornou JSON válido. Usando fallback.")
    except Exception as e:
        print(f"⚠️  Erro na inferência local ({e}). Usando fallback.")

    return _fallback_analyze(node_id, prompt)


# ---------------------------------------------------------------------------
# Builder — JSON da IA → DecisionNode
# ---------------------------------------------------------------------------

def _extract_json(text: str) -> dict | None:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group())
    except json.JSONDecodeError:
        return None


def _build_node(node_id: str, data: dict) -> DecisionNode:
    raw_refs = data.get("references", [])
    references: list[ReferenceItem] = []

    for ref in raw_refs[:3]:
        ref_type = ref.get("type", "doctrine")
        if ref_type not in ("law", "jurisprudence", "doctrine"):
            ref_type = "doctrine"
        references.append(
            ReferenceItem(
                id=f"ref-ai-{uuid.uuid4().hex[:8]}",
                type=ref_type,
                title=str(ref.get("title", "Referência Jurídica"))[:80],
                url=ref.get("url") or None,
            )
        )

    node_type = data.get("type", "decision")
    if node_type not in ("decision", "result"):
        node_type = "decision"

    return DecisionNode(
        id=node_id,
        type=node_type,
        title=str(data.get("title", "Nó Jurídico"))[:30],
        description=str(data.get("description", "")),
        references=references,
    )


# ---------------------------------------------------------------------------
# Modo 3: Fallback por palavras-chave (sem IA)
# ---------------------------------------------------------------------------

_RESULT_KEYWORDS = {
    "sentença", "extinção", "improcedente", "procedente",
    "condenação", "absolvição", "provimento", "improvimento",
    "dever de indenizar", "ausência de", "recurso deserto", "intempestivo",
}

_PATTERNS = [
    (r"art\.?\s*\d+[°º]?[\s,]", "law"),
    (r"artigo\s+\d+",            "law"),
    (r"súmula\s+\d+",            "jurisprudence"),
    (r"acórdão",                  "jurisprudence"),
    (r"precedente",               "jurisprudence"),
    (r"doutrina|teoria|princípio","doctrine"),
]


def _fallback_analyze(node_id: str, prompt: str) -> DecisionNode:
    lower = prompt.lower()
    node_type = "result" if any(kw in lower for kw in _RESULT_KEYWORDS) else "decision"
    title = (prompt[:27] + "...") if len(prompt) > 30 else prompt

    references: list[ReferenceItem] = []
    for pattern, ref_type in _PATTERNS:
        match = re.search(pattern, lower)
        if match:
            references.append(
                ReferenceItem(
                    id=f"ref-kw-{uuid.uuid4().hex[:8]}",
                    type=ref_type,
                    title=match.group().strip().title(),
                )
            )
            if len(references) >= 2:
                break

    if not references:
        references.append(
            ReferenceItem(
                id=f"ref-kw-{uuid.uuid4().hex[:8]}",
                type="doctrine",
                title="Precedente Jurídico",
            )
        )

    return DecisionNode(
        id=node_id,
        type=node_type,
        title=title,
        description=prompt,
        references=references,
    )
