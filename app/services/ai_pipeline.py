"""
Pipeline de IA para análise jurídica — Aura Lex.

Modos de operação (controlados pela variável AI_PROVIDER no .env):

  huggingface  → HuggingFace Inference API (serverless, sem GPU, requer HF_TOKEN)
  local        → transformers + torch rodando localmente (Qwen por padrao)
  fallback     → análise por palavras-chave, zero dependência de IA

O modo é lido no startup e o modelo local (se aplicável) é carregado uma vez
na memória pelo lifespan do FastAPI via initialize_local_model().
"""

import os
import re
import json
import uuid
import asyncio
import httpx
from dotenv import load_dotenv
from app.schemas import DecisionNode, ReferenceItem

load_dotenv()

# Configuração via .env


AI_PROVIDER = os.getenv("AI_PROVIDER", "fallback").lower()   # huggingface | local | fallback
HF_TOKEN    = os.getenv("HF_TOKEN", "")
HF_MODEL    = os.getenv("HF_MODEL", "mistralai/Mistral-7B-Instruct-v0.2")
LOCAL_MODEL = os.getenv("LOCAL_MODEL", "Qwen/Qwen2.5-0.5B-Instruct")

HF_API_URL = f"https://api-inference.huggingface.co/models/{HF_MODEL}"

# Pipeline local (carregado pelo lifespan se AI_PROVIDER=local)
_local_pipeline = None


# Prompt de sistema (compartilhado entre os modos)


SYSTEM_PROMPT = (
    "Você é um Especialista em Direito Brasileiro e Jurimetria. "
    "Responda estritamente com base no contexto jurídico fornecido e no grafo do caso existente. "
    "Retorne SOMENTE um objeto JSON válido, sem explicações, sem markdown e sem texto adicional. "
    "O JSON deve ter esta estrutura exata:\n"
    '{"type":"decision"|"result","title":"<máx 30 chars>","description":"<2-4 frases>","references":[{"type":"law"|"jurisprudence"|"doctrine","title":"ex: Art. 927, CC","url":"<opcional>"}]}' 
    "type=result se indica sentença/extinção/procedência/improcedência final. "
    "type=decision se indica questão a decidir. "
    "Se a fundamentação exata não estiver disponível no contexto, informe que a fonte deve ser verificada ou que não há evidência suficiente. "
    "Justifique suas conclusões com base no contexto injetado e no histórico de decisões do caso. "
    "references deve ter 1 a 3 itens. Não inclua listas, bullets ou texto fora do JSON."
)


# Inicialização do modelo local (chamada pelo lifespan do FastAPI)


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
        print(f"[INFO] Carregando modelo local '{LOCAL_MODEL}' em {device_name}...")

        _local_pipeline = hf_pipeline(
            "text-generation",
            model=LOCAL_MODEL,
            device=device,
            torch_dtype=torch.float16 if device >= 0 else torch.float32,
            token=HF_TOKEN or None,
        )
        print(f"[OK] Modelo local '{LOCAL_MODEL}' carregado.")
    except Exception as e:
        print(f"[ERRO] Falha ao carregar modelo local: {e}")
        print("   Usando modo fallback por palavras-chave.")
        _local_pipeline = None



# Função principal — ponto de entrada público


async def analyze_legal_prompt(prompt: str, context: str | None = None) -> DecisionNode:
    """
    Analisa um prompt jurídico e retorna um DecisionNode estruturado.
    O modo de operação é determinado por AI_PROVIDER no .env.
    """
    node_id = f"node-ai-{uuid.uuid4().hex[:12]}"
    model_prompt = _format_prompt_for_model(prompt, context)

    if AI_PROVIDER == "huggingface":
        return await _analyze_via_hf_api(node_id, prompt, model_prompt)

    if AI_PROVIDER == "local":
        return await asyncio.to_thread(
            _analyze_via_local_model,
            node_id,
            prompt,
            model_prompt,
        )

    # AI_PROVIDER=fallback (ou qualquer valor desconhecido)
    return _fallback_analyze(node_id, prompt)


def _format_prompt_for_model(prompt: str, context: str | None = None) -> str:
    if not context:
        return f"Texto jurídico do usuário:\n{prompt}"

    return (
        "Contexto do grafo do caso:\n"
        f"{context.strip()}\n\n"
        "Texto jurídico do usuário:\n"
        f"{prompt}"
    )



