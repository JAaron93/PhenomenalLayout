# Centralized Codebase Guide: Reusable Helper Functions & Algorithmic Optimizations

This reference document catalogs all centralized, reusable helper functions across PhenomenalLayout following the Google Cloud Document Translation API migration. It serves as the single source of truth for standard utility patterns, computational complexity guarantees, and usage conventions.

---

## 1. Cloud & Storage Utilities (`utils/gcp_helpers.py`)

### 1.1 `parse_gcs_uri`
* **Location**: [`utils/gcp_helpers.py`](../utils/gcp_helpers.py)
* **Signature**: `parse_gcs_uri(gcs_uri: str) -> tuple[str, str]`
* **Purpose**: Deconstructs and validates fully qualified `gs://<bucket>/<blob>` Google Cloud Storage URIs into discrete `(bucket_name, blob_name)` components.
* **Complexity**: Time: $O(1)$, Space: $O(1)$.
* **Exceptions**: Raises `ValueError` if the URI does not begin with `"gs://"` or if the blob path is absent or empty.
* **Canonical Usage**:
  ```python
  from utils.gcp_helpers import parse_gcs_uri

  bucket_name, blob_name = parse_gcs_uri("gs://my-bucket/inputs/manuscript.pdf")
  ```

### 1.2 `delete_gcs_blob`
* **Location**: [`utils/gcp_helpers.py`](../utils/gcp_helpers.py)
* **Signature**: `delete_gcs_blob(storage_client: StorageClient, gcs_uri: str) -> bool`
* **Purpose**: Safely deletes a GCS blob referenced by its `gs://` URI. Automatically catches and suppresses `google.api_core.exceptions.NotFound` for idempotent teardown, logging any other unexpected failures.
* **Complexity**: Time: $O(1)$ network I/O, Space: $O(1)$.
* **Canonical Usage**:
  ```python
  from utils.gcp_helpers import delete_gcs_blob

  deleted = delete_gcs_blob(storage_client, "gs://my-bucket/staged/session-123.tsv")
  ```

### 1.3 `format_gcp_glossary_name`
* **Location**: [`utils/gcp_helpers.py`](../utils/gcp_helpers.py)
* **Signature**: `format_gcp_glossary_name(project_id: str, location: str, glossary_id: str) -> str`
* **Purpose**: Generates standard Google Cloud Translation v3 resource paths (`projects/{project_id}/locations/{location}/glossaries/{glossary_id}`). Automatically normalizes inputs that already carry a `projects/` prefix.
* **Complexity**: Time: $O(1)$, Space: $O(1)$.

### 1.4 `retry_gcp_call` and `@retry_gcp_operation`
* **Location**: [`utils/gcp_helpers.py`](../utils/gcp_helpers.py)
* **Signature**:
  - `retry_gcp_call(fn: Callable[..., T], *args, max_retries: int = 5, base_delay: float = 1.0, max_delay: float = 30.0, **kwargs) -> T`
  - `@retry_gcp_operation(max_retries: int = 5, base_delay: float = 1.0, max_delay: float = 30.0)`
* **Purpose**: Retries callables upon encountering transient Google Cloud and Google Drive API exceptions (`ResourceExhausted` / HTTP 429, `ServiceUnavailable` / HTTP 503, `InternalServerError` / HTTP 500, gRPC status 8 and 14, or `googleapiclient.errors.HttpError` transient status codes) using truncated exponential backoff with $\pm 20\%$ random jitter to eliminate thundering herd behavior.
* **Complexity**: Time: $O(\text{attempts})$, Space: $O(1)$.
* **Canonical Usage**:
  ```python
  from utils.gcp_helpers import retry_gcp_call, retry_gcp_operation

  # Higher-order wrapper
  response = retry_gcp_call(translation_client.batch_translate_document, request=req)

  # Decorator
  @retry_gcp_operation(max_retries=3)
  def sync_glossary(name: str): ...
  ```

---

## 2. TSV Compilation Utilities (`utils/tsv_utils.py`)

### 2.1 `escape_rfc4180_field`
* **Location**: [`utils/tsv_utils.py`](../utils/tsv_utils.py)
* **Signature**: `escape_rfc4180_field(val: str) -> str`
* **Purpose**: Sanitizes strings for RFC 4180 TSV formatting. If the string contains tabs, newlines, carriage returns, or quotes, it wraps the token in quotes and doubles internal quotation marks (`""`). Features an **early return fast path** for tokens without delimiter characters, preventing unnecessary string memory allocation.
* **Complexity**: Time: $O(M)$, Space: $O(1)$ for tokens requiring no escaping.
* **Canonical Usage**:
  ```python
  from utils.tsv_utils import escape_rfc4180_field

  safe_field = escape_rfc4180_field('Geist\t"Mind"')  # -> '"Geist\t""Mind"""'
  ```

### 2.2 `format_tsv_bytes`
* **Location**: [`utils/tsv_utils.py`](../utils/tsv_utils.py)
* **Signature**: `format_tsv_bytes(entries: Mapping[str, str], header: tuple[str, str] = ("de", "en")) -> bytes`
* **Purpose**: Converts a mapping of `{term: translation}` into RFC 4180 compliant TSV byte streams sorted deterministically by key with a standard header row.
* **Complexity**: Time: $O(N \log N + M)$, Space: $O(M)$ output buffer.

