Synthetic refund events use start and end in milliseconds relative to request start. Policy retrieval and order lookup overlap. The order times out at 510 ms. The seeded claim is unsupported. Fresh, cached and output token prices per million USD are 2, 0.50 and 8. The tool fee is USD 0.01.

## Development traffic

The server derives the project from the ingest key. Send a UUID batch id and 1–100 full event snapshots. Use a UUID trace and span id, with id equal to trace for the parentless root. Children carry parent. Each revision is immutable and higher revisions supersede earlier ones. The optional root_start is a timezone-aware ISO timestamp shared by all spans. Use duration_ms and offset_ms for elapsed time. A root more than 24 hours late or 5 minutes ahead is rejected.

Usage requires input_tokens, cached_tokens and output_tokens. The fixture model uses the documented prices. Other model pricing is unknown unless a reported_usd value replaces the estimate. Send decimal strings for reported_usd and fee_usd. Explicit fees are additive. Missing prices remain unscored.

For an explicitly trusted downstream service, send Monitor.headers() and open Monitor.continue_trace(headers) around downstream spans. Never accept these correlation headers from an untrusted caller. For framework callbacks, install the frameworks extra and pass a single tracely.frameworks.TraceHandler(monitor) in the invocation callbacks. The handler discards prompts, documents and outputs.