# Modo 1: HuggingFace Inference API


async def _analyze_via_hf_api(
    node_id: str,
    prompt: str,
    model_prompt: str,
) -> DecisionNode:
    if not HF_TOKEN:
        print("HF_TOKEN não configurado. Usando fallback.")
        return _fallback_analyze(node_id, prompt)

    full_prompt = f"<s>[INST] {SYSTEM_PROMPT}\n\n{model_prompt} [/INST]"
    payload = {
        "inputs": full_prompt,
        "parameters": {
            "max_new_tokens": 512,
            "temperature": 0.2,
            "top_p": 0.6,
            "repetition_penalty": 1.05,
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
        if parsed and _is_valid_node_payload(parsed):
            return _build_node(node_id, parsed)

        print(" HF API não retornou JSON válido ou não seguiu o schema esperado. Usando fallback.")
    except Exception as e:
        print(f" HF API falhou ({e}). Usando fallback.")

    return _fallback_analyze(node_id, prompt)



# Modo 2: Inferência local com transformers


def _analyze_via_local_model(
    node_id: str,
    prompt: str,
    model_prompt: str,
) -> DecisionNode:
    if _local_pipeline is None:
        print("[WARN] Modelo local nao disponivel. Usando fallback.")
        return _fallback_analyze(node_id, prompt)

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user",   "content": model_prompt},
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
            top_p=0.6,
            repetition_penalty=1.05,
            return_full_text=False,
            truncation=True,
            pad_token_id=_local_pipeline.tokenizer.eos_token_id,
        )
        raw_text = output[0].get("generated_text", "")

        # Remover o prompt da saída (modelos locais costumam retornar o input + output)
        if formatted in raw_text:
            raw_text = raw_text[len(formatted):]

        parsed = _extract_json(raw_text)
        if parsed and _is_valid_node_payload(parsed):
            return _build_node(node_id, parsed)

        print("[WARN] Modelo local nao retornou JSON valido ou não seguiu o schema esperado. Usando fallback.")
    except Exception as e:
        print(f"[WARN] Erro na inferencia local ({e}). Usando fallback.")

    return _fallback_analyze(node_id, prompt)



# Builder — JSON da IA → DecisionNode


def _extract_json(text: str) -> dict | None:
    # Remove fenced code blocks and trim
    cleaned = re.sub(r"```(?:json)?|```", "", text, flags=re.IGNORECASE).strip()

    # Find a balanced JSON object by scanning for matching braces.
    start_idx = cleaned.find("{")
    if start_idx == -1:
        return None

    depth = 0
    in_string = False
    escape = False
    for i in range(start_idx, len(cleaned)):
        ch = cleaned[i]
        if ch == '"' and not escape:
            in_string = not in_string
        if ch == '\\' and not escape:
            escape = True
            continue
        else:
            escape = False

        if in_string:
            continue

        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                candidate = cleaned[start_idx : i + 1]
                try:
                    return json.loads(candidate)
                except json.JSONDecodeError:
                    # continue searching for another possible JSON block
                    start_idx = cleaned.find("{", start_idx + 1)
                    if start_idx == -1:
                        return None
                    depth = 0
    return None


def _is_valid_node_payload(data: dict) -> bool:
    if not isinstance(data, dict):
        return False
    if data.get("type") not in ("decision", "result"):
        return False
    if not isinstance(data.get("title"), str) or not data["title"].strip():
        return False
    if not isinstance(data.get("description"), str) or not data["description"].strip():
        return False
    # Allow empty references list (honest model may return no refs)
    refs = data.get("references", [])
    if not isinstance(refs, list):
        return False
    if len(refs) > 0:
        for ref in refs:
            if not isinstance(ref, dict):
                return False
            if ref.get("type") not in ("law", "jurisprudence", "doctrine"):
                return False
            if not isinstance(ref.get("title"), str) or not ref["title"].strip():
                return False
            if "url" in ref and ref.get("url") is not None and not isinstance(ref.get("url"), str):
                return False
    return True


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



# Modo 3: Fallback por palavras-chave (sem IA)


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
