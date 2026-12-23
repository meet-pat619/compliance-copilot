"""Grounded answer generation over retrieved passages.

The model sees numbered passages and may cite only by number, so it cannot
invent a source. Every citation carries a verbatim quote, checked against the
passage it points at.
"""

import os
from typing import List
from dotenv import load_dotenv


from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError

load_dotenv()
LLM = os.environ.get("LLM_MODEL", "openai/gpt-oss-120b")
_client = None


class GenerationError(RuntimeError):
    """The answer could not be generated: no API key, or no valid reply."""


def client():
    """Created on first use, not at import, so retrieval (and /search) works
    without an API key and a missing key surfaces as a request error."""
    global _client
    if _client is None:
        key = os.environ.get("GROQ_API_KEY")
        if not key:
            raise GenerationError("GROQ_API_KEY is not set; add it to .env")
        # Groq speaks the OpenAI API, so the same client works against its base URL.
        _client = OpenAI(api_key=key, base_url="https://api.groq.com/openai/v1")
    return _client

SYSTEM = """You answer questions about Indian banking regulation using ONLY the
numbered passages provided.

Rules:
- Use only the passages. Never use outside knowledge, even if you are confident.
- If the passages do not answer the question, set "answerable" to false and leave
  "answer" as an empty string.
- Every factual statement in "answer" must be supported by at least one citation.
- A citation's "quote" must be copied verbatim from that passage. Do not paraphrase,
  do not join text from different places, do not fix typos.
- Keep "answer" under 120 words, in plain English.
- When several passages support a statement, cite the most specific one: the passage
  that names the thing being asked about, not a general clause that merely implies it.

Reply with JSON only, in this shape:
{"answerable": true, "answer": "...", "citations": [{"passage": 1, "quote": "..."}]}
"""


class Citation(BaseModel):
    passage: int
    quote: str


class Answer(BaseModel):
    answerable: bool
    answer: str = ""
    citations: List[Citation] = Field(default_factory=list)


def normalise(s):
    return " ".join(s.lower().split())


def format_passages(question, passages):
    parts = [f"Question: {question}\n"]
    for i, c in enumerate(passages, 1):
        where = f"{c['title']}, page {c['page']}"
        if c.get("chapter"):
            where += f", {c['chapter']}"
        parts.append(f"[{i}] ({where})\n{c['text']}\n")
    return "\n".join(parts)


def verify(ans, passages):
    """Mechanical checks. Returns a list of problems, empty when clean."""
    problems = []
    for n, c in enumerate(ans.citations, 1):
        if not 1 <= c.passage <= len(passages):
            problems.append(f"citation {n} points at passage {c.passage}, "
                            f"only 1-{len(passages)} exist")
            continue
        if normalise(c.quote) not in normalise(passages[c.passage - 1]["text"]):
            problems.append(f"citation {n}: the quote does not appear verbatim in "
                            f"passage {c.passage}")
    if ans.answerable and not ans.citations:
        problems.append("answerable is true but there are no citations")
    if ans.answerable and not ans.answer.strip():
        problems.append("answerable is true but the answer is empty")
    return problems


def call_llm(user):
    r = client().chat.completions.create(
        model=LLM,
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": user}],
        temperature=0,
        response_format={"type": "json_object"},
    )
    return r.choices[0].message.content or ""


def answer_question(question, search, k=5, retries=1):
    """Retrieve, generate, verify. Returns (answer, passages, problems).

    `problems` always describes the answer that is returned. If no attempt
    produced valid JSON there is no answer to return, so this raises
    GenerationError rather than reporting "not answerable".
    """
    passages = search(question, k)
    user = format_passages(question, passages)
    ans, problems = None, []

    for _ in range(retries + 1):
        raw = call_llm(user)
        try:
            new = Answer.model_validate_json(raw)  # type: ignore
        except ValidationError as e:
            # Keep the last valid answer and its own problems; a broken retry
            # must not overwrite them.
            user += f"\n\nYour previous reply was not valid JSON for the schema: {e}"
            continue
        ans, problems = new, verify(new, passages)
        if not problems:
            return ans, passages, []
        user += "\n\nYour previous reply had these problems, fix them: " \
                + "; ".join(problems)

    if ans is None:
        raise GenerationError(f"no valid JSON reply in {retries + 1} attempts")
    return ans, passages, problems


def render(ans, passages, problems):
    if problems:
        print("UNVERIFIED:", "; ".join(problems))
    if not ans or not ans.answerable:
        print("Not covered by these Directions.")
        return
    print(ans.answer, "\n")
    for n, c in enumerate(ans.citations, 1):
        if not 1 <= c.passage <= len(passages):
            continue
        p = passages[c.passage - 1]
        print(f"  [{n}] {p['title']}, page {p['page']}")
        print(f"      \"{c.quote[:120]}\"")


if __name__ == "__main__":
    from app.retrieval import build_search

    search = build_search()

    for q in ["who actually handles compliance work day to day in a bank?",
              "is poultry farming an allowed use of a Kisan Credit Card?",
              "what are SEBI's disclosure requirements for mutual funds?"]:
        print(f"\n=== {q}")
        try:
            render(*answer_question(q, search))
        except GenerationError as e:
            print("GENERATION FAILED:", e)