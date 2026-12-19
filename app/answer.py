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

# Groq speaks the OpenAI API, so the same client works against its base URL.
load_dotenv()
LLM = os.environ.get("LLM_MODEL", "openai/gpt-oss-120b")
_client = OpenAI(
    api_key=os.environ["GROQ_API_KEY"],
    base_url="https://api.groq.com/openai/v1",
)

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
    r = _client.chat.completions.create(
        model=LLM,
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": user}],
        temperature=0,
        response_format={"type": "json_object"},
    )
    return r.choices[0].message.content


def answer_question(question, search, k=5, retries=1):
    """Retrieve, generate, verify. Returns (answer, passages, problems)."""
    passages = search(question, k)
    user = format_passages(question, passages)
    ans, problems = None, ["no reply"]

    for _ in range(retries + 1):
        raw = call_llm(user)
        try:
            ans = Answer.model_validate_json(raw)
        except ValidationError as e:
            user += f"\n\nYour previous reply was not valid JSON for the schema: {e}"
            problems = ["invalid json"]
            continue
        problems = verify(ans, passages)
        if not problems:
            return ans, passages, []
        user += "\n\nYour previous reply had these problems, fix them: " \
                + "; ".join(problems)

    return ans, passages, problems


def render(ans, passages, problems):
    if problems:
        print("UNVERIFIED:", "; ".join(problems))
    if not ans or not ans.answerable:
        print("Not covered by these Directions.")
        return
    print(ans.answer, "\n")
    for n, c in enumerate(ans.citations, 1):
        p = passages[c.passage - 1]
        print(f"  [{n}] {p['title']}, page {p['page']}")
        print(f"      \"{c.quote[:120]}\"")


if __name__ == "__main__":
    import sys
    sys.path.insert(0, "evals")
    from harness import load, make_dense, make_reranker, MODEL, RERANKER
    from sentence_transformers import SentenceTransformer, CrossEncoder

    chunks, vectors, golden = load()
    search = make_reranker(make_dense(SentenceTransformer(MODEL), vectors, chunks),
                           CrossEncoder(RERANKER))

    for q in ["who actually handles compliance work day to day in a bank?",
              "is poultry farming an allowed use of a Kisan Credit Card?",
              "what are SEBI's disclosure requirements for mutual funds?"]:
        print(f"\n=== {q}")
        for i, p in enumerate(search(q, 5), 1):
            print(f"  [{i}] {p['filename']} p{p['page']} [{p['type']}] "
                  f"{' '.join(p['text'].split())[:90]}")
        render(*answer_question(q, search))