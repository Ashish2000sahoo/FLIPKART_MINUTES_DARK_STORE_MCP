# client/llm.py — Unified OpenAI-Compatible Open-Source LLM Factory
from __future__ import annotations

import os
from langchain_openai import ChatOpenAI


def get_active_model_name() -> str:
    return os.getenv("LLM_MODEL") or os.getenv("HF_MODEL", "Qwen/Qwen2.5-72B-Instruct")


def build_llm() -> ChatOpenAI:
    base_url = os.getenv("LLM_BASE_URL") or os.getenv("HF_BASE_URL", "https://router.huggingface.co/v1")
    api_key = os.getenv("LLM_API_KEY") or os.getenv("HF_TOKEN")
    model = get_active_model_name()

    if not api_key:
        raise RuntimeError(
            "Missing LLM_API_KEY (or HF_TOKEN) in .env. "
            "For local Ollama, set LLM_API_KEY=ollama."
        )

    return ChatOpenAI(
        model=model,
        api_key=api_key,
        base_url=base_url,
        temperature=0,
        max_tokens=2048,
        timeout=60,
    )


# Backwards-compatible alias used by client/graph.py
build_hf_llm = build_llm