# Private RAG Assistant
### A Fully Local and Privacy-First Document Intelligence System

**Project Status:** Initial Prototype (Version 0.1)  
**Project Type:** Private, locally hosted Retrieval-Augmented Generation (RAG) system  
**Primary Goal:** Build an AI-powered assistant that can understand, search, and answer questions using an organization's internal documents without sending private information to external services.

---

## Local web workspace

On Windows with a native Qdrant installation, run `./start-local.ps1 -QdrantDirectory 'D:\Tools\QDrant'` from PowerShell. Use the folder containing qdrant.exe and the original storage directory. The script checks local Qdrant and Ollama and starts missing services before serving the app. Quick search displays passages directly. Brief answer uses one retrieved passage with a smaller model context. Full answer uses the configured pipeline. Both show matches while generating and preserve them on timeout.

Run `.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000` from the repository root on Windows after installing requirements. Open [the workspace](http://127.0.0.1:8000/ui/) for chat, passage search and shared document management. FastAPI serves the files in `app/web` directly. No Node build is required.

See [backend setup](docs/backend-prototype.md) for Qdrant and Ollama. The index indicator checks Qdrant only. Click it to retry. Questions run independently, and refreshing clears the tab’s chat history. Uploaded documents remain in the shared collection.

## 1. Project Overview

We are building a private AI-powered document assistant that allows users to ask questions about internal company documents and receive relevant, context-aware answers.

Organizations maintain large amounts of information in PDFs, Word documents, text files, reports, policies, technical documentation, and other internal resources. Finding specific information across these documents manually can be time-consuming.

Our goal is to make this information accessible through a natural-language interface.

Instead of manually searching through multiple documents, a user should be able to ask questions such as:

- What is our company's leave policy?
- What were the key decisions made in a particular project?
- Which document describes the employee onboarding process?
- Summarize the technical requirements of a particular project.
- Compare the information in two different internal documents.
- What does our documentation say about a specific technical issue?

The system will retrieve relevant information from the uploaded documents and use it to generate an answer.

**The most important requirement is privacy.**

We intend to build and operate the entire prototype locally. Company documents, extracted text, embeddings, vector databases, questions, and generated responses must remain within the local environment.

We do not intend to depend on cloud-based AI APIs or external document-processing platforms.

---

## 2. Our Core Objectives

The initial prototype will focus on the following objectives:

1. **Private document ingestion:** Allow users to upload internal documents.
2. **Document understanding:** Extract and process text from supported file formats.
3. **Semantic search:** Find relevant information based on meaning rather than exact keyword matching.
4. **Local AI processing:** Generate embeddings and answers using locally running models.
5. **Context-aware answers:** Use retrieved document content to answer questions.
6. **Source attribution:** Show which documents and pages support an answer.
7. **Reliable responses:** Avoid inventing information when the available documents do not contain an answer.
8. **Complete local operation:** Avoid external APIs, hosted AI services, and external data transfers.

---

## 3. Privacy-First Design Philosophy

Privacy is not an optional feature of this project. It is a fundamental architectural requirement.

We want the system to operate without sending company information outside the machine or private local network on which it is running.

### 3.1 What Must Remain Local?

The following information and operations must remain within our controlled environment:

| Component | Privacy requirement |
|---|---|
| Original documents | Stored locally |
| Extracted document text | Processed locally |
| Text chunks | Stored locally |
| Embeddings | Generated locally |
| Vector database | Hosted locally |
| User questions | Processed locally |
| LLM inference | Performed locally |
| Generated answers | Produced locally |
| Conversation history | Stored locally, if enabled |
| Application logs | Stored locally |

### 3.2 What We Will NOT Use

The prototype must not depend on:

- OpenAI API or other hosted LLM APIs.
- Google Gemini API or other cloud AI APIs.
- Anthropic Claude API.
- Cloud-based embedding services.
- Pinecone or other externally hosted vector databases.
- Third-party document-processing APIs.
- External cloud storage for company documents.
- External analytics or telemetry services that collect project data.
- External authentication services for the initial single-user prototype.

We will also avoid sending document content, prompts, embeddings, or user questions to external services for debugging or monitoring.

### 3.3 Important Clarification About Open-Source Software

We may use open-source software such as Python libraries, Ollama, and Qdrant.

These are software components that can be installed and executed locally. Using them does not inherently mean that our documents are being sent to their developers or hosted services.

However, we must configure the system carefully:

- Run all inference locally.
- Disable unnecessary telemetry and analytics.
- Avoid cloud-backed integrations.
- Do not expose internal services to the public internet.
- Prevent accidental external requests.
- Pin and review software dependencies.
- Download required models and packages through a controlled setup process.

**Our privacy principle: Local software is acceptable. External processing of private company data is not.**

For the strictest privacy configuration, the machine can be provisioned with dependencies and model files in advance and subsequently operated without internet access.

---

## 4. What Is RAG?

RAG stands for **Retrieval-Augmented Generation**.

It combines two capabilities:

1. Information retrieval: Finding relevant information from a collection of documents.
2. Language generation: Using an AI model to produce a readable answer based on that information.

A traditional language model may not know anything about our company's internal documents.

RAG solves this by retrieving relevant document sections and providing them to the language model as context before generating an answer.

### 4.1 How Our RAG System Will Work

The system will have two primary workflows.

**A. Document ingestion**

When a document is uploaded:

1. The document is loaded from local storage.
2. Text is extracted.
3. The extracted text is divided into smaller sections called chunks.
4. Each chunk is converted into a numerical representation called an embedding.
5. The embeddings and associated metadata are stored in a local vector database.

**B. Question answering**

When a user asks a question:

1. The question is converted into an embedding locally.
2. The vector database searches for semantically relevant document chunks.
3. The most relevant chunks are retrieved.
4. The retrieved information is passed to the locally running language model.
5. The model generates an answer based on the retrieved information.
6. The application displays the answer along with its supporting document references.

### 4.2 System Architecture

```text
              LOCAL USER INTERFACE
                       |
                       v
                User Question
                       |
                       v
             Local Embedding Model
                       |
                       v
              Local Vector Database
                  (Qdrant)
                       |
                       v
              Relevant Document
                    Chunks
                       |
                       v
              Local Language Model
                   (Ollama)
                       |
                       v
               Generated Answer
                       |
                       v
             Answer + Source Citations
```

Document ingestion happens separately:

```text
       Local PDF / DOCX / TXT Files
                       |
                       v
              Document Extraction
                       |
                       v
                 Text Chunking
                       |
                       v
             Local Embedding Model
                       |
                       v
              Local Vector Database
```

All components are intended to run locally.

---

## 5. Proposed Technology Stack

The following is our initial technology proposal. We can revise individual components as we develop the prototype.

| Component | Proposed technology | Purpose |
|---|---|---|
| Programming language | Python | Main application development |
| User interface | Streamlit | Simple local web interface |
| Backend | Python initially, FastAPI if needed | Application logic and APIs |
| PDF extraction | PyMuPDF | Extract PDF text and page information |
| DOCX extraction | python-docx | Extract Word document content |
| Text processing | Custom Python modules | Cleaning and chunking |
| Embedding model | Sentence Transformers | Local text embeddings |
| Vector database | Qdrant | Local semantic search |
| LLM runtime | Ollama | Run language models locally |
| Model inference | Local LLM | Generate grounded answers |
| Testing | pytest | Test individual components |

### Why These Technologies?

**Python**

Python has a mature ecosystem for document processing, machine learning, embeddings, and AI applications.

**Streamlit**

It allows us to build a simple interface quickly without spending too much time on frontend development.

**PyMuPDF and python-docx**

These libraries allow us to extract document contents without depending on external document-processing services.

**Sentence Transformers**

We can use locally downloaded embedding models to convert text into numerical vectors.

**Qdrant**

Qdrant will store embeddings and support similarity searches. We will run it locally rather than using a hosted database service.

**Ollama**

Ollama provides a convenient way to download and run language models locally.

---

## 6. Initial Prototype Features

Our first version will deliberately remain small.

### Features Included in Version 0.1

- Upload PDF documents.
- Upload DOCX documents.
- Upload TXT documents.
- Extract text from documents.
- Preserve document names and page metadata.
- Split documents into manageable chunks.
- Generate embeddings locally.
- Store embeddings in a local Qdrant database.
- Ask questions through a simple interface.
- Retrieve relevant document sections.
- Generate answers using a locally running LLM.
- Display document names and page references.
- Handle questions for which no supporting information is found.

### Features Not Included Initially

The following features are outside the scope of Version 0.1:

- Multi-user authentication.
- Role-based access control.
- Enterprise-wide deployment.
- Distributed processing.
- Multi-server architecture.
- Real-time collaboration.
- Complex document permission management.
- Advanced OCR for scanned documents.
- Image, audio, and video understanding.
- Autonomous agents.
- Integration with Slack, Microsoft Teams, Google Drive, or other external services.
- Cloud deployment.

We may consider these features in future versions, but they should not distract us from building a reliable core RAG system.

---

## 7. Proposed Project Structure

We will organize the project into independent modules so that each component can be developed and tested separately.

```text
private-rag/
│
├── app/
│   ├── main.py
│   ├── ui.py
│   └── config.py
│
├── ingestion/
│   ├── loader.py
│   ├── extractor.py
│   ├── chunker.py
│   └── embedder.py
│
├── retrieval/
│   ├── vector_store.py
│   └── retriever.py
│
├── generation/
│   ├── llm.py
│   └── prompts.py
│
├── evaluation/
│   └── evaluate.py
│
├── data/
│   └── uploads/
│
├── tests/
│
├── requirements.txt
├── README.md
└── .gitignore
```

### Module Responsibilities

| Module | Responsibility |
|---|---|
| app/ | User interface and application configuration |
| ingestion/ | Loading, extracting, chunking, and embedding documents |
| retrieval/ | Searching and retrieving relevant document chunks |
| generation/ | Communicating with the local LLM and constructing prompts |
| evaluation/ | Testing retrieval quality and answer reliability |
| data/ | Local document storage and application data |
| tests/ | Automated tests |

---

## 8. Development Roadmap

We will build the system incrementally.

### Milestone 1: Project Setup

- Create the project repository.
- Set up the Python environment.
- Install required dependencies.
- Create the initial project structure.
- Configure local application settings.

### Milestone 2: Document Upload and Extraction

- Implement PDF upload.
- Implement DOCX upload.
- Implement TXT upload.
- Extract text from each format.
- Preserve document metadata and page numbers.

### Milestone 3: Text Chunking

- Divide extracted text into smaller chunks.
- Implement configurable chunk sizes.
- Implement overlapping chunks.
- Preserve source document and page metadata.

### Milestone 4: Local Embeddings

- Select an appropriate embedding model.
- Download and configure it locally.
- Generate embeddings for document chunks.
- Test embedding generation.

### Milestone 5: Local Vector Database

- Install and configure Qdrant locally.
- Create a collection.
- Store embeddings and metadata.
- Implement semantic similarity search.

### Milestone 6: Local LLM Integration

- Install and configure Ollama.
- Select a suitable local language model.
- Test local inference.
- Connect retrieved document chunks to the LLM.

### Milestone 7: Question Answering

- Build the question-answering pipeline.
- Retrieve relevant chunks.
- Construct context-aware prompts.
- Generate answers.
- Display source documents and page references.

### Milestone 8: Testing and Evaluation

- Test different document types.
- Test questions requiring information from multiple documents.
- Test questions with no answer in the document collection.
- Evaluate retrieval relevance.
- Check whether answers are supported by retrieved sources.
- Test that the application works without an internet connection after setup.

---

## 9. Reliability and Answer Quality

A major objective is to ensure that the assistant does not simply generate plausible-sounding answers.

It should answer based on the information retrieved from our documents.

We will follow these principles:

1. Answers must be grounded in retrieved document content.
2. The assistant should not invent company policies, facts, or procedures.
3. If the available documents do not contain sufficient information, it should explicitly say so.
4. Relevant document names and page numbers should be displayed.
5. Retrieval results should be inspectable for debugging.
6. We should test the system against questions with known answers.

For example:

**User:** What is our company's annual leave entitlement?

**Expected behaviour:** The system searches the available documents, retrieves the relevant policy section, and answers using that information with a source reference.

If the policy is not present, the assistant should respond that it could not find sufficient supporting information rather than guessing.

---

## 10. Security Considerations

Even though this is only a prototype, we should establish good security practices from the beginning.

- Keep uploaded documents outside the public web directory.
- Do not commit private documents, embeddings, databases, or model files to GitHub.
- Add sensitive data directories to `.gitignore`.
- Keep configuration and secrets out of source control.
- Bind local services to localhost unless network access is explicitly required.
- Do not expose Qdrant or Ollama ports publicly.
- Disable unnecessary telemetry.
- Avoid logging document contents or sensitive prompts.
- Validate uploaded file types and sizes.
- Treat uploaded documents as untrusted input.
- Do not execute instructions or code found inside uploaded documents.
- Keep dependencies and model downloads controlled and reviewed.

**Important:** Local execution reduces external exposure, but it does not automatically guarantee security. Access to the machine, operating-system permissions, backups, malware, and network configuration still matter.

---

## 11. Initial Definition of Done

Version 0.1 will be considered successful when we can:

1. Start the application locally.
2. Upload multiple PDF, DOCX, and TXT documents.
3. Extract and process their contents.
4. Generate and store embeddings locally.
5. Ask natural-language questions about the uploaded documents.
6. Retrieve relevant information from multiple documents.
7. Generate answers using a local language model.
8. Display supporting document names and page numbers.
9. Correctly admit when an answer cannot be found.
10. Demonstrate that the complete question-answering workflow works without an internet connection after all required software and models have been installed.

---

## 12. Future Possibilities

Once the initial prototype works reliably, we can consider expanding it into a more capable private document intelligence platform.

Potential future additions include:

- Support for Excel, PowerPoint, HTML, and scanned PDFs.
- OCR for image-based documents.
- Better semantic and hybrid search.
- Reranking retrieved results.
- Conversation history.
- Document collections and categorization.
- Multiple local users.
- User authentication and permissions.
- Document-level access control.
- Administrative dashboard.
- Better evaluation and benchmarking.
- Larger local models.
- Deployment on an internally managed server.
- Internal-network access without public cloud dependencies.

These are future possibilities, not requirements for the first prototype.

---

## 13. Our Guiding Principle

We are not trying to build another chatbot that depends on sending company information to an external AI provider.

We are building a locally operated document intelligence system that makes internal knowledge easier to access while keeping control of company information within our own environment.

Every major architectural decision should be evaluated against three questions:

1. Does this improve the usefulness or reliability of the system?
2. Can we run this component locally?
3. Does this introduce an unnecessary external dependency or privacy risk?

If a feature compromises our privacy requirements, we should reconsider its implementation.

**Build locally. Process privately. Retrieve accurately. Answer responsibly.**

---

*This README describes the initial project direction and Version 0.1 scope. Technology choices may evolve during development, but the local-first and privacy-first requirements are foundational constraints.*
## Workspace access

Open /ui/ and choose the role assigned to your account. To provision a named local account, run `.venv\Scripts\python.exe -m app.access USERNAME "Student/Researcher"` on the backend host. The other role names are Admin and Employee. Password entry is interactive.

Administrators select an upload destination, assign documents to collections, share individual documents with all students, and decide individual access requests from their dashboard. Employees can query all three collections. Students see document titles so they can request access. Approval applies to the requesting account. Existing filenames containing “manual” or “discipline” initially appear under HR & MM manuals. Other legacy files start under Annual reports and can be reclassified.

The frontend uses locally served assets. Retrieval and generation require the local backend, Qdrant and Ollama. The manuals and research collections use the shared retriever until their respective adapters are registered. Every generated answer uses passages filtered to the selected collection and account.
