import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(override=True)

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
CONTRACTS_DIR = RAW_DIR / "contracts"
STORAGE_DIR = DATA_DIR / "storage"

DB_PATH = STORAGE_DIR / "buildcontrol.db"
CHROMA_DIR = STORAGE_DIR / "chroma_db"
CHROMA_COLLECTION = "construction_contracts"


def _build_llm_candidates(temperature: float = 0.0) -> list:
    """Builds ordered failover across Groq and Gemini free-tier model buckets."""
    groq_models, gemini_models = [], []
    groq_key = os.getenv("GROQ_API_KEY")
    google_key = os.getenv("GOOGLE_API_KEY")

    if groq_key:
        from langchain_groq import ChatGroq

        seen = set()
        for name in [
            os.getenv("GROQ_PRIMARY_MODEL", "openai/gpt-oss-120b"),
            os.getenv("GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b"),
            "qwen/qwen3.8-27b",
        ]:
            if name and name not in seen:
                seen.add(name)
                groq_models.append(
                    ChatGroq(model=name, temperature=temperature, api_key=groq_key, max_retries=1)
                )

    if google_key:
        from langchain_google_genai import ChatGoogleGenerativeAI

        seen = set()
        for name in [
            os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
            "gemini-3.6-flash",
            "gemini-3.8-flash",
        ]:
            if name and name not in seen:
                seen.add(name)
                gemini_models.append(
                    ChatGoogleGenerativeAI(
                        model=name,
                        thinking_level="low",
                        google_api_key=google_key,
                        max_retries=1,
                    )
                )

    candidates = (
        gemini_models + groq_models
        if os.getenv("LLM_PROVIDER", "groq").lower() == "gemini"
        else groq_models + gemini_models
    )
    if not candidates:
        raise ValueError("Set GROQ_API_KEY and/or GOOGLE_API_KEY in your .env file.")
    return candidates


def get_llm(temperature: float = 0.0):
    """Returns a chat model with automatic failover."""
    models = _build_llm_candidates(temperature)
    return models[0].with_fallbacks(models[1:]) if len(models) > 1 else models[0]


def get_structured_llm(schema, temperature: float = 0.0):
    """Binds Pydantic structured output to each model BEFORE chaining fallbacks."""
    models = _build_llm_candidates(temperature)
    structured = [m.with_structured_output(schema) for m in models]
    return structured[0].with_fallbacks(structured[1:]) if len(structured) > 1 else structured[0]