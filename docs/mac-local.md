# Running the configured Mac workspace

Double-click `start-mac.command` in Finder and leave the Terminal window open. Alternatively, from the project root run `./start-mac.command`. If it is already running, open the site directly. Use Control-C in its Terminal to stop the launcher and its services.

- Sign in at http://127.0.0.1:8000/ui/login.html
- Check service health at http://127.0.0.1:8000/health
- Explore API requests at http://127.0.0.1:8000/docs after signing in with the same hostname.
- On this Mac, read the three local role, username and password combinations in `data/mac-local/accounts.txt`. Keep this private. Use Admin for uploads and pipeline selection. Employee can query all the samples. Student/Researcher has access to Study One and can request access to other documents.

## Test the website

1. Sign in as Admin and click New chat. Change the collection beside the question to Research papers. The Upload to menu is a separate setting.
2. Expand Sources. Select only Study One.pdf and ask “What was the trial temperature?” Expect 19°C and page 1.
3. Select only Study Two.pdf and repeat. Expect 42°C and page 1.
4. Select all, switch to Full answer and ask “Compare the trial temperatures in Study One and Study Two. Give each value with the paper name.”
5. Try Annual reports with Alpha.pdf and Beta.pdf. Ask “What is the calibration code?” Expect ALPHA-417 and BETA-892 respectively. Try Standard, Shared retriever and both LangChain pipelines.
6. Try HR & MM manuals with Sample Manual.pdf. Ask “Where is the emergency equipment locker?” Expect Cabinet K-47.

## Local setup

This launcher uses the existing Python virtual environment, local Ollama models and the native Apple Silicon Qdrant 1.20.3 binary installed under `data/mac-local/bin`. The launcher is for this configured checkout. Git clones omit all local runtime files and accounts. Docker is unnecessary for this setup.

FastAPI listens on 8000, Qdrant on 16333 and 16334, and Ollama on 11434, all on loopback. Storage, uploads and SQLite metadata live under `data/mac-local`. The existing Docker collection is separate. Keep this directory and .env out of Git. Stop the launcher before switching branches.

The CPU profile uses qwen3:0.6b for generation. Use `LLM_MODEL=another-installed-local-tag ./start-mac.command` for a different installed generator. Keep nomic-embed-text for the shared 768-dimensional index. The separate LangChain collections use qwen3-embedding:0.6b and bge-m3. They include the two example annual reports. New web uploads go to the shared index and do not automatically populate the LangChain collections. Use the default pipeline for new uploads. Choose Research papers for managed research PDFs.

This is a development environment. Check the evidence before relying on a generated answer. The small model can add unsupported explanations.