---

## 3. PDF Stream Management (`utils/pdf_stream.py`)

### 3.1 `open_pdf_stream`
* **Location**: [`utils/pdf_stream.py`](../utils/pdf_stream.py)
* **Signature**: `@contextmanager open_pdf_stream(source: Path | str | bytes | BinaryIO, label: str = "PDF") -> Iterator[tuple[BinaryIO, float]]`
* **Purpose**: Universal input normalizer and file descriptor manager. Converts file paths, raw byte payloads, seekable binary streams, or non-seekable streams into a readable binary stream and accurate file size in MB.
* **Guarantees**:
  - **Deterministic Cleanup**: Files opened internally are deterministically closed on context exit, preventing file descriptor leaks in serverless runtimes (AGENTS.md §2.10).
  - **Automatic Rewind**: Existing seekable streams are rewound to position 0 and left open for external caller reuse.
  - **Non-Seekable Stream Resilience**: Gracefully catches `(AttributeError, OSError)` on non-seekable streams (e.g. HTTP responses, GCS `BlobReader`), buffering the payload to `io.BytesIO` and setting `should_close = True` for automatic cleanup.
  - **Zero Buffering for Paths**: Measures disk size via `os.path.getsize(path)` without reading entire files into memory.
* **Complexity**: Time: $O(1)$, Space: $O(1)$ memory for file paths and seekable streams; $O(M)$ buffer for non-seekable streams.
* **Canonical Usage**:
  ```python
  from utils.pdf_stream import open_pdf_stream

  with open_pdf_stream(source) as (stream, file_size_mb):
      reader = pypdf.PdfReader(stream)
      page_count = len(reader.pages)
  ```

### 3.2 Service Stream Normalization & Backward Compatibility Shims
All domain services consuming PDF documents have been normalized to route through `open_pdf_stream`:
* `services/cost_estimator.py`: `GCPCostEstimator.estimate_book_cost`
* `services/fraktur_classifier.py`: `FrakturClassifier.classify_script`
* `services/dual_pane_viewer.py`: `DualPaneViewerController.get_bilingual_page_pair`, `_find_term_boxes_on_page`, `_render_page_image`

Each service retains `_open_source` as a deprecated delegating shim to preserve backward-compatibility with legacy unit tests and third-party callers.

---

## 4. Crash-Safe File Persistence (`utils/file_handler.py`)

### 4.1 `atomic_write_json`, `atomic_write_text`, and `atomic_write_bytes`
* **Location**: [`utils/file_handler.py`](../utils/file_handler.py)
* **Signatures**:
  - `atomic_write_json(target_path: Path, data: Any, indent: int = 2) -> None`
  - `atomic_write_text(target_path: Path, text: str, encoding: str = "utf-8") -> None`
  - `atomic_write_bytes(target_path: Path, data: bytes) -> None`
* **Purpose**: Atomically persists data to disk by writing to a temporary file in the target parent directory, executing `flush()` and `os.fsync()`, and performing an atomic rename via `os.replace()`. Prevents file corruption if the Modal container scales down mid-write.
* **Complexity**: Time: $O(M)$, Space: $O(M)$ disk temporary allocation.

---

## 5. Linguistic & Morphological Utilities (`utils/language_utils.py`)

### 5.1 `is_german_compound_word`
* **Location**: [`utils/language_utils.py`](../utils/language_utils.py)
* **Signature**: `is_german_compound_word(word: str) -> bool`
* **Purpose**: Consolidated German philosophical compound word identifier. Replaces duplicated, bespoke compound checks across `ConfidenceScorer`, `MorphologicalAnalyzer`, and `NeologismDetector`.
* **Guarantees & Algorithmic Filters**:
  - **Zero Per-Call Regex Recompilation**: Uses module-level precompiled regexes (`_PHILOSOPHICAL_PREFIX_RE`, `_STANDARD_LINKING_RE`, `_COMMON_DERIVATIONAL_SUFFIXES_RE`).
  - **Fast-Path Length & Uppercase Guards**: Rejects strings with length $< 8$, non-string inputs, or single root nouns (`_SINGLE_ROOT_NOUNS`). Accepts multi-capital camelCase German compound nouns.
  - **Philosophical Prefix & Suffix Detection**: Accurately recognizes terms with philosophical endings (`bewusstsein`, `wirklichkeit`, `erkenntnis`, `wahrnehmung`, `philosophie`, `theorie`, `anschauung`, `thematik`) and prefixes (`welt`, `lebens`, `seins`, `geist`, `seele`).
  - **Inflected Derivational Adjective Rejection**: Filters out derived adjectives with inflectional suffixes (`-lich`, `-isch`, `-haft`, `-ig`, `-bar`, `-los` combined with `-e`, `-er`, `-en`, `-es`, `-em`, `-st`, `-ste`, etc. like `körperlicher`, `menschlichen`, `wesentliche`), preventing non-compound ordinary vocabulary from inflating candidate scores.
  - **Linking Morpheme Verification**: Requires meaningful root bounds ($\ge 4$ characters on both sides) for linking elements (`s`, `en`, `er`).
