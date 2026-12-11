# OpsPulse

OpsPulse is an AD331 enterprise IT operations assistant backed by FastAPI, Redis Stack, local MiniLM embeddings, OpenAI, and Langfuse. Its operations cockpit shares the FastAPI origin. The application models a synthetic enterprise and read-only simulated operational services.

Run the local stack with `docker compose up --build -d`. Supply project-scoped provider credentials in the ignored `.env`; see `.env.example`. Compose binds the app to loopback on port 8020 and keeps the cache service on a private network.
