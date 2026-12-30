# IntelliHire – AI-Powered Recruitment & Assessment Platform

IntelliHire brings job applications, interview scheduling and written assessments into a single workflow for candidates and recruiters. This final-year project combines resume analysis, semantic matching, local video transcription and optional AI assistance. **Recruiters make the hiring decisions.**

## Overview

Recruiters often review resumes, job requirements, and candidate introductions in separate tools. IntelliHire brings those materials into one workflow and presents extracted evidence with score explanations and freshness status. It is a decision-support project, not a validated predictor of job performance or a replacement for human review.

### Key features

- Candidate and recruiter registration, login, role checks, and ownership-scoped access.
- Recruiter job creation and candidate job discovery/application tracking.
- PDF and DOCX resume extraction, structured resume/JD analysis, and skill evidence.
- ATS evidence scoring and Sentence Transformers semantic resume–job matching.
- Optional video introduction upload, local faster-whisper transcription, timestamped transcript intelligence, and recruiter-facing video evidence scoring.
- Versioned unified evaluations and ranking based on current saved evaluations.
- Optional recruiter evidence Q&A and candidate interview-practice question generation through an OpenAI-compatible provider.
- Interview scheduling, timed written assessments, objective scoring, provider-assisted short-answer grading and advisory browser events.

### Candidate workflow

Register or log in, upload a resume, review available analysis, browse jobs, submit an application, optionally add a video introduction, track application status, and generate interview-practice questions for an application. Accept an interview invitation and complete the timed written assessment during the scheduled window. Preparation material is session-scoped and is not a hiring score.

### Recruiter workflow

Register or log in, create and manage jobs, review applications for owned jobs, inspect resume/matching/video evidence, generate or retrieve saved evaluations, review eligible rankings, update application status, and ask job-scoped questions about retrieved evidence. Shortlist a candidate to trigger automatic scheduling, then review submitted answers, grades and advisory monitoring events.

### Architecture

```text
Streamlit candidate/recruiter UI
               │ authenticated HTTP requests
               ▼
FastAPI routes ─ SQLAlchemy ─ PostgreSQL
     │                 │
     ├─ PDF/DOCX extraction and structured analysis
     ├─ ATS scoring and Sentence Transformers matching
     ├─ FFmpeg/FFprobe + local faster-whisper processing
     ├─ Interview scheduling, written assessments, grading and monitoring
     └─ Optional OpenAI-compatible generative AI provider
```

| Layer | Main technologies |
|---|---|
| Frontend | Streamlit |
| API | FastAPI, Pydantic, Uvicorn |
| Persistence | PostgreSQL, SQLAlchemy, Alembic |
| Resume documents | pypdf, python-docx |
| Matching | sentence-transformers (`all-MiniLM-L6-v2`), scikit-learn cosine similarity |
| Video | FFmpeg/FFprobe, faster-whisper (local CPU/int8 defaults) |
| Generative AI | Optional OpenAI-compatible chat-completions endpoint; configured on the backend |

The browser connects to Streamlit. Its Python process sends bearer-authenticated requests to FastAPI, which owns database access, private files and provider calls. Browser device checks send event metadata through Streamlit. PostgreSQL stores assessment state and results. Resume and video files live on the API filesystem.

The primary maintained test suite is in `tests/`. The supported UI is Streamlit.

## Requirements

- Python 3.12 or newer (recent local checks used Python 3.13.9; validate other versions in the target environment)
- PostgreSQL database; use a runtime role for application access and a separately controlled role for migrations
- Dependencies from `requirements.txt`, system libpq for psycopg, and Node.js 20+ for browser component tests
- FFmpeg and FFprobe for video processing
- Hugging Face access on first use of `all-MiniLM-L6-v2`, unless the model is already cached

## Install and configure