* **Complexity**: Time: $O(\text{len}(word))$, Space: $O(1)$.
* **Canonical Usage**:
  ```python
  from utils.language_utils import is_german_compound_word

  assert is_german_compound_word("Wirklichkeitsbewusstsein") is True
  assert is_german_compound_word("körperlicher") is False
  ```

### 5.2 `get_german_morphological_patterns`
* **Location**: [`utils/language_utils.py`](../utils/language_utils.py)
* **Signature**: `get_german_morphological_patterns() -> dict[str, list[str]]`
* **Purpose**: Returns canonical German morphological patterns (compound linking elements, philosophical prefixes, abstract suffixes, philosophical endings, and compound regexes) for morphological analysis.
* **Complexity**: Time: $O(1)$, Space: $O(1)$.

### 5.3 `extract_text_sample_for_language_detection`
* **Location**: [`utils/language_utils.py`](../utils/language_utils.py)
* **Signature**: `extract_text_sample_for_language_detection(content: dict[str, Any]) -> str`
* **Purpose**: Extracts consistent, representative text samples from diverse document payloads (`pdf_advanced`, plain text dictionaries) for fast upstream language identification.
* **Complexity**: Time: $O(K)$ where $K$ is sample length, Space: $O(K)$.

---

## 6. Choice Conflict Optimization (`models/user_choice_models.py`)

### 6.1 `detect_choice_conflicts`
* **Location**: [`models/user_choice_models.py`](../models/user_choice_models.py)
* **Signature**: `detect_choice_conflicts(choices: list[UserChoice], similarity_threshold: float = 0.8) -> list[ChoiceConflict]`
* **Optimization**: Replaces the unindexed $O(N^2)$ nested loop with a two-phase hash-bucket grouping:
  1. Phase 1: Group choices into `defaultdict(list)` by `choice.neologism_term.lower()` in $O(N)$ time.
  2. Phase 2: Iterate only over buckets containing $>1$ choice, performing comparisons strictly between choices with matching terms.
* **Complexity**: Time: $O(N + \sum K_i^2)$ where $K_i$ is the count of choices for term $i$. For $N=1,000$, comparisons drop from $\sim 500,000$ to $<100$ ($>99.9\%$ latency reduction).

---

## 7. Fraktur Typography & Script Analysis Optimization (`services/fraktur_classifier.py`)

### 7.1 `_FRAKTUR_FONT_RE` & Allocation-Free Ligature Counting
* **Location**: [`services/fraktur_classifier.py`](../services/fraktur_classifier.py)
* **Optimizations**:
  1. **Pre-compiled Regex**:
     ```python
     _FRAKTUR_FONT_RE = re.compile(r"(?i)(" + "|".join(_FRAKTUR_FONT_KEYWORDS) + ")")
     ```
     Eliminates nested iteration and string lowercasing loops over page font descriptors.
  2. **Allocation-Free Ligature Counts**: Replaced `len(pattern.findall(text))` with direct string `.count()` calls:
     - `text.count("ſ")`
     - `text.count("ſch")`
     - `text.count("ſt") + text.count("ﬅ")`
     - `text.count("tz")`
     - `text.count("ck")`
     - `text.count("ch")`
     - `text.count("ﬆ")`
* **Complexity**: Reduced per-page ligature extraction from $O(\text{patterns} \times \text{matches})$ heap allocations to $O(1)$ allocations and $O(\text{text\_length})$ runtime.

---

## 8. UTC Timestamp Utility (`utils/time_utils.py`)

### 8.1 `utc_now_iso`
* **Location**: [`utils/time_utils.py`](../utils/time_utils.py)
* **Signature**: `utc_now_iso() -> str`
* **Purpose**: Single source of truth for the `datetime.now(UTC).isoformat()` idiom, returning an ISO-8601 string with an explicit UTC offset (e.g. `"2026-12-11T04:01:29+00:00"`). As a zero-argument callable it replaces `field(default_factory=lambda: datetime.now(UTC).isoformat())` wrappers directly.
* **Guarantees**: Timezone-aware output for all newly persisted rows (AGENTS.md §6.11). Legacy naive rows still require `_ensure_utc_aware` normalization before arithmetic.
* **Complexity**: Time: $O(1)$, Space: $O(1)$.
* **Use Cases**: `models/user_choice_models.py` (all dataclass `created_at` / `updated_at` / `detected_at` defaults and usage stamps), `database/choice_database.py` (row inserts and export metadata), `api/routes.py` (response timestamps), `services/neologism_detector.py` (analysis/detection stamps), `services/philosophy_enhanced_document_processor.py`, `services/user_choice_manager.py`, and `utils/memory_monitor.py`.
* **Canonical Usage**:
  ```python
  from dataclasses import dataclass, field

  from utils.time_utils import utc_now_iso

  @dataclass
  class Record:
      created_at: str = field(default_factory=utc_now_iso)

  stamp = utc_now_iso()
  ```

