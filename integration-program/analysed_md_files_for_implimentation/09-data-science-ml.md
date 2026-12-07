# 📊 Data Science/ML: Comprehensive Technical Documentation

> **Archive note (2026-12-07):** Oct-2026 research on third-party projects; a historical research archive, not a Sangam current-state claim.

> **Purpose**: Detailed documentation of data pipelines, machine learning systems, vector databases, embeddings, analytics, and data science patterns from multiple open-source projects.

> **Source Projects**: Mem0, Crawl4AI, awesome-llm-apps, agency-agents, graphify, keploy, hindsight, OpenMAIC, Dify, LangFlow

---

## 📚 Table of Contents

1. [Memory Systems & Algorithms](#memory-systems--algorithms)
2. [Vector Databases & Embeddings](#vector-databases--embeddings)
3. [Data Extraction & Processing](#data-extraction--processing)
4. [Search & Retrieval Systems](#search--retrieval-systems)
5. [Knowledge Graphs](#knowledge-graphs)
6. [Data Pipelines & ETL](#data-pipelines--etl)
7. [Analytics & Monitoring](#analytics--monitoring)
8. [Model Optimization](#model-optimization)
9. [Code Examples](#code-examples)

---

## Memory Systems & Algorithms

### Mem0 Memory Algorithm (April 2026 Update)

**Performance Benchmarks:**

| Benchmark | Old | New | Tokens | Latency p50 |
|-----------|-----|-----|--------|-------------|
| **LoCoMo** | 71.4 | **92.5** | 7.0K | 0.88s |
| **LongMemEval** | 67.8 | **94.4** | 6.8K | 1.09s |
| **BEAM (1M)** | — | **64.1** | 6.7K | 1.00s |
| **BEAM (10M)** | — | **48.6** | 6.9K | 1.05s |

**Algorithm Innovations:**

1. **Single-pass ADD-only extraction**
   - One LLM call per conversation
   - No UPDATE/DELETE operations
   - Memories accumulate naturally
   - Nothing overwritten

2. **Agent-generated facts as first-class**
   - When agent confirms action, stored with equal weight
   - Bridges agent execution and memory

3. **Entity linking**
   - Entities extracted from memories
   - Embedded and linked across memories
   - Retrieval boosting for connected entities

4. **Multi-signal retrieval**
   - Semantic similarity scoring
   - BM25 keyword matching
   - Entity matching
   - Parallel scoring and fusion

5. **Temporal reasoning**
   - Time-aware retrieval
   - Ranks correct dated instance
   - Handles: current state, past events, upcoming plans

### Memory Architecture

**Memory Types:**
```python
from mem0 import Memory

memory = Memory()

# User memory - persistent across sessions
memory.add([
    {"role": "user", "content": "I prefer dark mode"},
    {"role": "assistant", "content": "Got it, I'll remember you prefer dark mode"},
], user_id="user123")

# Session memory - current conversation context
# (implied by conversation history)

# Agent memory - agent state and learned behaviors
memory.add([
    {"role": "tool", "content": "Executed command: ls -la"},
    {"role": "assistant", "content": "Directory listing complete"},
], user_id="user123", agent_id="file-agent")
```

**Storage Options:**
- **Managed cloud**: Full platform features
- **Self-hosted**: Docker deployment with dashboard
- **Library**: Lightweight, testing/prototyping

### Memory Operations

```python
# Search memories
results = memory.search(
    query="What theme does the user prefer?",
    user_id="user123",
    top_k=3
)

# Results structure
{
    "results": [
        {
            "memory": "User prefers dark mode",
            "score": 0.95,
            "created_at": "2026-01-15T...",
            "tags": ["preferences", "ui"],
        },
        ...
    ]
}

# Add memories from conversation
messages = [
    {"role": "user", "content": "Set up a React project"},
    {"role": "assistant", "content": "I've set up the React project"},
    {"role": "user", "content": "Now add TypeScript"},
]
memory.add(messages, user_id="user123")

# Delete specific memory (if needed)
memory.delete(memory_id="mem_abc123", user_id="user123")

# Get all memories for user
all_memories = memory.get_all(user_id="user123")
```

### Hybrid Search Configuration

**From Mem0:**
```python
from mem0 import Memory

memory = Memory(
    config={
        "vector_store": {
            "provider": "qdrant",
            "config": {
                "host": "localhost",
                "port": 6333,
                "embedding_model_dims": 1536,
            }
        },
        "embedder": {
            "provider": "openai",
            "config": {
                "model": "text-embedding-3-small",
            }
        },
        # Enable hybrid search
        "hybrid_search": True,
        "bm25_weight": 0.3,
        "semantic_weight": 0.7,
    }
)
```

**Recommended embedding models:**
- OpenAI `text-embedding-3-small` (default)
- Qwen 600M or comparable (for hybrid search)
- GTE models from Alibaba-NLP

---

## Vector Databases & Embeddings

### Vector Store Options

**From Mem0 and various RAG implementations:**

| Vector Store | Use Case | Self-host | Cloud |
|--------------|----------|-----------|-------|
| Qdrant | Default for Mem0 | ✅ | ✅ |
| Pinecone | Managed service | ❌ | ✅ |
| Weaviate | Flexible schema | ✅ | ✅ |
| Chroma | Local development | ✅ | ❌ |
| Milvus | Large scale | ✅ | ✅ |
| Elasticsearch | Hybrid search | ✅ | ✅ |
| PostgreSQL + pgvector | Integrated | ✅ | ✅ |

### Embedding Models

**From Mem0 recommendations:**
- **text-embedding-3-small** (OpenAI): Default, good balance
- **Qwen 600M** (Alibaba-NLP): Good for hybrid search
- **gte-Qwen2-1.5B-instruct**: Alternative embedder

**From awesome-llm-apps RAG implementations:**
- **EmbeddingGemma**: Local, GAIR embedding
- **Embed-4**: Vision RAG
- Various provider-specific embeddings

### Vector Search Patterns

```python
# Basic vector search
results = vector_store.search(
    collection_name="memories",
    query_vector=embedding,
    limit=10,
    with_payload=True,
)

# Hybrid search (semantic + keyword)
results = vector_store.hybrid_search(
    collection_name="memories",
    query_vector=embedding,
    query_text="user preference",
    vector_weight=0.7,
    keyword_weight=0.3,
    limit=10,
)

# Filtered search
results = vector_store.search(
    collection_name="memories",
    query_vector=embedding,
    filters=[
        {"field": "user_id", "value": "user123"},
        {"field": "type", "value": "preference"},
    ],
    limit=5,
)
```

### Embedding Generation

```python
from openai import OpenAI

client = OpenAI()

def embed_text(text: str) -> list[float]:
    response = client.embeddings.create(
        model="text-embedding-3-small",
        input=text,
    )
    return response.data[0].embedding

# Batch embedding
def embed_batch(texts: list[str]) -> list[list[float]]:
    response = client.embeddings.create(
        model="text-embedding-3-small",
        input=texts,
    )
    return [data.embedding for data in response.data]
```

---

## Data Extraction & Processing

### Crawl4AI Web Data Extraction

**Core extraction capabilities:**

```python
import asyncio
from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode

async def extract_web_content(url: str) -> dict:
    async with AsyncWebCrawler() as crawler:
        result = await crawler.arun(
            url=url,
            config=CrawlerRunConfig(
                cache_mode=CacheMode.BYPASS,
                # Clean markdown
                markdown_generator=DefaultMarkdownGenerator(
                    content_filter=PruningContentFilterLXML(
                        threshold=0.48,
                        threshold_type="fixed",
                        min_word_threshold=0
                    )
                ),
            )
        )

        return {
            "markdown": result.markdown.fit_markdown,
            "raw_markdown": result.markdown.raw_markdown,
            "success": result.success,
            "status_code": result.status_code,
            "extracted_links": result.links,
            "media": {
                "images": result.media["images"],
                "videos": result.media["videos"],
                "audio": result.media["audio"],
            },
            "metadata": result.metadata,
        }
```

**Markdown generation features:**
- Clean markdown with headings, lists, tables, code
- Content filtering (remove menus, footers, boilerplate)
- Multiple filter strategies:
  - `PruningContentFilterLXML`: Remove boilerplate
  - `BM25ContentFilter`: Query-focused extraction
  - `LLMContentFilter`: LLM-based filtering
- Citation generation

**Browser control:**
```python
# Custom browser configuration
browser_config = BrowserConfig(
    headless=True,
    user_data_dir=os.path.join(Path.home(), ".crawl4ai", "browser_profile"),
    use_persistent_context=True,  # Save cookies, logins
)

# Or remote browser
browser_config = BrowserConfig(
    browser_type="chromium",
    remote_browser_url="http://remote:9222",
)
```

**Advanced crawling:**
```python
# Deep crawl with BFS
result = await crawler.arun(
    url=url,
    config=CrawlerRunConfig(
        crawler_type="bfs",  # or "dfs", "best_first"
        max_pages=10,
        prefetch=True,  # Faster URL discovery
    )
)

# Adaptive crawling (stops when enough learned)
result = await crawler.arun(
    url=url,
    config=CrawlerRunConfig(
        crawler_type="adaptive",
        max_pages=20,
        query="What is this website about?",
    )
)
```

**Structured data extraction:**
```python
from crawl4ai import JsonCssExtractionStrategy

schema = {
    "name": "Products",
    "baseSelector": "div.product",
    "fields": [
        {"name": "title", "selector": "h2.product-title", "type": "text"},
        {"name": "price", "selector": "span.price", "type": "text"},
        {"name": "rating", "selector": "span.rating", "type": "text"},
        {"name": "images", "selector": "img.product-image", "type": "list", "fields": [
            {"name": "url", "selector": "src", "type": "attribute"}
        ]},
    ],
}

result = await crawler.arun(
    url=url,
    config=CrawlerRunConfig(
        extraction_strategy=JsonCssExtractionStrategy(schema),
        scan_full_page=True,
    )
)

products = json.loads(result.extracted_content)
```

**LLM-based extraction:**
```python
from pydantic import BaseModel, Field
from crawl4ai import LLMConfig, LLMExtractionStrategy

class Product(BaseModel):
    name: str = Field(..., description="Product name")
    price: str = Field(..., description="Price in USD")
    in_stock: bool = Field(..., description="Availability")

result = await crawler.arun(
    url=url,
    config=CrawlerRunConfig(
        extraction_strategy=LLMExtractionStrategy(
            llm_config=LLMConfig(
                provider="openai/gpt-4o-mini",
                api_token=os.getenv("OPENAI_API_KEY"),
            ),
            schema=Product.model_json_schema(),
            extraction_type="schema",
            instruction="Extract all products with name, price, and stock status",
        ),
    )
)
```

**Chunking strategies:**
```python
from crawl4ai import TopicChunkingStrategy, RegexChunkingStrategy, SentenceChunkingStrategy

# Topic-based chunking
chunking_strategy = TopicChunkingStrategy()

# Regex chunking
chunking_strategy = RegexChunkingStrategy(
    patterns=[r'\n\n', r'\n', r'\. ']
)

# Sentence chunking
chunking_strategy = SentenceChunkingStrategy()

# Cosine similarity for query-relevant chunks
from crawl4ai import CosineStrategy

chunks = await crawler.arun(
    url=url,
    config=CrawlerRunConfig(
        chunking_strategy=chunking_strategy,
        cosine_strategy=CosineStrategy(query="product prices"),
    )
)
```

### Document Processing (from OpenMAIC)

**Supported formats:**
- PDF
- Word (.docx)
- PowerPoint (.pptx)
- Spreadsheets (.xlsx, .csv)
- Text files (.txt, .md)
- Images
- Audio
- Video

**Extraction providers:**
- **MinerU**: Advanced parsing (tables, formulas, OCR)
- **FunASR**: Local speech recognition
- **Cloud providers**: AliDocMind, etc.
- **Local ffmpeg/ffprobe**: Audio/video extraction

```typescript
// Document parsing
async function parseDocument(file: File): Promise<ParsedDocument> {
  const ext = file.name.split('.').pop().toLowerCase();

  switch (ext) {
    case 'pdf':
      return await parsePDF(file);
    case 'docx':
      return await parseWord(file);
    case 'pptx':
      return await parsePowerPoint(file);
    case 'xlsx':
    case 'csv':
      return await parseSpreadsheet(file);
    case 'mp3':
    case 'wav':
    case 'm4a':
      return await parseAudio(file);
    case 'mp4':
    case 'mov':
    case 'webm':
      return await parseVideo(file);
    default:
      return await parseText(file);
  }
}
```

---

## Search & Retrieval Systems

### Search Types from Projects

**From agency-agents - Search Relevance Engineer:**
- Query understanding
- Embeddings-based search
- Ranking and evaluation
- Relevance tuning

**From Crawl4AI:**
- Keyword search (BM25)
- Semantic search (embeddings)
- Hybrid search (combined)
- Cosine similarity for chunks

**From Mem0:**
- Multi-signal retrieval
- Semantic + BM25 + entity matching
- Temporal reasoning

### Search Architecture

```python
# Search pipeline
class SearchPipeline:
    def __init__(self,
                 vector_store: VectorStore,
                 keyword_index: KeywordIndex,
                 entity_index: EntityIndex):
        self.vector_store = vector_store
        self.keyword_index = keyword_index
        self.entity_index = entity_index

    async def search(
        self,
        query: str,
        filters: dict | None = None,
        top_k: int = 10,
        weights: dict | None = None,
    ) -> list[SearchResult]:
        # Generate embeddings
        query_embedding = await embed_text(query)

        # Parallel searches
        tasks = [
            self.vector_store.search(query_embedding, filters, top_k * 2),
            self.keyword_index.search(query, filters, top_k * 2),
        ]

        # If entity extraction enabled
        if self.entity_index:
            entities = await extract_entities(query)
            tasks.append(self.entity_index.search(entities, filters, top_k * 2))

        results = await asyncio.gather(*tasks)

        # Score fusion
        fused = self.fuse_results(results, weights)

        # Re-rank and return top_k
        return self.rerank(fused, query, top_k)

    def fuse_results(self, results: list, weights: dict) -> list[FusedResult]:
        # Combine results from multiple signals
        # Normalize scores
        # Apply weights
        # Deduplicate by ID
        pass

    def rerank(self, results: list, query: str, top_k: int) -> list[SearchResult]:
        # Optional: cross-encoder re-ranking
        # Return top_k
        pass
```

### BM25 Implementation

```python
from rank_bm25 import BM25Okapi

class KeywordSearch:
    def __init__(self):
        self.bm25 = None
        self.documents = []
        self.doc_ids = []

    def add_documents(self, documents: list[str], doc_ids: list[str] | None = None):
        self.documents = documents
        self.doc_ids = doc_ids or list(range(len(documents)))

        # Tokenize
        tokenized = [doc.lower().split() for doc in documents]
        self.bm25 = BM25Okapi(tokenized)

    def search(self, query: str, top_k: int = 10) -> list[dict]:
        tokenized_query = query.lower().split()
        scores = self.bm25.get_scores(tokenized_query)

        # Get top indices
        top_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_k]

        return [
            {
                "doc_id": self.doc_ids[i],
                "text": self.documents[i],
                "score": scores[i],
            }
            for i in top_indices
        ]
```

### Elastic/OpenSearch Hybrid

```python
from elasticsearch import Elasticsearch

client = Elasticsearch("http://localhost:9200")

def hybrid_search(index: str, query: str, vector: list[float], k: int = 10):
    response = client.search(
        index=index,
        body={
            "query": {
                "script_score": {
                    "query": {
                        "multi_match": {
                            "query": query,
                            "fields": ["title^2", "content", "tags"],
                        }
                    },
                    "script": {
                        "source": """
                            double semanticScore = cosineSimilarity(params.vector, 'embedding') + 1.0;
                            double keywordScore = _score;
                            return 0.7 * semanticScore + 0.3 * keywordScore;
                        """,
                        "params": {"vector": vector},
                    },
                }
            },
            "size": k,
            "knn": {
                "field": "embedding",
                "query_vector": vector,
                "k": k,
                "num_candidates": k * 10,
            },
        }
    )

    return [hit['_source'] for hit in response['hits']['hits']]
```

---

## Knowledge Graphs

### From Agency Agents - Knowledge Graph Engineer

**Capabilities:**
- Knowledge graphs construction
- Entity-relationship extraction
- Graph-enhanced RAG
- Neo4j integration with LangGraph
- Provenance tracking
- Contradiction detection
- Subgraph retrieval

**Architecture:**
```python
# Knowledge graph pipeline
class KnowledgeGraphPipeline:
    def __init__(self, graph_db: Neo4jDatabase, llm: LLM):
        self.graph_db = graph_db
        self.llm = llm

    async def extract_from_text(self, text: str) -> KnowledgeGraph:
        # Extract entities and relationships
        prompt = f"""
        Extract entities and relationships from this text:

        Text: {text}

        Output as JSON:
        {{
            "entities": [
                {{"id": "...", "type": "...", "properties": {{...}}}}
            ],
            "relationships": [
                {{"from": "...", "to": "...", "type": "...", "properties": {{...}}}}
            ]
        }}
        """

        result = await self.llm.generate(prompt)
        graph = json.loads(result)

        return KnowledgeGraph(
            entities=graph["entities"],
            relationships=graph["relationships"],
        )

    async def store_graph(self, graph: KnowledgeGraph):
        # Store in Neo4j
        async with self.graph_db.session() as session:
            # Create entities
            for entity in graph.entities:
                await session.run(
                    """
                    MERGE (e:Entity {id: $id})
                    SET e.type = $type,
                        e.properties = $properties
                    """,
                    id=entity["id"],
                    type=entity["type"],
                    properties=entity["properties"],
                )

            # Create relationships
            for rel in graph.relationships:
                await session.run(
                    """
                    MATCH (from:Entity {{id: $fromId}})
                    MATCH (to:Entity {{id: $toId}})
                    MERGE (from)-[r:{rel_type}]->(to)
                    SET r.properties = $properties
                    """.format(rel_type=rel["type"]),
                    fromId=rel["from"],
                    toId=rel["to"],
                    properties=rel["properties"],
                )

    async def graph_rag_query(self, query: str) -> str:
        # Extract entities from query
        entities = await self.extract_entities_from_query(query)

        # Find relevant subgraph
        subgraph = await self.get_relevant_subgraph(entities)

        # Convert to context
        context = self.graph_to_context(subgraph)

        # Generate answer
        prompt = f"""
        Use the following knowledge graph context to answer:

        {context}

        Question: {query}
        """

        return await self.llm.generate(prompt)
```

**Provenance tracking:**
```python
// Entity with provenance
interface GraphEntity {
  id: string;
  type: string;
  properties: Record<string, any>;
  provenance: {
    source: string;        // Original document/source
    extractedAt: Date;     // When extracted
    confidence: number;    // Extraction confidence
    verified: boolean;     // Manually verified?
    contradictions: string[]; // Contradicting facts
  };
}
```

**Contradiction detection:**
```python
// Detect contradictions in knowledge graph
async function detectContradictions(graph: KnowledgeGraph): Promise<Contradiction[]> {
  const contradictions: Contradiction[] = [];

  // Check for mutually exclusive properties
  for (const entity of graph.entities) {
    const facts = await getEntityFacts(entity.id);

    for (let i = 0; i < facts.length; i++) {
      for (let j = i + 1; j < facts.length; j++) {
        if (areContradictory(facts[i], facts[j])) {
          contradictions.push({
            entityId: entity.id,
            fact1: facts[i],
            fact2: facts[j],
            severity: assessContradictionSeverity(facts[i], facts[j]),
          });
        }
      }
    }
  }

  return contradictions;
}
```

---

## Data Pipelines & ETL

### From Agency Agents - Data Engineer

**Capabilities:**
- Data pipelines
- Lakehouse architecture
- ETL/ELT processes
- Data infrastructure

**Pipeline patterns:**

```python
# ETL Pipeline
class ETLPipeline:
    def __init__(self, source: DataSource, transform: Transform, destination: Destination):
        self.source = source
        self.transform = transform
        self.destination = destination

    async def run(self, batch_id: str) -> PipelineResult:
        # Extract
        raw_data = await self.source.extract(batch_id)

        # Transform
        transformed = await self.transform.process(raw_data)

        # Load
        await self.destination.load(transformed)

        return PipelineResult(
            batch_id=batch_id,
            records_processed=len(raw_data),
            records_loaded=len(transformed),
            duration=...,
        )

# Lakehouse architecture
class Lakehouse:
    def __init__(self,
                 raw_zone: Storage,
                 processed_zone: Storage,
                 serving_layer: Database):
        self.raw_zone = raw_zone
        self.processed_zone = processed_zone
        self.serving_layer = serving_layer

    async def ingest(self, source: DataSource, topic: str):
        # Raw layer (immutable)
        raw_data = await source.extract()
        await self.raw_zone.store(topic, raw_data, format="parquet")

        # Processed layer (cleaned, transformed)
        processed = await self.transform(topic, raw_data)
        await self.processed_zone.store(topic, processed, format="parquet")

        # Serving layer (queryable)
        await self.serving_layer.upsert(topic, processed)
```

### Data Engineering from Agency Agents

**Specialized data engineering agents:**
- Data pipeline construction
- Lakehouse architecture design
- ETL/ELT implementation
- Data quality monitoring
- Data infrastructure optimization

---

## Analytics & Monitoring

### From Hindsight (AI Observability)

**Observability capabilities:**
- AI system monitoring
- Performance tracking
- Error analysis
- Usage analytics
- Cost tracking

**Monitoring architecture:**
```python
# Observability pipeline
class ObservabilityPipeline:
    def __init__(self,
                 logger: Logger,
                 metrics: MetricsCollector,
                 traces: Tracer,
                 alerts: AlertManager):
        self.logger = logger
        self.metrics = metrics
        self.traces = traces
        self.alerts = alerts

    async def track_generation(
        self,
        request: GenerationRequest,
        response: GenerationResponse,
        duration: float,
        token_usage: TokenUsage,
    ):
        # Log
        await self.logger.info("generation.completed", {
            "request_id": request.id,
            "model": request.model,
            "prompt_tokens": token_usage.prompt_tokens,
            "completion_tokens": token_usage.completion_tokens,
            "duration_ms": duration * 1000,
            "successful": response.success,
        })

        # Metrics
        await self.metrics.increment("generations.total")
        await self.metrics.increment("generations.success" if response.success else "generations.failed")
        await self.metrics.histogram("generation.duration", duration)
        await self.metrics.histogram("tokens.prompt", token_usage.prompt_tokens)
        await self.metrics.histogram("tokens.completion", token_usage.completion_tokens)

        # Trace
        await self.traces.finish_span({
            "name": "generation",
            "status": "ok" if response.success else "error",
            "duration_ms": duration * 1000,
        })

        # Alerts (if needed)
        if token_usage.total_tokens > ALERT_THRESHOLD:
            await self.alerts.alert("high_token_usage", {
                "request_id": request.id,
                "tokens": token_usage.total_tokens,
            })
```

**From Keploy (API testing analytics):**
- Test result analysis
- Coverage reporting
- Performance benchmarking

---

## Model Optimization

### Token Optimization (from awesome-llm-apps)

**Toonify Token Optimization:**
- 30-60% cost reduction
- TOON format for structured data
- Reduces token usage while preserving information

**Headroom Context Optimization:**
- 50-90% context reduction
- Smart context management
- Maintains quality while reducing tokens

**Implementation patterns:**
```python
# Token optimization strategies
class TokenOptimizer:
    def __init__(self,
                 compression_level: float = 0.5,
                 strategy: str = "toon"):
        self.compression_level = compression_level
        self.strategy = strategy

    def optimize(self, data: dict | list | str) -> str:
        if self.strategy == "toon":
            return self.toon_format(data)
        elif self.strategy == "compact":
            return self.compact_format(data)
        elif self.strategy == "summarize":
            return self.summarize_content(data)

    def toon_format(self, data: dict) -> str:
        """TOON (Token Oriented Object Notation) format"""
        # More token-efficient than JSON
        # Removes quotes, uses fewer characters
        pass

    def compact_format(self, data: dict) -> str:
        """Compact representation"""
        # Remove whitespace
        # Use abbreviations
        # Shorten keys
        pass

    def summarize_content(self, content: str) -> str:
        """Summarize long content"""
        # Extract key points
        # Reduce to essential information
        pass
```

### Fine-tuning (from awesome-llm-apps)

**Gemma 3 Fine-tuning:**
- 4-bit LoRA with Unsloth
- Small and readable implementation
- Efficient for limited resources

**Llama 3.2 Fine-tuning:**
- 30 lines of code
- Free on Colab
- Accessible for experimentation

```python
# Fine-tuning example (Llama 3.2)
from unsloth import FastLanguageModel
from datasets import load_dataset
from trl import SFTTrainer
from transformers import TrainingArguments

# Load model
model, tokenizer = FastLanguageModel.from_pretrained(
    model_name="unsloth/Meta-Llama-3.2-1B-Instruct",
    max_seq_length=2048,
    load_in_4bit=True,
)

# Prepare dataset
dataset = load_dataset("json", data_files="dataset.json", split="train")

# Format for training
def format_prompt(example):
    return {
        "text": f"### Instruction:\n{example['instruction']}\n\n### Response:\n{example['response']}"
    }

dataset = dataset.map(format_prompt)

# Train
trainer = SFTTrainer(
    model=model,
    tokenizer=tokenizer,
    train_dataset=dataset,
    dataset_text_field="text",
    max_seq_length=2048,
    args=TrainingArguments(
        per_device_train_batch_size=2,
        gradient_accumulation_steps=4,
        warmup_steps=5,
        max_steps=20,
        learning_rate=2e-4,
        fp16=not torch.cuda.is_bf16_supported(),
        logging_steps=1,
        output_dir="outputs",
    ),
)

trainer.train()
```

---

## Code Examples

### Mem0 Memory Integration
```python
# app/memory.py
from mem0 import Memory
from openai import OpenAI

class MemoryService:
    def __init__(self, api_key: str, user_id: str):
        self.memory = Memory()
        self.openai = OpenAI(api_key=api_key)
        self.user_id = user_id

    def chat_with_memory(self, message: str) -> str:
        # Retrieve relevant memories
        results = self.memory.search(
            query=message,
            user_id=self.user_id,
            top_k=3
        )

        # Format memories for context
        memories_context = "\n".join(
            f"- {r['memory']}" for r in results["results"]
        )

        # Create system prompt with memories
        system_prompt = f"""You are a helpful AI assistant.

Relevant context from previous conversations:
{memories_context}

Use this context to provide personalized responses.
If the context isn't relevant, you can ignore it."""

        # Generate response
        response = self.openai.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": message},
            ],
        )

        assistant_message = response.choices[0].message.content

        # Store conversation in memory
        self.memory.add(
            [
                {"role": "user", "content": message},
                {"role": "assistant", "content": assistant_message},
            ],
            user_id=self.user_id,
        )

        return assistant_message

    def search_memories(self, query: str) -> list[dict]:
        results = self.memory.search(
            query=query,
            user_id=self.user_id,
            top_k=5
        )
        return results["results"]

    def get_all_memories(self) -> list[dict]:
        return self.memory.get_all(user_id=self.user_id)

    def delete_memory(self, memory_id: str):
        self.memory.delete(memory_id=memory_id, user_id=self.user_id)
```

### RAG Pipeline with Crawl4AI
```python
# app/rag.py
import asyncio
from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode
from crawl4ai.content_filter_strategy import PruningContentFilterLXML
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct
from openai import OpenAI
import uuid

class WebRAGPipeline:
    def __init__(self,
                 qdrant_url: str = "localhost",
                 openai_api_key: str | None = None):
        self.qdrant = QdrantClient(url=qdrant_url)
        self.openai = OpenAI(api_key=openai_api_key)
        self.collection_name = "web_content"

        # Create collection if needed
        self.qdrant.create_collection(
            collection_name=self.collection_name,
            vectors_config=VectorParams(size=1536, distance=Distance.COSINE),
        )

    async def crawl_and_index(self, url: str, metadata: dict | None = None):
        # Crawl page
        async with AsyncWebCrawler() as crawler:
            result = await crawler.arun(
                url=url,
                config=CrawlerRunConfig(
                    cache_mode=CacheMode.BYPASS,
                    markdown_generator=DefaultMarkdownGenerator(
                        content_filter=PruningContentFilterLXML(threshold=0.48)
                    ),
                )
            )

        markdown = result.markdown.fit_markdown

        # Split into chunks
        chunks = self.chunk_text(markdown, chunk_size=500, overlap=50)

        # Generate embeddings and store
        points = []
        for chunk in chunks:
            embedding = self.generate_embedding(chunk)
            points.append(PointStruct(
                id=uuid.uuid4().hex,
                vector=embedding,
                payload={
                    "text": chunk,
                    "url": url,
                    "metadata": metadata or {},
                }
            ))

        self.qdrant.upsert(collection_name=self.collection_name, points=points)

        return {
            "url": url,
            "chunks_indexed": len(chunks),
            "total_tokens": sum(len(chunk.split()) for chunk in chunks),
        }

    def chunk_text(self, text: str, chunk_size: int = 500, overlap: int = 50) -> list[str]:
        words = text.split()
        chunks = []

        for i in range(0, len(words), chunk_size - overlap):
            chunk = " ".join(words[i:i + chunk_size])
            if len(chunk.split()) >= overlap:  # Skip very small chunks
                chunks.append(chunk)

        return chunks

    def generate_embedding(self, text: str) -> list[float]:
        response = self.openai.embeddings.create(
            model="text-embedding-3-small",
            input=text,
        )
        return response.data[0].embedding

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        # Generate query embedding
        query_embedding = self.generate_embedding(query)

        # Search
        results = self.qdrant.search(
            collection_name=self.collection_name,
            query_vector=query_embedding,
            limit=top_k,
        )

        return [
            {
                "text": hit.payload["text"],
                "url": hit.payload["url"],
                "score": hit.score,
                "metadata": hit.payload.get("metadata", {}),
            }
            for hit in results
        ]

    def answer_query(self, query: str) -> str:
        # Search for relevant context
        context = self.search(query, top_k=3)

        # Build context string
        context_str = "\n\n".join(
            f"Source: {r['url']}\n{r['text']}" for r in context
        )

        # Generate answer
        response = self.openai.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": "Answer the question using only the provided context. Cite sources.",
                },
                {
                    "role": "user",
                    "content": f"Context:\n{context_str}\n\nQuestion: {query}",
                },
            ],
        )

        return response.choices[0].message.content
```

### Hybrid Search Implementation
```python
# app/search.py
from rank_bm25 import BM25Okapi
import numpy as np
from typing import NamedTuple

class HybridSearchResult(NamedTuple):
    id: str
    text: str
    semantic_score: float
    keyword_score: float
    combined_score: float

class HybridSearch:
    def __init__(self,
                 vector_store: VectorStore,
                 embedder: Embedder,
                 alpha: float = 0.5):
        """
        alpha: weight for semantic search (1-alpha for keyword)
        """
        self.vector_store = vector_store
        self.embedder = embedder
        self.alpha = alpha
        self.bm25 = None
        self.documents = []

    def add_documents(self, documents: list[dict]):
        """
        documents: [{"id": str, "text": str, ...}]
        """
        self.documents = documents

        # Build BM25 index
        tokenized = [doc["text"].lower().split() for doc in documents]
        self.bm25 = BM25Okapi(tokenized)

        # Add to vector store
        embeddings = self.embedder.embed_batch([doc["text"] for doc in documents])
        self.vector_store.add_embeddings(
            ids=[doc["id"] for doc in documents],
            vectors=embeddings,
            documents=documents,
        )

    def search(self, query: str, top_k: int = 10) -> list[HybridSearchResult]:
        # Semantic search
        query_embedding = self.embedder.embed(query)
        semantic_results = self.vector_store.search(
            query_embedding, limit=top_k * 2
        )

        # Keyword search
        tokenized_query = query.lower().split()
        keyword_scores = self.bm25.get_scores(tokenized_query)

        # Normalize keyword scores
        if max(keyword_scores) > 0:
            keyword_scores = keyword_scores / max(keyword_scores)

        # Create results mapping
        semantic_by_id = {r.id: r for r in semantic_results}

        # Fuse scores
        fused = []
        for i, doc in enumerate(self.documents):
            sem_score = semantic_by_id[doc["id"]].score if doc["id"] in semantic_by_id else 0
            key_score = keyword_scores[i] if i < len(keyword_scores) else 0

            combined = self.alpha * sem_score + (1 - self.alpha) * key_score

            if combined > 0:  # Only include if has some relevance
                fused.append(HybridSearchResult(
                    id=doc["id"],
                    text=doc["text"],
                    semantic_score=sem_score,
                    keyword_score=key_score,
                    combined_score=combined,
                ))

        # Sort by combined score and return top_k
        fused.sort(key=lambda x: x.combined_score, reverse=True)

        return fused[:top_k]

    def search_with_entities(self, query: str, entities: list[str], top_k: int = 10):
        """Search with entity boosting"""
        # Standard hybrid search
        results = self.search(query, top_k=top_k * 2)

        # Boost results that mention entities
        entity_set = set(e.lower() for e in entities)

        for result in results:
            text_lower = result.text.lower()
            entity_matches = sum(1 for e in entity_set if e in text_lower)
            if entity_matches > 0:
                # Boost score based on entity matches
                result = result._replace(
                    combined_score=result.combined_score * (1 + 0.1 * entity_matches)
                )

        results.sort(key=lambda x: x.combined_score, reverse=True)

        return results[:top_k]
```

### Knowledge Graph Construction
```python
# app/kg.py
from neo4j import GraphDatabase
from pydantic import BaseModel
from typing import TypedDict

class Entity(BaseModel):
    id: str
    label: str
    properties: dict

class Relationship(BaseModel):
    type: str
    from_id: str
    to_id: str
    properties: dict

class KnowledgeGraph(BaseModel):
    entities: list[Entity]
    relationships: list[Relationship]

class KnowledgeGraphBuilder:
    def __init__(self, neo4j_uri: str, neo4j_user: str, neo4j_password: str):
        self.driver = GraphDatabase.driver(neo4j_uri, auth=(neo4j_user, neo4j_password))

    async def extract_from_text(self, text: str, source_id: str) -> KnowledgeGraph:
        """Extract entities and relationships from text using LLM"""
        # This would use an LLM to extract structured graph data
        prompt = f"""
        Extract a knowledge graph from the following text.
        Include entities (with id, label, properties) and relationships (with type, from, to, properties).
        Link all entities to the source with id: {source_id}

        Text: {text}

        Return JSON with this structure:
        {{
            "entities": [...],
            "relationships": [...]
        }}
        """

        # LLM call would go here
        # For now, return example structure
        return KnowledgeGraph(
            entities=[
                Entity(id="doc_1", label="Document", properties={"source_id": source_id, "title": "Example"}),
                Entity(id="person_1", label="Person", properties={"name": "John Doe"}),
                Entity(id="company_1", label="Company", properties={"name": "Acme Corp"}),
            ],
            relationships=[
                Relationship(type="CREATED_BY", from_id="doc_1", to_id="person_1", properties={}),
                Relationship(type="WORKS_AT", from_id="person_1", to_id="company_1", properties={}),
            ],
        )

    async def store_graph(self, graph: KnowledgeGraph, source_id: str):
        """Store knowledge graph in Neo4j"""
        with self.driver.session() as session:
            async with session.begin_transaction() as tx:
                # Create constraints (idempotent)
                await tx.run("""
                    CREATE CONSTRAINT entity_id IF NOT EXISTS
                    FOR (e:Entity) REQUIRE e.id IS UNIQUE
                """)

                # Create entities
                for entity in graph.entities:
                    await tx.run("""
                        MERGE (e:Entity {id: $id})
                        SET e.label = $label,
                            e.properties = $properties,
                            e.source_id = $source_id,
                            e.created_at = datetime()
                    """,
                    id=entity.id,
                    label=entity.label,
                    properties=entity.properties,
                    source_id=source_id)

                # Create relationships
                for rel in graph.relationships:
                    await tx.run(f"""
                        MATCH (from:Entity {{id: $from_id}})
                        MATCH (to:Entity {{id: $to_id}})
                        MERGE (from)-[r:{rel.type.upper()}]->(to)
                        SET r.properties = $properties,
                            r.source_id = $source_id,
                            r.created_at = datetime()
                    """,
                    from_id=rel.from_id,
                    to_id=rel.to_id,
                    properties=rel.properties,
                    source_id=source_id)

    async def query_subgraph(self, entity_ids: list[str], depth: int = 2) -> dict:
        """Query relevant subgraph"""
        with self.driver.session() as session:
            result = await session.run("""
                MATCH (start:Entity)
                WHERE start.id IN $entity_ids
                CALL {
                    WITH start
                    MATCH path = (start)-[*0..$depth]-(connected)
                    RETURN path
                }
                RETURN start, collect(path) as paths
            """, entity_ids=entity_ids, depth=depth)

            return await result.data()

    async def graph_rag(self, query: str, top_k: int = 5) -> str:
        """Graph-enhanced RAG"""
        # Extract entities from query (simplified)
        query_entities = self.extract_entities_from_query(query)

        # Get relevant subgraph
        subgraph = await self.query_subgraph(query_entities)

        # Convert to text context
        context = self.graph_to_context(subgraph)

        # Use for RAG
        return f"Knowledge Graph Context:\n{context}"

    def extract_entities_from_query(self, query: str) -> list[str]:
        """Simple entity extraction from query"""
        # In production, use LLM or NER model
        # For now, simple keyword matching
        return [word for word in query.split() if len(word) > 3]

    def graph_to_context(self, subgraph: dict) -> str:
        """Convert graph data to text context"""
        context_parts = []

        for record in subgraph:
            entity = record["start"]
            context_parts.append(f"Entity: {entity['id']} (type: {entity['label']})")
            context_parts.append(f"  Properties: {entity['properties']}")

            for path in record["paths"]:
                context_parts.append(f"  Path: {self.path_to_string(path)}")

        return "\n".join(context_parts)

    def path_to_string(self, path) -> str:
        """Convert path object to string"""
        nodes = []
        relationships = []

        for item in path:
            if hasattr(item, 'labels'):
                nodes.append(f"({item['id']}:{item.labels[0]})")
            elif hasattr(item, 'type'):
                relationships.append(f"-[{item.type}]->")

        return " ".join(nodes + relationships)
```

### Data Pipeline with Monitoring
```python
# app/pipeline.py
import asyncio
import time
from dataclasses import dataclass
from typing import Callable, TypeVar

T = TypeVar('T')

@dataclass
class PipelineStep:
    name: str
    process: Callable[[T], T | asyncio.coroutine]
    timeout: float = 300

@dataclass
class PipelineMetrics:
    step_durations: dict[str, float]
    records_processed: int
    records_failed: int
    total_duration: float

class MonitoredPipeline:
    def __init__(self, steps: list[PipelineStep], metrics_collector):
        self.steps = steps
        self.metrics = metrics_collector

    async def run(self, data: T) -> tuple[T, PipelineMetrics]:
        start_time = time.time()
        current = data
        step_durations = {}
        records_processed = 0
        records_failed = 0

        for step in self.steps:
            step_start = time.time()

            try:
                # Execute step with timeout
                result = await asyncio.wait_for(
                    step.process(current),
                    timeout=step.timeout
                )

                current = result
                records_processed += 1

                # Record metrics
                duration = time.time() - step_start
                step_durations[step.name] = duration

                await self.metrics.increment(f"pipeline.{step.name}.success")
                await self.metrics.histogram(f"pipeline.{step.name}.duration", duration)

            except asyncio.TimeoutError:
                records_failed += 1
                await self.metrics.increment(f"pipeline.{step.name}.timeout")
                raise PipelineTimeoutError(step.name, step.timeout)

            except Exception as e:
                records_failed += 1
                await self.metrics.increment(f"pipeline.{step.name}.error")
                await self.metrics.increment(f"pipeline.errors.{type(e).__name__}")
                raise PipelineStepError(step.name, str(e))

        total_duration = time.time() - start_time

        metrics = PipelineMetrics(
            step_durations=step_durations,
            records_processed=records_processed,
            records_failed=records_failed,
            total_duration=total_duration,
        )

        # Overall metrics
        await self.metrics.histogram("pipeline.total_duration", total_duration)
        await self.metrics.gauge("pipeline.success_rate",
                                 records_processed / (records_processed + records_failed))

        return current, metrics

# Example pipeline
extraction_pipeline = MonitoredPipeline(
    steps=[
        PipelineStep(
            name="extract",
            process=lambda source: extract_data(source),
            timeout=60,
        ),
        PipelineStep(
            name="validate",
            process=lambda data: validate_data(data),
            timeout=30,
        ),
        PipelineStep(
            name="transform",
            process=lambda data: transform_data(data),
            timeout=120,
        ),
        PipelineStep(
            name="load",
            process=lambda data: load_to_warehouse(data),
            timeout=300,
        ),
    ],
    metrics_collector=metrics,
)

# Run pipeline
result, metrics = await extraction_pipeline.run(source_data)
```

---

## 📊 Data Technology Comparison

| Technology | Mem0 | Crawl4AI | RAG implementations | Knowledge Graph |
|------------|------|----------|---------------------|-----------------|
| **Purpose** | Memory layer | Web data extraction | Retrieval augmented generation | Knowledge representation |
| **Storage** | Qdrant, etc. | N/A (extraction) | Vector DBs | Neo4j, graph DBs |
| **Search** | Multi-signal | N/A | Semantic + keyword | Graph traversal |
| **Embeddings** | Required | Optional (LLM extraction) | Required | Optional |
| **Scale** | 1M+ tokens tested | Any website | Depends on DB | Depends on graph size |
| **Latency** | <1s p50 | Variable (network) | <100ms typical | Variable |
| **Self-host** | ✅ | ✅ | ✅ | ✅ (Neo4j) |

---

## 🔑 Key Takeaways for Sangam

### Memory Systems
1. **Implement Mem0-like memory algorithm** (state-of-the-art benchmarks)
2. **Multi-level memory** (user, session, agent)
3. **Hybrid search** (semantic + keyword + entity)
4. **Temporal reasoning** (time-aware retrieval)
5. **Entity linking** (connect related memories)

### Data Processing
1. **Web data extraction** (Crawl4AI pattern)
2. **Document processing** (multiple formats)
3. **Chunking strategies** (topic, regex, sentence)
4. **LLM-based extraction** (structured data from unstructured)

### Search & Retrieval
1. **Multi-signal retrieval** (don't rely on just embeddings)
2. **Hybrid search** (combine semantic + keyword)
3. **Re-ranking** (cross-encoder for quality)
4. **Filtered search** (user scoping, metadata filters)

### Knowledge Graphs
1. **Entity extraction** (from text)
2. **Relationship mapping** (connect entities)
3. **Provenance tracking** (where data came from)
4. **Contradiction detection** (data quality)
5. **Graph-enhanced RAG** (multi-hop answers)

### Analytics & Monitoring
1. **Observability pipeline** (logs, metrics, traces)
2. **Token usage tracking** (cost management)
3. **Performance monitoring** (latency, throughput)
4. **Error analysis** (failure patterns)

### Model Optimization
1. **Token optimization** (Toonify, headroom patterns)
2. **Fine-tuning support** (LoRA, 4-bit)
3. **Model selection** (right model for task)
4. **Caching** (avoid redundant calls)

---

*This documentation captures data science/ML patterns from multiple open-source projects for integration into Sangam.*
