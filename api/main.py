
import logging
import os
import sqlite3
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from config.database import INDEX_DATABASE_PATH
from engine.index import VindhyaIndex
from engine.query_processor import QueryProcessor


logger = logging.getLogger(__name__)

app = FastAPI(
    title="Vindhya Search API",
    description="API for the Vindhya independent search engine",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"]
)

index: Optional[VindhyaIndex] = None


def initialize_semantic_search(search_index):
    """
    Enable semantic search when VINDHYA_SEMANTIC_ENABLED=1.
    If initialization fails, retain normal BM25 search.
    """

    enabled = os.getenv(
        "VINDHYA_SEMANTIC_ENABLED", "0"
    ).strip().lower()

    if enabled not in ("1", "true", "yes", "on"):
        logger.info("Semantic search is disabled.")
        return

    try:
        from engine.semantic_index import SemanticIndex

        semantic_index = SemanticIndex(search_index.db)
        search_index.semantic_index = semantic_index

        # Add vectors for documents that existed before semantic
        # search was enabled.
        rows = search_index.db.execute(
            """
            SELECT id, title, body
            FROM documents
            WHERE id NOT IN (
                SELECT doc_id FROM semantic_vectors
            )
            """
        ).fetchall()

        indexed = 0

        for row in rows:
            semantic_index.index_document(
                row["id"],
                row["title"],
                row["body"]
            )
            indexed += 1

        logger.info(
            "Semantic search enabled. Backfilled %s documents.",
            indexed
        )

    except Exception:
        search_index.semantic_index = None
        logger.exception(
            "Semantic search initialization failed. "
            "Continuing with BM25."
        )


@app.on_event("startup")
async def startup_event():
    global index

    index = VindhyaIndex(
        db_path=INDEX_DATABASE_PATH
    )

    initialize_semantic_search(index)


@app.on_event("shutdown")
async def shutdown_event():
    global index

    if index is not None:
        index.close()
        index = None


def get_index():
    if index is None:
        raise HTTPException(
            status_code=503,
            detail="Search engine is not initialized"
        )

    return index


@app.get("/")
async def root():
    return {
        "name": "Vindhya Search API",
        "version": "1.0.0",
        "status": "running",
        "endpoints": [
            "/",
            "/health",
            "/search",
            "/stats"
        ]
    }


@app.get("/health")
async def health():
    search_index = get_index()

    try:
        search_index.db.execute(
            "SELECT 1"
        ).fetchone()

        return {
            "status": "healthy",
            "database": "connected",
            "service": "Vindhya Search API",
            "semantic_search": (
                "enabled"
                if search_index.semantic_index is not None
                else "disabled"
            )
        }

    except sqlite3.Error:
        raise HTTPException(
            status_code=503,
            detail="Database connection failed"
        )


@app.get("/search")
async def search(
    q: str = Query(
        ...,
        min_length=1,
        max_length=200
    ),
    limit: int = Query(
        10,
        ge=1,
        le=50
    )
):
    search_index = get_index()

    original_query = q.strip()

    processed = QueryProcessor.process_with_expansions(
        original_query
    )

    corrected_query = processed["corrected"]
    recognized_concepts = processed["recognized_concepts"]
    expansions = processed["expansions"]

    if not corrected_query:
        raise HTTPException(
            status_code=400,
            detail="Search query cannot be empty"
        )

    try:
        results = search_index.search(
            query=corrected_query,
            limit=limit,
            query_expansions=expansions
        )

    except sqlite3.Error:
        raise HTTPException(
            status_code=500,
            detail="Search database error"
        )

    except Exception:
        logger.exception(
            "Search failed. Retrying with BM25 only."
        )

        # Disable a failing semantic component and retry
        # with the existing lexical search.
        search_index.semantic_index = None

        try:
            results = search_index.search(
                query=corrected_query,
                limit=limit,
                query_expansions=expansions
            )

        except sqlite3.Error:
            raise HTTPException(
                status_code=500,
                detail="Search database error"
            )

        except Exception:
            logger.exception("BM25 search also failed.")
            raise HTTPException(
                status_code=500,
                detail="Search failed"
            )

    return {
        "query": original_query,
        "corrected_query": corrected_query,
        "recognized_concepts": recognized_concepts,
        "expansions": expansions,
        "count": len(results),
        "results": results
    }


@app.get("/stats")
async def stats():
    search_index = get_index()

    try:
        documents = search_index.db.execute(
            "SELECT COUNT(*) FROM documents"
        ).fetchone()[0]

        terms = search_index.db.execute(
            "SELECT COUNT(*) FROM terms"
        ).fetchone()[0]

        postings = search_index.db.execute(
            "SELECT COUNT(*) FROM postings"
        ).fetchone()[0]

        semantic_vectors = 0

        if search_index.semantic_index is not None:
            semantic_vectors = search_index.db.execute(
                "SELECT COUNT(*) FROM semantic_vectors"
            ).fetchone()[0]

        return {
            "service": "Vindhya Search",
            "database": "connected",
            "statistics": {
                "documents": documents,
                "terms": terms,
                "postings": postings,
                "semantic_vectors": semantic_vectors
            }
        }

    except sqlite3.Error:
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve index statistics"
        )
