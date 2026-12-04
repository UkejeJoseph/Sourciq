# Deployment of this imported copy

Frontend: Vercel. Backend: Render using the root render.yaml. Upstream source and attribution: UPSTREAM.md.

Configure backend: https://dashboard.render.com/blueprint/new?repo=https://github.com/UkejeJoseph/Sourciq

Sign in to Render with GitHub, select the repository and supply all sync:false fields in Render. This blueprint does not include credentials or provision a working database/vector index/AI account. Automatic deploys are off. Free web services sleep when idle; durable storage must be external. No paid services have been ordered. This file being present does not mean the backend is deployed.

After backend deployment, set VITE_API_BASE_URL to its actual public URL and VITE_GOOGLE_CLIENT_ID to your own OAuth client ID in Vercel, then redeploy. Register the Vercel origin with Google OAuth and in backend ALLOWED_ORIGINS. Optional tracing: set your own LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_BASE_URL in Render.

Create the database schema using database/migrations/001_initial.sql and database/migrations/002_users.sql, then index your own documentation using the ingestion instructions. The Pinecone index must match the configured dimensions (default 1024) and sparse/dense query settings.
