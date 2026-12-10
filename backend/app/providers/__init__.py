"""Proveedores multimodales experimentales (Marco 2.1)."""

from app.providers.claude_sequence import ClaudeSequenceProvider, claude_provider_status
from app.providers.openai_sequence import OpenAISequenceProvider, sequence_provider_status
from app.providers.sequence_contract import BLIND_RESEARCH_PROMPT, prompt_is_label_blind

__all__ = [
    "BLIND_RESEARCH_PROMPT",
    "ClaudeSequenceProvider",
    "OpenAISequenceProvider",
    "claude_provider_status",
    "prompt_is_label_blind",
    "sequence_provider_status",
]
