# AV-01 | completion of early HTTP replies

**Disposition: corrected for the tested Windows loopback lifecycle.** The connection and client delivery evidence below supports a local fix, not a general network guarantee. Historical failure: `docs/phase2-remediation/SECURITY-F1-F3/av01-investigation/root-cause-assessment.md` and `docs/phase2-remediation/SECURITY-F1-F3/av01-investigation/evidence/run.json`. Current records: `docs/phase2-final-acceptance/evidence/run.json`, especially `baseline-barrier`, `final-barrier`, the two pair controls and ten `wire-replay` runs.

## Cause and correction

The client could send headers and a declared body separately. For GET with an extra body, unsupported methods and over-limit POSTs the handler could write a complete error before the peer finished transmitting. Full close could then overlap the body send. The Windows client sometimes failed before reading any response bytes. This was per-connection cleanup, not listener shutdown. The original investigation observed 17 such failures across 1,843 traced calls; the earlier record and all failures are retained.

In `backend/api.py:674–717`, a single parser recognizes one decimal Content-Length of at most nine digits and no transfer coding. `_body_chunks` uses buffered `read1`, so any prefetched bytes count. Each read is at most 8,192 bytes; the remaining time is recomputed against one monotonic deadline. Normal body ingestion uses the original 10-second budget as a total body deadline rather than renewing it per partial read. Before decoding JSON the application still rejects declared sizes above 65,536 bytes. Normal payload collection uses a bytearray; a short body cannot be dispatched as a valid prefix.

`backend/api.py:725–738` sends the status, headers and JSON first, marks this a closing connection, then invokes the receive-only close path if no ordinary read was started. With positive unambiguous length and a free slot it flushes, half-closes its write direction and discards at most the smaller of the declared length and 131,072 bytes. Stop at EOF, exhaustion, socket error or an absolute 0.5 s budget. This allows up to two ordinary input envelopes for teardown only, not parsing. The half second is an explicit local grace budget well below the four-second test timeout, not a sleep. At most 16 simultaneous closing readers per server are admitted without queueing; the limit bounds new waiting work, not all worker threads. The code restores the configured timeout and releases the slot even on disconnect. No retry or second response follows a failed discard. Untrusted framing, no capacity, bodies beyond the cap, very late transmission or a disconnect can still lose a reply. The assumption is one request per connection, not HTTP persistent pipelining.

## Controlled comparison

The same independently structured, in-memory loopback observer used a fresh local server and standard HTTPResponse reader, not the unittest implementation. It waited for the earlier of a post-reply receive attempt or full close before sending the declared body. This forces a specific ordering and must not be interpreted as a field incidence rate. Three repetitions each of a two-byte PUT, two-byte GET and 65,537-byte POST:

| Condition | Before edit | Final implementation |
|---|---:|---:|
| First lifecycle signal | 9 full closes | 9 receiving |
| Client obtained complete expected status, headers, length and JSON | 0/9 | 9/9 |
| WinError 10053 on client read | 9 | 0 |
| Unexpected retained state changes | 0 | 0 |

Full benchmark `final-barrier`: 31 cases, 29 validated replies (8 × 403, 9 × 405, 10 × 413, 2 × 200) and two intentional client abandonments with no delivery claim. Includes four concurrent requests released by a barrier, twelve additional ordinary submissions, incomplete and partial sends, subsequent facility lookup, and a committed observation with a deliberately lost reply. All worker cleanup signals and listener termination were observed. Event records include selected status, actual writer byte counts, the client status and complete payload receipt. The partial/incomplete trial is a bound on observed behavior, not a hard real-time guarantee.

### Matched 65,537-byte POST — before

| Elapsed ms | Observer event | Detail |
|---:|---|---|
| 0.0000 | worker_started |  |
| 9.2143 | send_headers |  |
| 9.5273 | headers_received | POST, 65537 |
| 9.6462 | reply_selected | 413 |
| 9.7415 | header_write | 151 |
| 9.7654 | body_write | 61 |
| 9.7875 | closing_connection |  |
| 9.7946 | socket_shutdown | 1 |
| 9.8371 | connection_closed | -1 |
| 9.9067 | body_start | 65537 |
| 10.0600 | body_complete | 65537 |
| 10.4966 | client_error | ConnectionAbortedError |

### Matched 65,537-byte POST — after

| Elapsed ms | Observer event | Detail |
|---:|---|---|
| 0.0000 | worker_started |  |
| 16.8208 | send_headers |  |
| 17.1326 | headers_received | POST, 65537 |
| 17.1704 | reply_selected | 413 |
| 17.2478 | header_write | 151 |
| 17.2684 | body_write | 61 |
| 17.2851 | socket_shutdown | 1 |
| 17.3399 | body_start | 65537 |
| 17.4155 | body_complete | 65537 |
| 17.5073 | status_received | 413 |
| 17.5165 | body_received | 61 |
| 17.7173 | closing_connection |  |
| 17.7208 | socket_shutdown | 1 |
| 17.7390 | connection_closed | -1 |

Elapsed times are event timestamps relative to each first callback. Scheduling can invert the order of Python callbacks and kernel delivery. The full per-read records are in the JSON. A successful write is never used as evidence of receipt.

## Independent controls and regressions

The original socket-pair experiments were re-executed unchanged. `local-pair` delivered all 60 replies. In `order-pair`, all 40 bodies sent before full close delivered; all 20 delayed until after full close still produced 10053 and zero client bytes. This is the intended isolated negative control. It confirms the host behavior persists without the application, not that the correction failed. Both body sizes were used. There were 290 client response completions in 290 observed calls when replaying the original socket observer against the corrected backend. That batch included controlled error responses and application assertions, not 290 business successes.

`tests/test_av01_transport.py:51–139` checks state and reads client replies. Lines 141–209 cover early rejection, hidden/missing equivalence, discard ceiling, abandoned senders, incomplete input and repetitions. Lines 210–245 check nonrenewal of deadlines using a simulated clock and nonqueueing with a test double. Lines 246–255 turn off the close step only in an isolated test subclass; the lifecycle assertion must catch the old order without relying on an OS-specific exception. The ten cases passed. No previous test was edited. No server timeout or client assertion was relaxed.
