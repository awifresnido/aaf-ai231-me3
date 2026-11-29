# AI-221 RAG benchmark v1

Use the [30-case answer key](ai221-benchmark-v1.json) with the `ai221-enriched` collection. Each case targets one primary capability and includes a reference answer, page IDs, and a case-specific grading rubric. The questions cover text, tables, figures, cross-source synthesis, conversation history, and abstention.

## Sources and case format

| Page IDs | Source PDF | SHA-256 |
| --- | --- | --- |
| report-01 through report-41 | AI221_report_fresnido.pdf | 1b6244c1570e487a5d9d3567d9540e4b1d863e7fa2f2449e500dc58749b799ac |
| abstract-1 | AI221_Fresnido_Graphical_Abstract.pdf | e8d3777a697a35ef19b0fcad9f6aa36545df1a0402cd98a029b7a30d869a2b8d |

Page IDs count physical PDF pages from one. The key was checked against the local PDFs in the AI221/PasarData folder. The `id`, `question`, and `gold` fields follow the local retrieval trial’s case convention. Its saved rankings predate this set, so collect fresh rankings before using that trial script.

For an end-to-end run, submit only the `question`, optional `history`, and collection. Supply the scripted history for case 20 in a fresh session. If the adapter needs an actual setup turn, record it separately and time the final turn. Start other cases in fresh sessions. For retrieval-only evaluation of case 20, use the retriever's history-aware path or mark raw retrieval as not applicable. Keep the image path enabled for case 17 and record whether the cited page image reached the model. Disable web search for all cases.

## Accuracy

1. Save the answer, cited page IDs, ranked retrieval IDs, and text/image evidence delivered to generation for each case. Keep retrieval and citation separate. A retriever can find the page even when the answer cites the wrong one.
2. Apply each `rubric`. Score answer content as 1 when all requirements are met, 0.5 when some are met without a material error, and 0 for a wrong, unsupported, or missing answer. Accept equivalent wording and notation. Report strict accuracy (% scoring 1) and mean rubric score. Check citations independently for support and coverage, including the requested page on page-location cases.
3. For cases with gold pages, report page Recall@5 and @10, plus the proportion with every gold page in the top k. Treat `gold` as the canonical evidence sought by the test. Supporting passages elsewhere may be valid citations if they answer the question and meet its source constraints. Exclude case 29 from retrieval recall and score whether it abstains. Case 30 has a source-backed correction and remains in retrieval scoring.
4. For failed evidence-backed cases, replay generation with the gold evidence, including the page image for case 17. Success with gold points toward retrieval, reranking, or evidence assembly. Failure with gold directs attention to interpretation, reasoning, or citation generation. Review each failure and report it by case and capability.

## Latency

Run each configuration with fixed corpus and index versions, generation model, evidence budget, request concurrency, timeout, and environment. Record retrieval mode and top k. Repeat the same randomized case order across configurations with a fixed seed. Start with five warm repetitions per case after a documented warm-up. Measure cold requests separately if the system can reliably reset the relevant cache or process. Record which caches were enabled and whether requests hit them.

Use a client monotonic clock from request dispatch through full response for end-to-end latency. In a streaming run, also record time to the first answer token. Collect server-side retrieval, evidence assembly, and generation timing when instrumented. The 0.5-second figure in case 19 describes the report’s forecasting system. Measure RAG latency independently.

Keep one record per attempt with `run_id`, `case_id`, `config`, `rep`, `cache_state`, `status`, `e2e_ms`, and any measured stage times. Report per-case median and pooled p50/p95 for successful attempts with sample counts. Report timeouts and errors separately, and include them as failures in headline end-to-end accuracy. Capture baseline and candidate runs under matched conditions.

## Tuning and holdout

Cases 01–20 are the development set. Use their failure patterns to tune retrieval, reranking, evidence packaging, or prompting. Cases 21–30 are the holdout. Keep their prompts and labels out of tuning and training artifacts, then run them on a frozen candidate. If you tune from holdout misses, add new held-out probes before claiming generalization. One question per capability makes this a diagnostic benchmark. A miss identifies a case to investigate, while a pass gives one observation for that capability.
