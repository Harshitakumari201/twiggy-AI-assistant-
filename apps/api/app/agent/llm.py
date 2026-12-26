"""Configurable tool-calling LLM factory supporting Gemini, Groq, and OpenRouter."""

from __future__ import annotations

from langchain_core.language_models.chat_models import BaseChatModel

from app.core.config import get_settings


def get_llm(*, streaming: bool = True, temperature: float = 0.2) -> BaseChatModel:
    settings = get_settings()
    provider = settings.llm_provider.strip().lower()
    model = settings.llm_model.strip()

    if provider == "gemini":
        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured in environment.")
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=model or "gemini-2.5-flash",
            google_api_key=settings.gemini_api_key,
            temperature=temperature,
            streaming=streaming,
        )

    if provider == "groq":
        if not settings.groq_api_key:
            raise RuntimeError("GROQ_API_KEY is not configured in environment.")
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=model or "llama-3.3-70b-versatile",
            api_key=settings.groq_api_key,
            base_url=settings.groq_base_url,
            temperature=temperature,
            streaming=streaming,
        )

    if provider == "openrouter":
        if not settings.openrouter_api_key:
            raise RuntimeError("OPENROUTER_API_KEY is not configured in environment.")
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=model or "google/gemini-2.5-flash",
            api_key=settings.openrouter_api_key,
            base_url=settings.openrouter_base_url,
            temperature=temperature,
            streaming=streaming,
        )

    raise ValueError(f"Unsupported LLM_PROVIDER '{provider}'. Expected one of: gemini, groq, openrouter.")


def has_llm_api_key() -> bool:
    settings = get_settings()
    provider = settings.llm_provider.strip().lower()
    if provider == "gemini":
        return bool(settings.gemini_api_key)
    if provider == "groq":
        return bool(settings.groq_api_key)
    if provider == "openrouter":
        return bool(settings.openrouter_api_key)
    return False
