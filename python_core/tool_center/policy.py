"""Native-only egress policy: external AI/LLM SDKs must never enter the reasoning path.

Used by the sandbox and security toolkit to reject code importing third-party model APIs.
"""

from __future__ import annotations

PROHIBITED_PYTHON_LLM_MODULES = frozenset({
    "openai",
    "anthropic",
    "google_genai",
    "genai",
    "cohere",
    "mistralai",
    "groq",
    "replicate",
    "together",
    "litellm",
    "langchain",
    "langchain_openai",
    "langchain_anthropic",
    "llama_index",
    "huggingface_hub",
    "transformers_hub",
    "ollama",
    "vertexai",
})

PROHIBITED_PYTHON_DOTTED_PREFIXES = (
    "google.generativeai",
    "google.genai",
    "google.cloud.aiplatform",
    "huggingface_hub.inference",
)

PROHIBITED_WEB_LLM_PACKAGES = (
    "openai",
    "@anthropic-ai/sdk",
    "@google/generative-ai",
    "@google/genai",
    "cohere-ai",
    "@mistralai/mistralai",
    "groq-sdk",
    "langchain",
    "ollama",
    "@huggingface/inference",
)
