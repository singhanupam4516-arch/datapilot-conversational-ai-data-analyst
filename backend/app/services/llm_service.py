"""Phase 4 — Open-source LLM prompting through any OpenAI-compatible endpoint.

The same code talks to Ollama on your own machine (no quota at all) or to a
hosted endpoint such as Groq or Hugging Face: only LLM_BASE_URL, LLM_API_KEY and
LLM_MODELS change. LLM_MODELS is a comma-separated list; if one model is rate
limited or unavailable, the next one is tried.
"""
import logging
import re

from langchain_core.prompts import PromptTemplate
from langchain_openai import ChatOpenAI

from app.config import get_settings

logger = logging.getLogger(__name__)


class LLMUnavailableError(Exception):
    """Raised when every configured model failed to answer."""


CODE_GENERATION_PROMPT = PromptTemplate.from_template(
    """You are a senior data analyst. You write ONLY Python Pandas code. Never write \
explanations, markdown fences, or comments.

Dataset context:
{context}

Rules:
- A cleaned DataFrame is already available as `df`. Never re-read or re-create it.
- Do not import anything; pandas, numpy, matplotlib.pyplot, and seaborn are already \
available as pd, np, plt, sns.
- Assign your final answer to a variable named `result`.
- If a chart would help answer the question, build it with seaborn/matplotlib; do not \
call plt.show().
- Do not define functions, classes, loops, or try/except blocks — direct statements only.
- Do not use df.query, df.eval, str.format, or any file reading or writing.
- Output raw code only. No ```python fences. No prose before or after.

Question: {question}

Code:"""
)

ANSWER_PHRASING_PROMPT = PromptTemplate.from_template(
    """You are a concise data analyst chatbot. In 1-3 plain sentences, answer the user's \
question using the computed result below. Do not restate the raw code. Do not invent any \
number that isn't given to you.

Question: {question}
Computed result: {result}

Answer:"""
)

_THINK_PATTERN = re.compile(r"<think>.*?</think>", re.DOTALL)
_FENCED_BLOCK_PATTERN = re.compile(r"```(?:python|py)?[ \t]*\n(.*?)```", re.DOTALL)

_clients: dict[str, ChatOpenAI] = {}


def get_llm(model: str) -> ChatOpenAI:
    """Build one client per model and reuse it."""
    if model not in _clients:
        settings = get_settings()
        _clients[model] = ChatOpenAI(
            model=model,
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key or "not-needed",  # Ollama ignores the key
            temperature=0,
            # Reasoning models spend part of this budget before they answer.
            max_tokens=2000,
            timeout=settings.llm_timeout_seconds,
            max_retries=0,  # move to the next model instead of using up quota
        )
    return _clients[model]


async def _ask(prompt: str) -> str:
    """Try each configured model in order and return the first non-empty reply."""
    settings = get_settings()
    last_error: object = "LLM_MODELS is empty"
    for model in settings.llm_model_list:
        try:
            reply = await get_llm(model).ainvoke(prompt)
        except Exception as exc:
            logger.warning("Model '%s' failed: %s", model, exc)
            last_error = exc
            continue
        text = _THINK_PATTERN.sub("", reply.text).strip()
        if text:
            return text
        last_error = f"{model} returned an empty reply"
    raise LLMUnavailableError(
        f"No language model answered at {settings.llm_base_url}. Last error: {last_error}"
    )


def _extract_code(raw: str) -> str:
    """Return the fenced block if the model added one, otherwise the whole reply."""
    match = _FENCED_BLOCK_PATTERN.search(raw)
    return (match.group(1) if match else raw).strip()


async def generate_pandas_code(question: str, context: str) -> str:
    """Phase 4, step 1: retrieved context + question -> executable Pandas code."""
    return _extract_code(await _ask(CODE_GENERATION_PROMPT.format(context=context, question=question)))


async def phrase_answer(question: str, result: object) -> str:
    """Phase 4, step 3: turn the result into a sentence.

    The number is already computed by now, so if the model is unavailable the
    user still gets it, just without the friendly wording.
    """
    try:
        return await _ask(ANSWER_PHRASING_PROMPT.format(question=question, result=str(result)[:2000]))
    except LLMUnavailableError as exc:
        logger.warning("Could not phrase the answer: %s", exc)
        return "Here is the computed result."
