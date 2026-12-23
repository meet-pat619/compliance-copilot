"""HTTP API for the compliance copilot.

  POST /search   retrieval only, no LLM: fast, free, and how you debug
  POST /ask      full pipeline: grounded answer with verified citations
  GET  /health   what loaded

Run:  uvicorn app.api:app --reload
Docs: http://127.0.0.1:8000/docs
"""

import time
from contextlib import asynccontextmanager
from typing import List

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.answer import answer_question
from app.retrieval import build_search, load_chunks, MODEL, RERANKER

from fastapi.responses import RedirectResponse

STATE = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Load once. Doing this per request would add ~15s to every call.
    STATE["chunks"] = load_chunks()
    STATE["search"] = build_search()
    yield
    STATE.clear()


app = FastAPI(
    title="Compliance Copilot",
    description="Grounded question answering over 30 RBI Master Directions.",
    version="0.1.0",
    lifespan=lifespan,
)


# ------------------------------------------------------------- schemas

class SearchRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    k: int = Field(default=5, ge=1, le=20)


class Passage(BaseModel):
    filename: str
    title: str
    page: int
    page_end: int
    type: str
    chapter: str = ""
    section: str = ""
    text: str


class SearchResponse(BaseModel):
    question: str
    took_ms: int
    passages: List[Passage]


class CitationOut(BaseModel):
    filename: str
    title: str
    page: int
    quote: str


class AskResponse(BaseModel):
    question: str
    answerable: bool
    answer: str
    citations: List[CitationOut]
    unverified: List[str]
    took_ms: int


# ----------------------------------------------------------- endpoints

@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/docs")

@app.get("/health")
def health():
    ready = "search" in STATE
    return {"ready": ready,
            "chunks": len(STATE.get("chunks", [])),
            "embedding_model": MODEL,
            "reranker": RERANKER}


# plain `def`, not `async def`: retrieval and reranking are blocking and
# CPU-bound, so FastAPI runs these in a threadpool instead of on the event loop.
@app.post("/search", response_model=SearchResponse)
def search(req: SearchRequest):
    if "search" not in STATE:
        raise HTTPException(503, "models still loading")
    t = time.time()
    hits = STATE["search"](req.question, req.k)
    return SearchResponse(
        question=req.question,
        took_ms=int((time.time() - t) * 1000),
        passages=[Passage(**{k: c.get(k, "") for k in Passage.model_fields})
                  for c in hits],
    )


@app.post("/ask", response_model=AskResponse)
def ask(req: SearchRequest):
    if "search" not in STATE:
        raise HTTPException(503, "models still loading")
    t = time.time()
    try:
        ans, passages, problems = answer_question(req.question, STATE["search"],
                                                  k=req.k)
    except Exception as e:                      # missing key, provider down
        raise HTTPException(502, f"generation failed: {type(e).__name__}") from e

    citations = []
    if ans and ans.answerable:
        for c in ans.citations:
            # A bad passage number survives only if the retry also failed, and
            # verify() has already reported it in `problems`. Skip it: passage 0
            # would otherwise index passages[-1] and silently cite the wrong
            # document, and anything above len(passages) would raise a 500.
            if not 1 <= c.passage <= len(passages):
                continue
            p = passages[c.passage - 1]
            citations.append(CitationOut(filename=p["filename"], title=p["title"],
                                         page=p["page"], quote=c.quote))

    return AskResponse(
        question=req.question,
        answerable=bool(ans and ans.answerable),
        answer=ans.answer if ans and ans.answerable else "",
        citations=citations,
        unverified=problems,
        took_ms=int((time.time() - t) * 1000),
    )