import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
CONTRACTS_DIR = RAW_DIR / "contracts"
STORAGE_DIR = DATA_DIR / "storage"

DB_PATH = STORAGE_DIR / "buildcontrol.db"
CHROMA_DIR = STORAGE_DIR / "chroma_db"
CHROMA_COLLECTION = "construction_contracts"


def _build_llm_candidates(temperature: float = 0.0) -> list:
    """Builds ordered fallback candidates: Groq 120B -> Groq 20B -> Gemini 3.8 Flash."""
    candidates = []
    groq_key = os.getenv("GROQ_API_KEY")
    google_key = os.getenv("GOOGLE_API_KEY")

    if groq_key:
        from langchain_groq import ChatGroq

        candidates.append(
            ChatGroq(
                model=os.getenv("GROQ_PRIMARY_MODEL", "openai/gpt-oss-120b"),
                temperature=temperature,
                api_key=groq_key,
                max_retries=1,
            )
        )
        candidates.append(
            ChatGroq(
                model=os.getenv("GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b"),
                temperature=temperature,
                api_key=groq_key,
                max_retries=1,
            )
        )

    if google_key:
        from langchain_google_genai import ChatGoogleGenerativeAI

        candidates.append(
            ChatGoogleGenerativeAI(
                model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
                thinking_level="low",
                google_api_key=google_key,
                max_retries=1,
            )
        )

    if not candidates:
        raise ValueError("Set GROQ_API_KEY and/or GOOGLE_API_KEY in your .env file.")

    # Respect LLM_PROVIDER=gemini if you ever want Gemini first
    if os.getenv("LLM_PROVIDER", "groq").lower() == "gemini" and google_key and len(candidates) > 1:
        candidates = [candidates[-1]] + candidates[:-1]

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