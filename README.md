# Grade 9 Biology Student Assistant

A FastAPI application that serves a small browser chat UI and a Grade 9 biology
tutor. It stores users, conversations, and messages in PostgreSQL; streams
assistant replies to the browser; and uses a LangGraph workflow to route
questions to textbook retrieval, web search, exercises, or an off-topic reply.

This guide describes the behavior implemented in the repository today. In
particular, the exercise route is currently a placeholder, and some database
authentication routines must be provided outside this repository.

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Question and answer flow](#question-and-answer-flow)
- [Textbook indexing and retrieval](#textbook-indexing-and-retrieval)
- [Repository layout](#repository-layout)
- [Requirements](#requirements)
- [Configuration](#configuration)
- [Run locally](#run-locally)
- [HTTP API](#http-api)
- [Database and security](#database-and-security)
- [Operations and troubleshooting](#operations-and-troubleshooting)
- [Current limitations](#current-limitations)

## Features

- Browser-based sign-in, registration, conversation list, and chat UI.
- Learning dashboard with Curriculum, Quiz, and Weak Areas cards plus a floating
  chatbot launcher.
- Access and refresh tokens, password hashing, and login-attempt locking.
- Per-user conversations and message history stored in PostgreSQL.
- Server-sent events (SSE) for status updates and streamed answer tokens.
- LangGraph routing for textbook questions, web-resource requests, exercise
  requests, and unrelated topics.
- Hybrid textbook retrieval with Chroma vector search, BM25 keyword search,
  and FlashRank reranking.
- Optional LangSmith tracing.

## Architecture

```mermaid
flowchart LR
    Browser["Browser UI<br/>ui/index.html"]
    API["FastAPI application<br/>main.py"]
    Auth["Authentication router/service"]
    Chat["Conversation router/service"]
    DB[("PostgreSQL<br/>users, sessions,<br/>conversations, messages")]
    Graph["LangGraph agent<br/>router and task nodes"]
    Retrieval["Hybrid retrieval<br/>Chroma + BM25 + FlashRank"]
    Models["LLM providers<br/>Groq → Gemini → OpenRouter"]
    Search["Google Serper"]
    Corpus["Biology textbook<br/>PDF + chart/table summaries"]
    Index[("Local Chroma index<br/>biology_db/")]
    Embed["Ollama embedding model<br/>nomic-embed-text"]

    Browser -->|"HTTP + bearer token<br/>SSE for chat"| API
    API --> Auth
    API --> Chat
    Auth --> DB
    Chat --> DB
    Chat --> Graph
    Graph --> Retrieval
    Graph --> Search
    Graph --> Models
    Retrieval --> Index
    Corpus -->|"Extract, split, embed"| Index
    Embed --> Index
    Retrieval --> Models
```

### Startup sequence

The AI modules are imported as part of importing the conversation router. As a
result, retrieval setup happens while the application module is being imported,
before FastAPI's lifespan opens the PostgreSQL pools.

```mermaid
flowchart TD
    A["Start Uvicorn and import main:app"] --> B["Import routers and AI modules"]
    B --> C["Load or build Chroma index"]
    C --> D["Build BM25 retriever from textbook PDF"]
    D --> E["Construct LangSmith client and list projects"]
    E --> F["FastAPI lifespan starts"]
    F --> G["Open application and admin PostgreSQL pools"]
    G --> H["Create missing core tables"]
    H --> I["Serve requests"]
    I --> J["Shutdown: close both pools"]
```

For a clean local setup, this means the textbook files, embedding model, and
configured AI integrations need to be available during application startup,
not only after the first chat request.

## Question and answer flow

```mermaid
sequenceDiagram
    actor Student
    participant UI as Browser UI
    participant API as FastAPI
    participant DB as PostgreSQL
    participant Graph as LangGraph
    participant RAG as Textbook retrieval
    participant LLM as LLM provider
    participant Serper as Google Serper

    Student->>UI: Submit a biology question
    UI->>API: POST /conversations (if needed)
    API->>DB: Save conversation
    UI->>API: POST /conversations/{id}/messages
    API->>DB: Save user message and load history
    API->>Graph: Run agent(question, history)
    Graph->>LLM: Classify request
    LLM-->>Graph: Route name
    alt Textbook / biology question
        Graph->>RAG: Expand query, retrieve and rerank passages
        RAG-->>Graph: Relevant context
        Graph->>LLM: Generate answer with context and history
        LLM-->>UI: Stream status and answer tokens
    else Web resource request
        Graph->>LLM: Generate focused search queries
        Graph->>Serper: Search with Google Serper
        Serper-->>Graph: Result links
        Graph-->>UI: Stream status and result links
    else Exercise request
        Graph-->>UI: Stream status and current placeholder response
    else Unrelated topic
        Graph-->>UI: Stream status and off-topic response
    end
    Graph-->>API: Finish stream
    API->>DB: Save complete assistant response
```

The graph has one router node and four terminal nodes:

```mermaid
flowchart TD
    Q["Question + conversation history"] --> Router["router_node"]
    Router --> Decide{"decide_route"}
    Decide -->|"curriculum_function<br/>(default)"| Curriculum["curriculum_node<br/>retrieve context and answer"]
    Decide -->|"web_search_function"| Web["web_search_node<br/>Serper links"]
    Decide -->|"exercise_function"| Exercise["exercise_node<br/>placeholder"]
    Decide -->|"unrelated_topic_function"| Unrelated["unrelated_topic<br/>out-of-domain reply"]
    Curriculum --> End["Stream events to client"]
    Web --> End
    Exercise --> End
    Unrelated --> End
```

The router sees the current question and recent conversation. If its result is
not one of the three explicit non-curriculum routes, the graph sends the request
to the curriculum node.

## Textbook indexing and retrieval

The corpus is assembled from:

- `books/Biology_9.pdf` — text is extracted page by page with `pdfplumber` and
  split into chunks of 1,000 characters with 100 characters of overlap.
- `chart_annotations.json` and `table_summaries.json` — each description is
  added as a document with its page, topic, chapter, grade, subject, and type
  metadata.

```mermaid
flowchart LR
    PDF["Biology_9.pdf"] --> Extract["Extract page text"]
    Extract --> Split["Split into 1,000-character chunks<br/>100-character overlap"]
    Charts["chart_annotations.json"] --> Describe["Use description + metadata"]
    Tables["table_summaries.json"] --> Describe
    Split --> Merge["Combine source documents"]
    Describe --> Merge
    Merge --> Embed["Ollama: nomic-embed-text"]
    Embed --> Chroma[("Chroma collection<br/>biology_grade9")]

    Query["Question + recent history"] --> Expand["LLM creates focused subqueries"]
    Expand --> Hybrid["Hybrid search<br/>BM25 + Chroma vector search"]
    Chroma --> Hybrid
    PDF --> BM25["Build BM25 index at startup"]
    BM25 --> Hybrid
    Hybrid --> Dedupe["Deduplicate passages"]
    Dedupe --> Rank["FlashRank reranks candidates"]
    Rank --> Context["Top passages become answer context"]
    Context --> Answer["LLM generates streamed answer"]
```

On startup, `ai/chunk.py` creates the Chroma collection only if `biology_db/`
does not exist or is empty. Otherwise, it opens the existing collection as-is.
The BM25 retriever is built from the PDF on each process start; it does not
include the chart/table JSON documents. Changing the source PDF or JSON files
does not automatically update an existing Chroma index. Back up the local index
before removing it to request a rebuild.

The curriculum prompt prioritizes retrieved context, recent history, and a
summary of older history. It instructs the model to say “Based on my general
knowledge:” when it answers without relevant textbook context.

## Repository layout

| Path | Purpose |
| --- | --- |
| `main.py` | FastAPI app, lifespan, router registration, static UI serving, LangSmith initialization |
| `ai/agents.py` | LangGraph construction and event-to-SSE stream adaptation |
| `ai/nodes.py` | Question routing, curriculum answer, web search, exercise, and unrelated-topic nodes |
| `ai/chunk.py` | Textbook ingestion, Chroma/BM25 retrieval, and reranking |
| `ai/llm.py` | Primary LLM and fallback provider configuration |
| `ai/ai_service.py` | Conversation summarization and retrieval-query helpers |
| `ai/state.py` | LangGraph state shape |
| `routers/auth.py` | Registration, login, refresh, and logout endpoints |
| `routers/ai_conversation.py` | Conversation and message endpoints |
| `services/auth.py` | Authentication and token/session operations |
| `services/ai_conversation.py` | Conversation persistence and SSE response generation |
| `database/database.py` | PostgreSQL pools, per-request connection dependencies, and table creation |
| `core/security.py` | Password hashing and JWT helpers |
| `core/dependency.py` | Bearer-token validation |
| `core/exceptions.py` | HTTP exception definitions |
| `schemas/` | Pydantic request and response models |
| `limiter.py` | IP-based rate limiter |
| `ui/index.html` | Browser chat and authentication interface |
| `books/` | Source biology textbook |
| `chart_annotations.json` | Text descriptions and metadata for textbook charts |
| `table_summaries.json` | Text descriptions and metadata for textbook tables |
| `requirements.txt` | Pinned Python runtime dependencies |
| `biology_db/` | Local generated Chroma data; ignored by Git |

## Requirements

- Python 3.11 is the version used by the current project virtual environment.
- PostgreSQL reachable with both an application connection URL and an admin
  connection URL.
- Ollama running locally with the `nomic-embed-text` embedding model available.
- API credentials for the configured LLM provider(s), and a Serper key for web
  search.
- The source PDF and both JSON corpus files present at the paths above.

## Configuration

Create a root-level `.env` file. Do not commit it; `.env` files are ignored by
`.gitignore`.

```dotenv
# PostgreSQL URLs
DATABASE_URL=postgresql://<app-user>:<password>@<host>:5432/<database>
ADMIN_URL=postgresql://<admin-user>:<password>@<host>:5432/<database>

# JWT
SECRET_KEY=<long-random-secret>
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_DAYS=7

# LLM providers
groq_api_key=<groq-api-key>
GEMINI_API_KEY=<gemini-api-key>
OPEN_ROUTER_API_KEY=<openrouter-api-key>

# Web search
SERPER_API_KEY=<serper-api-key>

# LangSmith tracing
LANGSMITH_API_KEY=<langsmith-api-key>
LANGSMITH_PROJECT=<project-name>
```

Configuration notes:

- The primary model is Groq (`openai/gpt-oss-120b`), followed by Gemini
  (`gemini-3.5-flash-lite`) and OpenRouter
  (`nvidia/nemotron-3.5-lightning:free`) as fallbacks.
- The Groq key is read from the lowercase variable `groq_api_key`.
- The Gemini key is read in code, while the chat model is constructed without
  an explicit `api_key`; the provider integration must be able to discover its
  key from the process environment.
- `SERPER_API_KEY` is consumed by the LangChain Serper wrapper.
- `main.py` enables LangSmith tracing and constructs a client that calls
  `list_projects()` during application import. Configure LangSmith access and
  network connectivity, or adjust that initialization if running without it.
- The app uses Ollama's `nomic-embed-text` for embeddings; this is a local model,
  not an entry in `requirements.txt`.
- Use distinct least-privilege application and administrative PostgreSQL
  credentials where possible. The admin connection is used to create tables.

## Run locally

The following commands use PowerShell from the repository root.

1. Create and activate a virtual environment:

   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install Python dependencies:

   ```powershell
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

3. Configure PostgreSQL, model-provider credentials, Serper, and LangSmith in
   `.env`.

4. Start Ollama and make the embedding model available:

   ```powershell
   ollama pull nomic-embed-text
   ```

   Keep the Ollama service running while the application is running.

5. Build the React frontend when using the sibling frontend project:

   ```powershell
   Push-Location ..\orbit-bioloy-tutor_front_end
   npm run build
   Pop-Location
   ```

   The backend can also use a custom built frontend directory by setting
   `FRONTEND_DIST` to its absolute path.

6. Start the API and browser UI:

   ```powershell
   python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
   ```

7. Open [http://127.0.0.1:8000](http://127.0.0.1:8000). FastAPI's interactive
   API documentation is available at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

The root endpoint serves the built frontend selected by `FRONTEND_DIST`, then
`front-end/dist`, then the sibling `orbit-bioloy-tutor_front_end/dist` when
available. It falls back to `ui/index.html` if no built frontend is found.

## HTTP API

All JSON request bodies use `Content-Type: application/json`. Conversation
routes require an `Authorization: Bearer <access-token>` header.

| Method | Path | Purpose | Auth |
| --- | --- | --- | --- |
| `GET` | `/` | Serve the browser UI | No |
| `POST` | `/auth/register` | Register and return access/refresh tokens | No |
| `POST` | `/auth/login` | Sign in and return access/refresh tokens | No |
| `POST` | `/auth/refresh` | Exchange a valid refresh token for a new access token | Refresh token in body |
| `POST` | `/auth/logout` | Revoke the supplied refresh-token session | Refresh token in body |
| `POST` | `/conversations` | Create a conversation | Yes |
| `GET` | `/conversations` | List the signed-in user's conversations | Yes |
| `DELETE` | `/conversations/{conversation_id}` | Delete one of the user's conversations | Yes |
| `GET` | `/conversations/{conversation_id}/messages` | Read messages in one of the user's conversations | Yes |
| `POST` | `/conversations/{conversation_id}/messages` | Save a question and stream the assistant reply | Yes |
| `GET` | `/curriculum` | List Grade 9 Biology units and topics | No |
| `GET` | `/weak-areas` | List the signed-in user's active weak areas | Yes |
| `POST` | `/weak-areas/toggle` | Activate or deactivate a weak area for the signed-in user | Yes |

Weak-area records are associated with the authenticated user's account. The
API derives the owner from the access token; clients do not send a student ID.

Example request bodies:

```json
{
  "email": "student@example.com",
  "password": "AtLeast8Chars1",
  "full_name": "Student Name"
}
```

Registration requires `email`, `password`, and `full_name`. Password validation
requires at least eight characters, one uppercase letter, and one digit.

```json
{ "title": "How do cells divide?" }
```

```json
{ "content": "Can you explain mitosis simply?" }
```

The message endpoint returns `text/event-stream`. Events use a JSON object in
the `data` field:

```text
event: status
data: {"content":"Routing..."}

event: token
data: {"content":"Mitosis is..."}
```

The UI stores tokens in browser `sessionStorage` and retries an authenticated
request once after refreshing an expired access token.

## Database and security

`database/database.py` creates the following tables at startup if they do not
already exist:

- `users` — account identity, password hash, active/verified state, and
  failed-login/lockout fields.
- `sessions` — refresh-token sessions, revocation state, and expiry.
- `conversations` — owner, title, and creation time.
- `messages` — conversation, role, content, and creation time.

Deleting a user cascades to their sessions and conversations; deleting a
conversation cascades to its messages.

Authentication uses bcrypt password hashes and JWTs. Access tokens default to
30 minutes and refresh tokens default to 7 days. After five failed password
attempts, the login service locks the account for 15 minutes. Authentication
routes have IP-based rate limits; conversation creation and message generation
also have rate limits.

Protected conversation requests validate the access token and set the
transaction-local PostgreSQL setting `app.current_user_id`. The repository does
not create PostgreSQL row-level-security policies; configure and verify the
database policies separately if they are part of your deployment's security
model.

### Database routines that must already exist

The authentication service calls the PostgreSQL routines
`register_user`, `get_user_for_login`, `create_session`, `get_valid_session`,
`revoke_session`, `increment_failed_login`, `lock_user_account`, and
`reset_login_attempts`. The application startup creates tables but does not
define these functions. Supply them through your database provisioning process
before using registration, login, refresh, or logout.

## Operations and troubleshooting

| Symptom | Likely cause / check |
| --- | --- |
| Startup cannot connect to PostgreSQL | Check `DATABASE_URL`, `ADMIN_URL`, server reachability, and database permissions. |
| Startup fails while importing AI modules | Check that `books/Biology_9.pdf`, `chart_annotations.json`, and `table_summaries.json` exist and are readable. |
| Embedding or Chroma initialization fails | Make sure Ollama is running and `nomic-embed-text` is installed; check that the process can read/write `biology_db/`. |
| Login or registration fails with a database function error | Install the required PostgreSQL routines listed above. |
| Web search returns no links | Check `SERPER_API_KEY` and the Serper service/network. |
| LLM calls fail | Check the relevant provider key, provider availability, and model access. The configured models are attempted in fallback order. |
| App import fails while initializing LangSmith | Check `LANGSMITH_API_KEY`, network access, and the `list_projects()` call in `main.py`. |
| Textbook changes do not affect answers | The existing Chroma directory is loaded as-is. Rebuild the index after backing up and removing `biology_db/`. |
| Browser cannot keep its session after closing the tab | Tokens are stored in `sessionStorage`, which is scoped to the browser tab/session. |

## Current limitations

- Exercise requests currently return a placeholder message; exercise generation
  is not implemented.
- The textbook assistant is configured for Grade 9 biology and the local
  textbook corpus.
- Chroma indexing is a startup-time side effect, not a separate command or
  background job. There is no automatic reindex when corpus files change.
- BM25 is rebuilt from the PDF on every startup, while Chroma persists locally.
- Core authentication table creation is in the app, but authentication SQL
  routines and any row-level-security policies are external database setup.
- No migration framework or dedicated reindex command is included.
