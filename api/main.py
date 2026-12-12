
import json
import logging
import os
import re
import sqlite3
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from config.database import INDEX_DATABASE_PATH
from engine.index import VindhyaIndex
from engine.query_processor import QueryProcessor


logger = logging.getLogger(__name__)

AI_SERVICES_PATH = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "ai_services.json"
)

AI_CATALOG_QUERIES = {
    "ai",
    "ai tool",
    "ai tools",
    "ai app",
    "ai apps",
    "ai website",
    "ai websites",
    "ai assistant",
    "ai assistants",
    "ai service",
    "ai services",
    "artificial intelligence",
    "chatbots",
}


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


def normalize_text(value):
    """Normalize text for matching names and aliases."""

    return re.sub(
        r"[^a-z0-9]+",
        " ",
        str(value).lower()
    ).strip()


def load_ai_services():
    """
    Load the curated AI service directory.

    Only valid HTTPS URLs are accepted.
    If the file is missing or invalid, normal search continues.
    """

    try:
        with AI_SERVICES_PATH.open(
            "r",
            encoding="utf-8"
        ) as file:
            services = json.load(file)

        if not isinstance(services, list):
            raise ValueError(
                "AI services file must contain a JSON list"
            )

        valid_services = []

        for service in services:
            if not isinstance(service, dict):
                continue

            name = str(
                service.get("name", "")
            ).strip()

            url = str(
                service.get("url", "")
            ).strip()

            description = str(
                service.get("description", "")
            ).strip()

            category = str(
                service.get("category", "AI Service")
            ).strip()

            parsed_url = urlsplit(url)

            if (
                not name
                or parsed_url.scheme != "https"
                or not parsed_url.hostname
                or parsed_url.username
                or parsed_url.password
            ):
                continue

            aliases = service.get("aliases", [])

            if not isinstance(aliases, list):
                aliases = []

            clean_aliases = [
                str(alias).strip()
                for alias in aliases
                if str(alias).strip()
            ]

            valid_services.append({
                "name": name,
                "url": url,
                "description": description,
                "category": category,
                "aliases": clean_aliases
            })

        return valid_services

    except FileNotFoundError:
        logger.warning(
            "AI services file was not found: %s",
            AI_SERVICES_PATH
        )

    except (json.JSONDecodeError, OSError, ValueError):
        logger.exception(
            "Unable to load the AI services directory."
        )

    return []


def search_ai_services(query, limit):
    """
    Find AI services by name or alias.

    Generic AI directory searches return the curated catalog.
    """

    normalized_query = normalize_text(query)

    if not normalized_query:
        return []

    services = load_ai_services()

    if not services:
        return []

    is_catalog_search = (
        normalized_query in AI_CATALOG_QUERIES
        or "ai tools" in normalized_query
        or "ai services" in normalized_query
        or "ai websites" in normalized_query
        or "ai assistants" in normalized_query
    )

    matches = []

    for position, service in enumerate(services):

        if is_catalog_search:
            match_score = 50 - position * 0.01

        else:
            candidates = [
                service["name"],
                *service["aliases"]
            ]

            normalized_candidates = [
                normalize_text(candidate)
                for candidate in candidates
            ]

            match_score = 0

            for candidate in normalized_candidates:

                if not candidate:
                    continue

                if normalized_query == candidate:
                    match_score = max(
                        match_score,
                        100
                    )

                elif candidate in normalized_query:
                    match_score = max(
                        match_score,
                        90
                    )

                elif (
                    len(normalized_query) >= 4
                    and normalized_query in candidate
                ):
                    match_score = max(
                        match_score,
                        70
                    )

        if match_score <= 0:
            continue

        matches.append({
            "title": service["name"],
            "url": service["url"],
            "snippet": service["description"],
            "score": float(match_score),
            "type": "ai_service",
            "category": service["category"]
        })

    matches.sort(
        key=lambda result: result["score"],
        reverse=True
    )

    return matches[:limit]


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
        web_results = search_index.search(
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

        search_index.semantic_index = None

        try:
            web_results = search_index.search(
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

    ai_results = search_ai_services(
        original_query,
        limit
    )

    combined_results = []
    seen_urls = set()

    # Show matching AI services before ordinary web results.
    for result in ai_results + web_results:

        result_url = result.get("url")

        if not result_url or result_url in seen_urls:
            continue

        seen_urls.add(result_url)
        combined_results.append(result)

        if len(combined_results) >= limit:
            break

    return {
        "query": original_query,
        "corrected_query": corrected_query,
        "recognized_concepts": recognized_concepts,
        "expansions": expansions,
        "count": len(combined_results),
        "results": combined_results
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