For the hosted setup, see [Deploy to Render and Streamlit Community Cloud](#deploy-to-render-and-streamlit-community-cloud). The root `requirements.txt` combines both services and the local test tools.

From the project root:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Create `.env` from `.env.example` only if `.env` does not already exist. If it exists, preserve it and add or update only the required settings. Never commit `.env` or place real credentials in `.env.example`.

Create an empty PostgreSQL database (for example, `createdb intellihire` with a local role allowed to create databases). Configure the URL with a role that owns the new schema for the initial migration. Run the [migration](#database-migration) before starting either service. Use a restricted application role with schema usage, table DML and sequence privileges afterward.

### Core settings

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL SQLAlchemy URL, for example `postgresql+psycopg://USER:PASSWORD@localhost:5432/intellihire`. |
| `JWT_SECRET_KEY` | Random secret of at least 32 bytes used to sign access tokens. Generate a unique random value in a secret manager. The sample is intentionally blank. |
| `JWT_ACCESS_TOKEN_MINUTES` | Access token lifetime in minutes, from 5 through 120; defaults to 15. |
| `INTELLIHIRE_API_HOST` | FastAPI bind address; defaults to `127.0.0.1`. |
| `INTELLIHIRE_API_PORT` | FastAPI port; defaults to `8001`. |
| `INTELLIHIRE_API_URL` | Optional complete API URL override for Streamlit. If omitted, the frontend derives it from host and port. |

The API will refuse registration and login if `JWT_SECRET_KEY` is missing or shorter than 32 bytes. Replace the former example key everywhere before upgrading. It is now rejected. Rotating keys invalidates outstanding access tokens.

## Start the application

Apply migrations as a deliberate, separately reviewed operation (see [Database migration](#database-migration)). For ordinary startup, run Uvicorn directly so starting the web process does not implicitly apply migrations. From the project root:

```bash
source .venv/bin/activate
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8001
```

The API is available at `http://127.0.0.1:8001`; OpenAPI docs are at `http://127.0.0.1:8001/docs`. `backend/run.py` currently runs `alembic upgrade head` before starting Uvicorn; do not use it as a routine or production web-server command.

In a second terminal, from the project root, start Streamlit:

```bash
streamlit run streamlit_app/app.py
```

The UI is available at `http://localhost:8501`. `streamlit_app/app_corrected.py` and `streamlit_app/app_FIXED.py` are compatibility entrypoints that delegate to the same authenticated interface. Configure `INTELLIHIRE_API_URL` for a non-local backend; do not expose the API publicly without TLS and appropriate access controls.

## Existing accounts

Existing users receive no default password. An administrator can issue a one-time setup token for an existing user with a supported `recruiter` or `candidate` role:

```bash
cd backend
python -m app.setup_tokens --email user@example.com
```

The command prints the one-time token to the local terminal; deliver it to that account owner securely. The token expires after 24 hours by default (configurable up to 72 hours) and can be used once. An administrator must resolve unsupported legacy roles before those accounts can sign in.

## Database migration

**Production warning:** take a verified backup and confirm the target database identity before applying any migration. A historical root revision was edited while retaining its revision ID. Databases already stamped at that revision will not rerun its edited body; a fresh installation follows the current explicit baseline. The same Alembic revision identifier therefore does not guarantee identical physical schemas for older installations. Existing databases require physical-schema inspection and a separately reviewed adoption decision. Do not automatically stamp, repair, upgrade, or downgrade an existing deployment based only on this README.

The migrations add nullable password hashes, case-insensitive email uniqueness, duplicate-application and one-resume-per-candidate constraints, authentication token tables, and nullable JSONB analysis fields on jobs and resumes. Existing records remain intact; structured analysis is generated lazily for older rows when requested. The Phase 2 migration checks for conflicting existing data before adding uniqueness constraints and stops without changing rows if conflicts exist. Review and explicitly resolve any reported duplicates before rerunning it.

To apply manually:

```bash
source .venv/bin/activate
python -m alembic -c backend/alembic.ini upgrade head
```

Apply migrations forward with Alembic. The Phase 2 integrity migration is deliberately non-destructive and stops if existing data conflicts with a new constraint. Phase 5.2 and Phase 6.1 migrations provide downgrades that remove only their newly added metadata columns or video-introduction table. A Phase 6.1 downgrade drops its database records but leaves private media files on disk, so back up and confirm retention requirements before downgrading.

## Tests

Tests require the dedicated PostgreSQL database `intellihire_functional_test`. Never point `TEST_DATABASE_URL` at a development, production, or legacy database. The fixture verifies the configured database name and connected PostgreSQL server identity before creating its schema. Keep test credentials in a local test environment and out of deployment secrets.

```bash
# Once, on the local test server
createdb intellihire_functional_test
# Set TEST_DATABASE_URL in the ignored .env before running
INTELLIHIRE_RAG_API_KEY='' python -m pytest -q
node --test tests/proctoring.test.mjs
```

Use a PostgreSQL TCP URL with the exact database name above. The fixture verifies the connected database and server before schema creation and rolls back test transactions. The default run skips eight migration cases. For full coverage, provision an isolated test cluster with an additional empty administrative database named `intellihire_migration_test_admin`. Export `MIGRATION_TEST_DATABASE_URL` for a test-only role with database creation rights, `MIGRATION_TEST_ALLOWED_SERVERS` with its exact host and port (for example `127.0.0.1:5432`), and `RUN_MIGRATION_TESTS=1`. Repeat pytest. These tests create and drop disposable databases. Keep administrative credentials out of the application environment.

## Security and data handling notes

- Passwords are stored as salted scrypt hashes. Tokens are signed JWTs with short expirations and persistent logout revocation.
- New registrations can select only recruiter or candidate roles. API permissions use the authenticated account ID; legacy client-supplied IDs are ignored or rejected when they conflict.
- Existing account password setup uses expiring one-time tokens; no default passwords are assigned.
- Candidate resumes are size-limited, restricted to PDF/DOCX, stored under unique server-generated names, and served only to the owning candidate or a recruiter with an application to that candidate's resume.
- PDF extraction is limited to 100 pages and DOCX expansion to 25 MiB; extracted text is capped at 250,000 characters. Scanned PDFs are identified and reported as requiring OCR; OCR is not run by this application.
- Resume/JD structured analysis is rule-based and stores evidence snippets with each extracted skill or record. Legacy upload and job endpoints remain available; analysis is retrieved from `GET /resumes/{candidate_id}/analysis` and `GET /jobs/{job_id}/analysis`.
- The existing MiniLM model is loaded lazily and shared by the existing semantic section analyzer and matcher; Phase 3 structured extraction does not load another model.
- Resume upload storage is excluded from Git. Existing uploaded files are not removed when a candidate uploads a replacement.
- Legacy ATS and semantic scoring formulas remain available through the legacy analysis route; Phase 5 adds an evidence-backed ATS score without rewriting that route.

## Phase 4: Semantic resume–job matching

Phase 4 adds explainable matching alongside the existing application scoring. The matching service uses the shared, lazily loaded `all-MiniLM-L6-v2` model for candidate and job text. It creates text from structured resume and JD fields, excludes contact details and other irrelevant personal data, handles long sections in bounded chunks, then compares normalized vectors with cosine similarity. Semantic similarity is a text similarity measure, not an ATS score or probability of selection.

Skill coverage is calculated separately. JD skills count as mandatory or preferred only when structured JD analysis classifies them that way. Ambiguous mentions remain unclassified. Candidate and JD evidence are retained in the result; a resume mention does not establish proficiency. Coverage is matched requirements divided by classified requirements, expressed from 0 to 100. If a class has no classified requirements, its coverage is 0 and the result carries a warning.

Results live in the additive `matching_results` table, with one row per application, source fingerprint, model identifier, timestamp, evidence, and warnings. A repeated POST returns the saved result while inputs and model are unchanged; `?force=true` recalculates. GET reports stale results without recalculating. Existing ATS, combined-score, and legacy semantic-score columns and formulas are unchanged.

Authenticated endpoints (recruiters are scoped to their own jobs; candidates to their own applications):

- `POST /applications/{application_id}/match` generates a result or returns a current saved result. Add `?force=true` to recalculate.
- `GET /applications/{application_id}/match` retrieves a saved result and reports whether the source has changed.
- Existing `GET /applications/{application_id}/analysis` remains the legacy scoring endpoint.

The Phase 4 revision adds the matching table and indexes. Follow the [migration instructions](#database-migration) for the full schema and use only `intellihire_functional_test` for the [functional tests](#tests).

## Phase 5: ATS and candidate scoring

Phase 5 adds a separate versioned candidate score. It does not change the Phase 4 matching formula or the legacy `GET /applications/{application_id}/analysis` response and 50/50 legacy score storage.

### ATS score methodology

The Phase 5 ATS score uses Phase 4’s evidence-backed skill matcher and measurable resume evidence. Its default internal component weights are:

| ATS component | Weight | Method |
|---|---:|---|
| Mandatory skill evidence | 40% | Matched confidently required skills divided by classified required skills; aliases are canonicalized and evidence is retained. |
| Relevant keywords | 20% | Unique catalog-backed technical skills and recognized software-engineering concepts evidenced in both the JD and structured professional resume content. |
| Experience and project relevance | 20% | Structured work, internship, and project records compared with the role terms; source types remain distinct. |
| Resume structure | 10% | Presence of professional summary, technical skills, work experience, projects, and education sections. This measures extracted section coverage, not visual format. |
| Education/certification | 10% | Text evidence against education or certification requirements explicitly stated in the JD. Omitted when the JD has no such requirement. |

Unavailable components are omitted and the remaining ATS weights are renormalized. Education/certification is evaluated only when required by the JD and resume evidence is available. Resume structure alone cannot produce an ATS job-match score without an evaluable job-specific criterion. ATS results are bounded from 0 to 100 and do not guarantee that an employer’s ATS will accept a resume. Extraction warnings are retained with the component breakdown.

### Candidate Match Score

The default overall weights are ATS 30%, Phase 4 semantic similarity 30%, mandatory skill coverage 25%, preferred skill coverage 10%, and experience relevance 5%. The formula is the weighted mean of the available components. Missing or unevaluable components are excluded from the denominator; remaining weights are renormalized, and both unavailable component names and their warnings are returned. If the JD has no mandatory or preferred skills, that component is unavailable rather than fabricated as 0 or 100. A very incomplete JD produces an `incomplete` or `partial` analysis status and a warning.

Weights can be centrally configured without editing code using `INTELLIHIRE_SCORE_WEIGHTS` and `INTELLIHIRE_ATS_WEIGHTS`, each as a JSON object with exactly the component keys shown in the API model/config. Values must be finite, non-negative numbers, and at least one weight must be positive. Phase 5.1 defaults `INTELLIHIRE_SCORING_VERSION` to `1.1`; set it explicitly only when deploying a deliberate version. Weight, stopword, and version values are included in source fingerprints; a stale result is recalculated on POST. Scores are unique per application and scoring version, so bump the version to retain older version results as separate history.

Experience relevance compares unique job terms with extracted responsibilities, technologies, and project descriptions. Employment receives the full source weight, internships a lower weight, and projects a lower supporting-evidence weight; projects are not counted as employment. Explicit month-level employment/internship dates may contribute to a stated minimum-years criterion. Year-only or missing dates are not converted into a duration, overlapping date ranges are merged, and duration is omitted when it cannot be evaluated. Academic and personal project subtype is not inferred when extraction did not identify it.

Authenticated scoring endpoints use the same owner scoping as matching:

- `POST /applications/{application_id}/score` generates a score, reuses current Phase 4 matching when possible, and persists one result per application/scoring version. `?force=true` recomputes matching and scoring.
- `GET /applications/{application_id}/score` retrieves the latest saved version and marks it stale when source fingerprints or scoring version/configuration differ.

The additive `candidate_scores` migration stores component values, weights, contributions, ATS and experience breakdowns, strengths, skill gaps, evidence, warnings, source fingerprint, version, and timestamps. Apply with `cd backend && alembic upgrade head`. The recruiter dashboard labels the overall value as an AI-generated decision-support metric, displays its evidence and limitations, and makes clear that it is not a hiring probability or final decision.

## Phase 5.1: scoring quality and evidence

Phase 5.1 keeps the Phase 5 overall weights and Phase 4 matching formula. It improves the signal quality and traceability of the existing ATS score:

- ATS relevant-keyword coverage counts unique catalog-backed technical skills and recognized software-engineering concepts appearing in both job evidence and professional resume evidence. Generic words such as “analysis”, “application”, “work”, “development”, “experience”, “responsibilities”, “project”, and “skills” do not earn keyword credit. A JD-only term earns no numerator credit. Each credited term carries its canonical name, original spelling, category, and resume/JD excerpts.
- JD requirement extraction recognizes mandatory and preferred language in headings, bullets, and local sentence context. It supports phrases such as “must have”, “essential qualifications”, “candidates should have”, “proficiency in”, “nice to have”, “bonus skills”, and “advantageous”. Skills with no clear requirement cue remain mentioned/unclassified and produce a warning. Classification evidence and a confidence value are stored with the structured JD analysis.
- ATS subcomponent details now include configured and effective weights, point contribution, evidence, explanation, availability, and an unavailability reason. ATS structure checks summary, skills, work history, projects, and education sections. Structure alone cannot produce an ATS job-match score when no job-specific relevance criterion is available.
- Overall candidate-score weights remain ATS 30%, semantic similarity 30%, mandatory coverage 25%, preferred coverage 10%, and experience relevance 5%. Unavailable components remain out of the denominator; effective weights, point contributions, and specific unavailability reasons are stored in the score evidence. Project evidence remains distinct from employment.
- The scoring algorithm version defaults to `1.1`. The existing `(application_id, scoring_version)` uniqueness rule preserves prior `1.0` scores as history; no table or data migration is needed. The source fingerprint includes the configured stopword set and score settings, so changed inputs/configuration make a result stale.
- The recruiter dashboard renders labeled score and ATS component tables, evidence excerpts, explanations, strengths, gaps, verification items, and warnings instead of raw JSON panels. Unavailable components are explicitly labeled. Scores remain decision-support metrics, not hiring probabilities or automatic decisions.

`INTELLIHIRE_SCORING_STOPWORDS` optionally overrides the generic-word filter as a JSON list, for example `["analysis","application"]`. The list is included in the scoring fingerprint. Use the same scoring configuration across backend instances to keep results reproducible.

No additive database migration was required: the existing score record stores ATS breakdown, evidence, warnings, scoring version, and source fingerprint in JSON fields. Existing score rows remain unchanged. Run the maintained pytest suite using the dedicated `TEST_DATABASE_URL` described in the Testing section; do not point it at the development database.

## Phase 5.2: analysis versioning and data integrity

Resume and JD analysis documents now carry their analyzer/catalog versions and a fingerprint of the source text analyzed. Matching records persist source fingerprints plus the resume/JD analyzer, skill catalog, skill-matching, semantic-matching, matching algorithm, and embedding-model versions. Candidate score rows persist the related versions plus ATS and candidate-scoring versions. The matching fingerprint depends on resume/JD sources and matching algorithms; the scoring fingerprint additionally depends on the matching result, scoring algorithms, configuration, and weights. An unrelated scoring-only version change does not invalidate a semantic matching result.

Legacy analysis documents with missing or outdated versions are reported stale. Matching generation requires current source analyses so old structured data cannot silently produce a seemingly current result. Recruiters can explicitly reanalyze their own jobs with `POST /jobs/{job_id}/analysis/reanalyze`; candidates can explicitly refresh their own resume analysis with `POST /resumes/{candidate_id}/analysis/reanalyze`. Reanalysis updates only the structured analysis, preserves the source job description/resume file, and leaves saved matching and scoring rows in place. Their fingerprints then indicate stale results until refreshed.

Matching responses include requirement counts, matched counts, availability flags, and nullable coverage views. When a requirement category has no explicitly classified skills, it is `not available`; if requirements exist but none match, the coverage is a genuine `0%`; partial and full coverage retain the calculated percentage. Ordinary JD technology mentions remain unclassified.

The additive, reversible `20261118_phase52_versions` migration adds `version_metadata` JSONB to matching and candidate score rows. Apply with `cd backend && alembic upgrade head`. The existing score weights and Phase 4 cosine formula are unchanged. Old records receive empty version metadata and are reported stale; they are not deleted or backfilled.

## Phase 6.1: video introductions and local transcription

Candidates can upload one active introduction video for each of their own applications. MP4 and MOV containers are inspected with FFprobe, uploads are limited to five minutes and a configurable 100 MiB by default, and the backend streams the file to a private storage directory under a random server-generated name. The API never returns its storage reference or absolute path. Replacing or removing an active video deactivates the previous record; previous media remains private in storage to preserve history.

Install FFmpeg and FFprobe on macOS with Homebrew:

```bash
brew install ffmpeg
ffmpeg -version
ffprobe -version
```

Install the Python transcription dependency from the project requirements:

```bash
python -m pip install -r requirements.txt
```

Phase 6.1 uses `faster-whisper` for local transcription. Its model is loaded lazily on the first processing request and reused; application startup and ordinary tests do not download a model. The default is the `base` model on CPU with `int8` compute. On the first actual transcription, faster-whisper may download that model to its normal local cache. Set `INTELLIHIRE_WHISPER_MODEL_DIR` to control the cache location. You can configure `INTELLIHIRE_WHISPER_MODEL`, `INTELLIHIRE_WHISPER_DEVICE`, and `INTELLIHIRE_WHISPER_COMPUTE_TYPE`. No candidate recording is sent to an external transcription service.

Relevant environment settings (also listed in `.env.example`):

```dotenv
INTELLIHIRE_MAX_VIDEO_BYTES=104857600
INTELLIHIRE_VIDEO_STORAGE_DIR=uploads/videos
INTELLIHIRE_FFMPEG_PATH=ffmpeg
INTELLIHIRE_FFPROBE_PATH=ffprobe
INTELLIHIRE_WHISPER_MODEL=base
INTELLIHIRE_WHISPER_DEVICE=cpu
INTELLIHIRE_WHISPER_COMPUTE_TYPE=int8
```

Apply the additive video-record migration with `cd backend && alembic upgrade head`. The authenticated endpoints are:

- `POST /applications/{application_id}/video` — candidate uploads or replaces their video; multipart field name is `file`.
- `GET /applications/{application_id}/video` — recruiter or candidate retrieves authorized metadata and processing state.
- `POST /applications/{application_id}/video/process` — candidate starts audio extraction and local transcription. Completed results are returned without duplicate processing on repeat requests.
- `GET /applications/{application_id}/video/transcript` — recruiter or candidate retrieves transcript text and timestamped segments after completion.
- `DELETE /applications/{application_id}/video` — candidate deactivates their active video. The record and file are retained privately under the project’s history-preserving upload policy.

Processing states are `uploaded`, `validating`, `extracting_audio`, `transcribing`, `completed`, and `failed`. Audio is extracted into a temporary WAV file as mono 16 kHz and cleaned up after inference. Transcription failure is visible in status and does not produce an empty successful transcript. The local model and external FFmpeg tools must be installed/configured before the process endpoint can complete. Pytest mocks the media tools and Whisper inference; it does not download or run a model. Video analysis in this phase is limited to transcription. It does not evaluate face, appearance, accent, emotion, voice, personality, or sensitive attributes and does not score candidates.

## Phase 6.2: video transcript intelligence

After a video reaches `completed` transcription status, the backend can create deterministic, evidence-linked transcript intelligence. The service uses the existing skill catalog for canonical names and aliases, the stored structured resume, the stored structured JD, transcript text, and transcript segment timestamps. It extracts direct skill/tool mentions, experience and internship statements, project discussion, responsibilities, reported outcomes, education/certifications, domain mentions, problem-solving examples, and sentences that state technical project details. Certainty describes extraction-rule confidence only; it does not describe candidate ability or claim truth.

Job relevance is based on the structured JD’s explicitly `required`, `preferred`, or `mentioned` skill buckets. Ordinary technology mentions are not promoted to requirements. Unaddressed requirements mean the short introduction did not contain a supporting mention, not that the candidate lacks the skill. If no explicit required or preferred skills exist, the corresponding coverage is unavailable. The feature produces no scores or hiring recommendations.

Resume/video comparison labels are neutral: “Consistent evidence”, “Video-only claim”, “Resume-only information”, and “Potential discrepancy requiring verification”. A difference is not a finding of dishonesty. Potential discrepancies are limited to explicit, nearby negated statements and must be reviewed with the candidate.

The `video_transcript_analyses` table stores immutable analysis versions keyed by video, relevant source fingerprint, video-intelligence version, and skill-catalog version. Fingerprints include transcript text/segments, transcription model, job-relevant resume and JD analysis fields, their source/version metadata, and analysis versions. Changes to any of those inputs mark saved analysis stale; unrelated resume fields such as contact details do not. Repeating the same analysis for identical inputs and versions reuses the saved result. Reanalysis stores a new row when relevant inputs or versions have changed and preserves historical analyses.

Authenticated endpoints:

- `POST /applications/{application_id}/video-analysis` — generate current transcript intelligence or reuse an identical saved result.
- `GET /applications/{application_id}/video-analysis` — retrieve the latest saved result with an `is_stale` flag.
- `POST /applications/{application_id}/video-analysis/reanalyze` — explicitly regenerate using current source data and analyzer versions; identical inputs are deduplicated.

Candidates can access analysis only for their own application. Recruiters can access it only for applications to their jobs. Generation requires a completed non-empty transcript and current structured resume/JD analyses; if either is absent or stale, the API returns a clear error and asks the authorized owner to generate or reanalyze that source first. The recruiter dashboard shows transcript evidence, requirement support, experience/projects, consistency findings, warnings, and verification items. The candidate dashboard continues to show their processing status and transcript, not recruiter-facing analysis.

The recruiter and candidate interfaces display this safeguard:

> Video transcript analysis identifies job-relevant information communicated by the candidate. It does not evaluate personality, appearance, confidence, or suitability as a person. Recruiters must independently verify claims and make all hiring decisions.

## Phase 6.3: Video Evidence Score

The recruiter-only Video Evidence Score is a separate, deterministic decision-support assessment. It uses the saved Phase 6.2 transcript intelligence output and its evidence excerpts; it does not run a second transcript extractor. It summarizes how much job-relevant evidence the candidate communicated in the introduction. It is not a measure of ability, personality, communication quality, suitability, hiring probability, or a hiring decision. Resume/video consistency is presented as a neutral verification aid and does not affect the score.

The initial configured component weights are required/preferred skill evidence 35%, relevant project/work examples 25%, responsibility alignment 20%, technical/domain knowledge 15%, and specific examples 5%. The JSON environment override `INTELLIHIRE_VIDEO_EVIDENCE_WEIGHTS` may set those five named values; the backend validates and normalizes them. When a component has no assessable evidence or no structured JD target, it is unavailable, its weight is excluded, and the remaining weights are renormalized. `assessment_coverage` reports the share of configured weight covered by available components. A score with incomplete coverage is labelled partial; if no component is assessable, the final score is unavailable rather than zero.

For explicitly classified mandatory/preferred requirements, specific examples are labelled as candidate claims and receive more evidence credit than explicit claims or bare mentions. An unaddressed requirement is not evidence that the candidate lacks the skill. The project/work component keeps projects separate from employment. Transcript excerpts and timestamps are retained for recruiter review; candidate claims and reported outcomes require independent verification. The engine excludes audio/video characteristics, appearance, accent, emotion, personality, and sensitive personal attributes.

Recruiters can generate/refresh with `POST /applications/{application_id}/video-score`, retrieve the latest saved result with `GET /applications/{application_id}/video-score`, or explicitly request recalculation with `POST /applications/{application_id}/video-score/reanalyze`. Recalculation creates a new versioned historical record when the source fingerprint changes; it does not overwrite older results. Candidates cannot access these recruiter-only score endpoints. A saved score is stale if its active video/transcript, Phase 6.2 analysis, resume analysis, JD analysis, scoring weights, or scoring algorithm version changes. The dashboard retrieves saved state without generating a score during page load.

The video evidence revision adds `video_evidence_scores`. Follow the [migration instructions](#database-migration) for the full schema. To change video evidence weights, configure `INTELLIHIRE_VIDEO_EVIDENCE_WEIGHTS` and restart FastAPI. When changing methodology, update `VIDEO_EVIDENCE_SCORING_VERSION` in `backend/app/analysis_versions.py` so old rows remain identifiable and stale.

## Unified two-component candidate evaluation

The recruiter-facing final evaluation has exactly two primary components:

1. **ATS + Semantic Resume Score (80%)** — the existing ATS Resume Score and Phase 4 semantic similarity are each weighted 50% inside this component. If one subscore is unavailable, its weight is omitted and the other subscore is renormalized to 100% of the Resume Score.
2. **Video Analysis Score (20%)** — reuses the saved Phase 6.3 Video Evidence Score without a second video-scoring algorithm.

When both primary components are available, `Overall Score = Resume Score × 0.80 + Video Analysis Score × 0.20`. If either primary component is unavailable, the available component is renormalized to 100% and the result is labelled partial. If neither is available, no overall score is reported. An unavailable component is never converted to zero. Existing mandatory/preferred coverage and experience analysis remain available as supporting technical evidence, but do not independently contribute to the final score.

Generate or retrieve a result with `POST /applications/{application_id}/unified-score` and `GET /applications/{application_id}/unified-score`; `POST /applications/{application_id}/unified-score/recalculate` explicitly recalculates it. Generation uses current saved resume/JD analyses, a current saved Phase 4 matching result, and a current saved Phase 6.3 video score when available. It does not create those prerequisite analyses during dashboard loading. Refresh them through their existing controls first. Recruiters can retrieve a saved, current-score ranking per owned job at `GET /jobs/{job_id}/candidate-ranking`. Only current saved unified results receive ranks; partial scores are eligible and visibly labelled, while stale or unavailable results are not ranked.

Unified results are append-only by application, scoring version, and input fingerprint. The source fingerprint includes resume/JD data and ATS configuration, the matching fingerprint and semantic score, the saved video score fingerprint, configured weights, and unified scoring version. Changes make previous evaluations stale; recalculation adds a new row and preserves history. Apply the additive migration with `cd backend && alembic upgrade head`. Its downgrade refuses to drop the new table while it contains historical scores. Run tests against a separate PostgreSQL database using `TEST_DATABASE_URL`.

The final unified score is:

```text
Resume Score = 0.50 × ATS Score + 0.50 × Semantic Score
Overall Score = 0.80 × Resume Score + 0.20 × Video Evidence Score
```

These formulas apply when both inputs to the respective component are available. If one Resume Score subcomponent is unavailable, the available one is renormalized to 100% of Resume Score. If either the Resume Score or Video Evidence Score is unavailable, the remaining primary component is renormalized to 100% of the Overall Score and the evaluation is labelled **Partial**. Missing evidence is unavailable, not zero. Stale or unavailable evaluations are not ranked. ATS/semantic subcomponents explain Resume Score; they are not additional Overall Score components. Older legacy score fields remain separate from the current unified ranking.

The additive migration `20261120_phase62_vidintel` creates the analysis-history table and unique input/version constraint. Apply with `cd backend && alembic upgrade head`. No transcription package or large model is loaded by this analyzer; it is deterministic and uses the existing skill catalog.

Optional scoring environment variables:

```dotenv
INTELLIHIRE_SCORING_VERSION=1.1
INTELLIHIRE_SCORE_WEIGHTS={"ats_score":0.30,"semantic_similarity":0.30,"mandatory_skill_coverage":0.25,"preferred_skill_coverage":0.10,"experience_relevance":0.05}
INTELLIHIRE_ATS_WEIGHTS={"mandatory_skill_evidence":0.40,"relevant_keywords":0.20,"experience_project_relevance":0.20,"resume_structure":0.10,"education_certification":0.10}
```

Scores are decision support only. Do not use them as automatic rejection thresholds. The engine does not use age, gender, religion, caste, race, ethnicity, disability, appearance, voice, personality, or cultural-fit assumptions. It cannot establish skill proficiency or predict job performance; recruiters must review the source evidence and make hiring decisions.

## Phase 7: Recruiter evidence Q&A

The recruiter assistant provides job-scoped retrieval and grounded natural-language answers. It reuses the current job description, structured resume analysis and relevant extracted resume excerpts, current Phase 4 matching evidence, current Phase 5 ATS evidence, video transcript segments and Phase 6 intelligence/evidence records, and current unified evaluations. It does not create a parallel scoring formula, recalculate any score, persist a conversation, or change historical records. Streamlit keeps recent turns in the recruiter’s current session; prior user questions are context only and are never treated as evidence.

Authenticated endpoint:

- `POST /jobs/{job_id}/assistant/ask` — recruiter-only question for a job owned by that recruiter. Optional application IDs must belong to that same job. The request may include up to five prior questions for conversational context. A candidate role receives 403; inaccessible jobs/applications return 404.

The retrieval layer applies the existing ownership boundary before reading application artifacts. It excludes personal/contact fields and redacts email, phone, and URL patterns. It uses existing version/fingerprint checks and excludes stale saved matches, scores, video intelligence, and unified evaluations; missing or stale evaluations are explicitly identified and never silently included in a ranking. Any generated fact or calculated-score claim must cite a source ID from retrieved evidence. The API rejects citations that do not match retrieved sources. Answers distinguish retrieved facts, saved calculated scores, and AI interpretations, and abstain when evidence is insufficient. These controls improve traceability but do not guarantee that a language model is error-free; recruiters must open and verify the cited source records.

No LLM integration was present before Phase 7. The answer provider is an optional OpenAI-compatible chat-completions endpoint configured on the backend:

| Variable | Purpose |
|---|---|
| `INTELLIHIRE_RAG_API_BASE_URL` | Approved provider base URL, such as a provider endpoint ending in `/v1`. |
| `INTELLIHIRE_RAG_MODEL` | Provider model identifier. |
| `INTELLIHIRE_RAG_API_KEY` | Provider credential, set locally or in a deployment secret manager; never commit it. |
| `INTELLIHIRE_RAG_MAX_REQUEST_BYTES` | Maximum serialized provider request body; defaults to 16000 bytes and must be between 4096 and 65536. |
| `INTELLIHIRE_RAG_MAX_COMPLETION_TOKENS` | Maximum generated answer tokens; defaults to 1024 and must be between 128 and 2048. |

When these settings are absent, the endpoint returns HTTP 503 and does not fabricate an answer. No Python dependency or database migration is added. Requests go only to the configured provider. Sending resume or transcript-derived evidence to an external provider is a data transfer; configure only a provider approved for this use and review its retention and privacy terms. A local OpenAI-compatible endpoint may be used by setting the base URL accordingly. Provider errors return safe messages; logs do not include API keys or recruiter question text.

The Streamlit assistant appears inside each recruiter-owned job panel. Applicant counts/names and saved evaluation rank, score, and status questions are answered deterministically from the selected authorized application scope and current saved unified evaluations. Complex questions use a bounded evidence subset that prioritizes scores, matches, and evaluation summaries; citations are limited to the evidence actually sent to the provider. Provider responses are capped by `INTELLIHIRE_RAG_MAX_COMPLETION_TOKENS`; request size is also bounded. Rate limits and temporary provider failures are exposed as retryable statuses, while invalid/permanent provider responses remain errors. The assistant does not assess personality, confidence, emotions, appearance, accent, voice quality, or protected characteristics, and it does not make hiring recommendations. For tests, set `TEST_DATABASE_URL` to the separate functional-test PostgreSQL database and run `python -m pytest -q` manually.

## Phase 8: Candidate interview preparation

Candidates can select one of their own applications in the Streamlit candidate portal and generate or regenerate interview practice questions. Questions are grouped as technical, conceptual, practical/problem-solving, project-based, resume-specific, and job-relevant professional-experience questions. Each question includes difficulty, its job/resume relevance, preparation guidance, and cited source excerpts. Guidance is explicitly preparation advice and must not be presented as a factual answer about the candidate.

Authenticated candidate endpoint:

- `POST /applications/{application_id}/interview-preparation` — generates a fresh preparation set for an application owned by the authenticated candidate. Recruiters are denied access; another candidate’s application returns 404.

The generator reuses the configured Phase 7 OpenAI-compatible provider and the `INTELLIHIRE_RAG_API_BASE_URL`, `INTELLIHIRE_RAG_MODEL`, and `INTELLIHIRE_RAG_API_KEY` backend settings. For Groq `openai/gpt-oss-20b`, it uses JSON Object Mode with local exact-property, Pydantic, citation, and truncation validation, plus the live-verified `reasoning_effort=low` setting. The completion budget remains governed by `INTELLIHIRE_RAG_MAX_COMPLETION_TOKENS` (default 1024); reasoning tokens count against that same limit. Other provider/model combinations retain their existing request parameters. It sends only selected professional resume/JD evidence, redacted text, and pseudonymous source references; it does not send internal candidate or application IDs. Current matching skill gaps are included only when their saved analysis is current. Outdated structured analyses are excluded with a warning; current raw resume/JD text may still be used. Preparation results live in the candidate’s Streamlit session and are not persisted to the database, so no migration is needed. Use a provider approved for candidate-data processing and review its retention/privacy terms.

The feature does not score candidates, modify matching/scoring results, or expose preparation material to recruiters. Suggested answers are guidance only; candidates should use their genuine experience. Focused tests are in `tests/test_interview_preparation.py` and can be run with `python -m pytest tests/test_interview_preparation.py -q` after configuring the isolated functional test database as described above.

## Privacy, responsible use, and known limitations

- Scores and extracted claims are decision-support evidence, not proof of competence, job performance, or suitability. Recruiters remain responsible for decisions and should verify source evidence.
- The system is designed to exclude protected traits and video characteristics from scoring. Short transcripts may omit information; an unaddressed requirement is not proof that a candidate lacks it.
- The configured external AI provider may receive resume and transcript evidence for Q&A or interview preparation, application evidence for assessment generation and candidate answers for short-answer grading. Configure only a provider approved for this data, disclose the processing to users, and review its retention terms. Provider use is optional; generation is unavailable without valid configuration.
- Registration is available through the application and there are no general signup or login rate limits. Proctoring event limits apply only to monitoring reports. Do not expose an unrestricted public instance with real candidate records until registration policy, rate limits, consent, retention, and deletion controls are addressed.
- Uploads are stored on the backend filesystem. Cloud instances with ephemeral disks need a private persistent or object-storage design before relying on uploaded files across deploys or restarts. Do not put upload directories in a public/static web root.
- Uploaded files and historical video records are retained by current application behavior; comprehensive account/data deletion and retention workflows are not provided.
- Scanned PDFs requiring OCR are identified, but OCR is not implemented. Sentence Transformer and Whisper models may download on first use, increasing startup latency and memory/CPU requirements.
- Automated tests use the isolated functional test database and mocks for external services. A passing test suite is not proof of a public cloud deployment or browser-level production readiness.

For a portfolio demonstration before the public safeguards are complete, prefer synthetic records, restrict access, disable or carefully gate external AI processing, and do not invite real applicants to upload personal documents.

## Deploy to Render and Streamlit Community Cloud

Use `aryaverma16/IntelliHire`, branch `main`, once these configuration files are present there. The browser connects to Streamlit over HTTPS. Streamlit's Python server calls Render over HTTPS. Only Render connects to Neon and the AI provider. No browser CORS exception is needed for this flow.

### 1. Neon and backend environment

Use the existing migrated Neon database. Do not initialize a new database, run `backend/run.py`, or add migrations to container startup. For future schema changes, run a separate reviewed Alembic release against the direct Neon endpoint after a backup. The runtime image excludes migration scripts.

In Render's Environment panel, set these values at runtime. Never include credentials in the build context, Dockerfile, frontend or Git.

| Render variable | Value |
|---|---|
| `DATABASE_URL` | Required. Use the Neon connection URI for the intended branch and database with a restricted application role. See below. |
| `JWT_SECRET_KEY` | Required. Generate at least 32 random bytes and store the encoded secret persistently across restarts. |
| `JWT_ACCESS_TOKEN_MINUTES` | Optional, default `15`. Valid range 5–120. |
| `PORT` | Supplied by Render. The image defaults to `10000` and ignores local `INTELLIHIRE_API_HOST` and `INTELLIHIRE_API_PORT`. |
| `INTELLIHIRE_RAG_API_BASE_URL`, `INTELLIHIRE_RAG_MODEL`, `INTELLIHIRE_RAG_API_KEY` | Configure all three for recruiter Q&A, interview practice, assessment generation and grading nonblank short answers. Use an approved HTTPS provider. |
| `INTELLIHIRE_VIDEO_STORAGE_DIR` | Leave unset for `/app/uploads/videos`. Keep any override under the persistent mount. |
| `INTELLIHIRE_MAX_VIDEO_BYTES` | Default `104857600` (100 MiB). |
| `INTELLIHIRE_FFMPEG_PATH`, `INTELLIHIRE_FFPROBE_PATH` | Defaults `ffmpeg` and `ffprobe`, both installed in the image. |
| `INTELLIHIRE_WHISPER_MODEL`, `INTELLIHIRE_WHISPER_DEVICE`, `INTELLIHIRE_WHISPER_COMPUTE_TYPE` | Defaults `base`, `cpu`, `int8`. |

Use the SQLAlchemy **`postgresql+psycopg://`** scheme. Keep Neon's actual hostname (including `-pooler` if using a pooled connection), percent-encoded credentials, database name and other required options. Set each TLS option only once. For the Debian image the URL shape is:

```text
postgresql+psycopg://USER:ENCODED_PASSWORD@NEON_HOST:5432/DATABASE?sslmode=verify-full&sslrootcert=/etc/ssl/certs/ca-certificates.crt&channel_binding=require
```

Use a role with schema usage, table DML and sequence privileges. Keep administrative credentials and all test URLs off both services. See [Neon connection security](https://neon.com/docs/connect/connect-securely).

### 2. Render Web Service

| Dashboard setting | Value |
|---|---|
| Service type and runtime | Web Service, Docker |
| Repository and branch | `aryaverma16/IntelliHire`, `main` |
| Region | Choose the closest available region to Neon |
| Root Directory | Leave blank (repository root) |
| Dockerfile Path and build context | `./Dockerfile` and `.` |
| Build, pre-deploy and Docker Command overrides | Leave blank. Render builds the Dockerfile and runs its CMD. |
| Health Check Path | `/healthz` |
| Instances | One instance with one Uvicorn worker |
| Persistent disk | Mount at `/app/uploads`. Verify runtime UID 10001 can write to it. |
| Auto-deploy | Disable for a manually controlled first rollout |

The image uses Python 3.12, CPU PyTorch, FFmpeg/FFprobe, libpq, CA certificates, timezone data and a non-root runtime user. Uvicorn binds to `0.0.0.0` on `PORT`. No startup migration or model download runs. `GET /healthz` returns HTTP 200 and `{"status":"ok"}` for a live process. It does not establish database, storage, JWT or provider readiness.

For a local Linux AMD64 build check from the repository root, run `docker build --platform linux/amd64 -t intellihire-api .`. The build needs access to Debian, PyPI and the [PyTorch CPU index](https://download.pytorch.org/whl/cpu/torch/). See [Render Docker settings](https://render.com/docs/docker) and [port binding](https://render.com/docs/web-services#port-binding).

### 3. Streamlit Community Cloud

Create an app from GitHub with repository `aryaverma16/IntelliHire`, branch `main`, main file `streamlit_app/app.py`. In Advanced settings choose Python **3.12**. Community Cloud looks beside the entrypoint first, so it uses `streamlit_app/requirements.txt` instead of installing the backend ML stack. No custom build command is needed.

Set this **top-level** TOML entry in Streamlit Secrets, replacing the hostname with the actual public Render service hostname. Do not append `/healthz`, `/docs` or an API path.

```toml
INTELLIHIRE_API_URL = "https://YOUR-SERVICE.onrender.com"
```

Keep database, JWT and provider secrets exclusively on Render. Keep XSRF protection enabled. Use HTTPS and grant camera and microphone access on the Streamlit origin for assessment monitoring. See [dependency discovery](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies) and [deployment settings](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy).

### Capacity, storage and launch checks

- Start a low-concurrency pilot around **2 vCPUs and 8 GiB RAM** on a paid backend instance. Budget **4 vCPUs and 16 GiB** if video and matching requests overlap. These are planning estimates. Measure peak RSS, CPU, cold starts and request latency with representative files before sizing production. Free-tier operation has not been validated.
- Allow several GiB of temporary space for model caches and media processing. MiniLM and Faster Whisper download on first use. Permit outbound HTTPS to Hugging Face and its download hosts. The default cache under `/home/intellihire/.cache` can disappear on restart. First requests may exceed UI timeouts. Extra workers duplicate model memory.
- Start with **10–20 GiB** of private media storage for a small demo and monitor usage. A hundred 100 MiB videos alone use about 9.8 GiB. Add room for resumes, retained versions and growth. Back up media separately from Neon.
- Without the disk, Render can discard uploads on restart or redeploy. Neon retains database records and file references, not the files. Mounting only the video directory leaves resumes vulnerable. A [Render persistent disk](https://render.com/docs/disks) limits the service to one instance and prevents zero-downtime deploys.
- Before real use, verify private file access, auth and database connectivity, cold ML requests, provider-backed grading and HTTPS device checks with synthetic data. Restrict access, API docs and signup, and apply rate limits to authentication, uploads and inference. A private Streamlit app alone does not protect the public Render URL. Review candidate consent, logging and retention before inviting applicants.

## Licensing and third-party notices

This repository includes no project license. Confirm permission to publish with contributors and any relevant institution. The unrelated Knapsack notebook remains in Git history. The project removed its original React frontend in `68c69cb`. The five artwork files in `3f97618` match the [create-vite React template](https://github.com/vitejs/vite/tree/main/packages/create-vite/template-react). Review the [upstream copyright and permission notice](https://github.com/vitejs/vite/blob/main/packages/create-vite/LICENSE) and any brand-specific terms before redistributing those historical assets. The current Streamlit UI does not use them.

The following inventory covers direct requirements from the audited Python environment. License identifiers come from installed package metadata. They apply to the named dependencies only.

| License | Packages |
|---|---|
| MIT | FastAPI, SQLAlchemy, Pydantic, python-docx, faster-whisper, Alembic, pytest, pytest-socket |
| BSD-3-Clause | Uvicorn, pypdf, scikit-learn, python-dotenv, PyAV (av), HTTPX |
| Apache-2.0 | Streamlit, sentence-transformers, python-multipart, Requests |
| LGPL-3.0-only | psycopg |

Before distributing a built image, review the actual transitive packages, libpq, FFmpeg build and codecs, and model artifacts (all-MiniLM-L6-v2 and the selected faster-whisper checkpoint). Retain the applicable license texts, copyright notices and attribution files with redistributed components. This inventory does not cover bundled binaries or model weights.

## Future improvements

- Add explicit candidate consent and provider-processing controls for external generative AI.
- Add registration and inference rate limits, abuse monitoring, and an access-controlled synthetic demo mode.
- Introduce private persistent/object storage plus user-facing retention and deletion workflows.
- Move long-running transcription and model inference to bounded background workers for concurrent deployments.
- Add browser-level tests and deployment-specific health/readiness checks.
- Review score calibration, fairness, and usability with qualified human reviewers before any real hiring use.

## Project layout

- `backend/app/`: FastAPI routes, SQLAlchemy models, schemas, authentication, resume processing, and scoring.
- `backend/migrations/`: Alembic migration environment and schema migrations through assessment proctoring.
- `streamlit_app/`: Streamlit UI and shared API client/configuration.
- `tests/`: database-isolated API and integration tests.

## Written assessments and monitoring

Shortlisting automatically schedules a 30-minute slot if the application has no active interview. The candidate can accept or decline. Acceptance triggers written assessment generation. If generation fails, the invitation stays accepted and the candidate can retry generation before the scheduled start. Assessment generation and grading nonblank short answers require the configured `INTELLIHIRE_RAG_*` provider. Grading sends the question, expected answer, criteria and candidate response to that provider. Review generated questions and marks before use. Objective grading runs locally on submission. The server checks the scheduled window and serializes changes with a schedule row lock. Expired attempts are finalized on relevant requests, including recruiter results access. There is no background deadline worker.

Use HTTPS or localhost and a browser supporting MediaDevices, Page Visibility and
crypto.randomUUID. The Streamlit v2 component runs in the assessment page.
It requests camera and microphone access only after the candidate clicks
**I consent — enable camera and microphone**. It checks track availability on
changes and every second. No media is played, recorded, analysed or uploaded.
No device identifiers, tab URLs, biometric data or free-text reports are collected.

Before launching the updated backend, confirm that DATABASE_URL targets the intended
non-production environment. With the project virtual environment active, run
`cd backend && alembic upgrade head`. Revision `f328ba109cd2` follows
`d9e130028df3` and adds only the `proctoring_events` table and its indexes.
Downgrading drops the table and its history. Deleting a submission cascades to its
events. Review retention requirements before operational use.

### API and review

All paths below are relative to
`/applications/{application_id}/interview-schedule/{schedule_id}/assessment`.

- Candidate clients must now POST `/start` with
  `{"consent":true,"camera":true,"microphone":true}` after successful checks.
  Fetching questions requires an active attempt. Refreshing the page requires a
  fresh consent click and device check to continue the saved attempt. The scheduled
  deadline keeps running. During a device interruption, the candidate can retry
  access, keep answering and submit. The browser releases tracks on page exit,
  component removal (including logout and submission) and local deadline expiry.
- Streamlit forwards candidate-authenticated POST requests to `/proctoring-events`.
  The browser component never receives the API token. Each batch contains 1–12
  events with UUIDv4 event_id and an allowlisted event_type. The existing schedule
  lock serializes submissions, event writes and rate checks. Replayed IDs are
  idempotent. New events are capped at 30 per rolling minute and 300 per attempt.
  Excess batches receive HTTP 429. No events are accepted outside an active attempt.
- The owning recruiter can open **Written assessment results** and click
  **Refresh results** (GET `/results`). The review count includes page_hidden,
  camera_unavailable and microphone_unavailable. The timeline also shows
  page_visible, camera_restored, microphone_restored and monitoring_started.
  Times are UTC server receipt times. No indicators change marks or hiring status.

### Limitations and verification

Browser reports are self-reported and can be forged or suppressed. A hidden page
may mean a switched tab, minimized window or locked screen. Switching to another
window while the page stays visible may go undetected. A live track cannot
establish who is present or what the device captures. System interruptions can
produce false positives. This is not tamper-proof. Human review is required.
The component retains only the last 12 transitions in memory. Network loss,
background throttling, refresh, simultaneous tabs, rate limits or closing the
page before delivery can cause gaps or delays. A missing report does not prove
continuous monitoring. Device permission grants may persist in browser settings
even after tracks stop.

Use the dedicated functional database as described under Testing and run
`python -m pytest -q`. Run `node --test tests/proctoring.test.mjs` with Node 20+
for simulated browser events and track cleanup. No npm install is needed.
For a hardware check, use a test candidate with an accepted invitation during
its scheduled window. Deny access, allow both devices and retry, start, switch
tabs, reconnect a device, refresh and resume. Verify saved answers and the
unchanged deadline. Submit and check the browser capture indicator turns off.
Repeat with logout and expiry. Review the event timeline as the job owner.
