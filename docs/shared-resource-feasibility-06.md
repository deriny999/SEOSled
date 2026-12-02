# P3 — resource fanout and attribute-cache feasibility

2026-12-02. Runtime unchanged at application/engine dev.25.
PR #54 integrated at ffffbb015d1f4d3919f2152e0cf85bb9e6b7f652.
Exact-head dispatch CI 46953244269 and automatic PR CI 46953128450
both pass Windows/Linux; native package and 40 installed tests pass.
See render-navigation-06.md for acceptance. Main post-merge workflow
46954268980 passed both platforms. Research PR #55 merged at 439ac99 after CI 46955328236 attempt 2; initial Windows blocked-navigation browser_timeout remains disclosed. Integrated main CI 46957457879 passed. See shared-resource-events-06.md for the subsequent production candidate.

## Attribute correction cache — defer production integration

A disposable source checkout based on exact accepted candidate
80c0a48486cbe10bb99f4333b2dc4ef36a8db307 tests one per-event cache of
attribute correction (only tags whose raw text contains '&'). Preserve
consumer foreign-scope updates; cache uses original attrs/raw identity,
returns a fresh corrected list to each consumer, clears after the event.
No global unbounded cache. The existing separate resource pass remains.

The research patch in experiments/attribute_cache_feasibility.patch is
NOT applied to the production source. Apply it only in a fresh disposable
checkout with matching html_source.py via git apply --unidiff-zero
(after --check). Then run experiments/attribute_cache_feasibility.py
--root <private fixture root> --output <fresh JSON>. The script toggles
the local experimental flag in fresh child processes and compares
actual inspect_response results with resources enabled, sixteen
size-stratified Samsung DOMs and sixteen WooCommerce product pages.
All full evidence digests match. Python 3.14.7, ABBA, overlapping host
workload:

| Corpus | Baseline median s | Cached median s | Reduction | Raw lex calls | Decode calls |
|---|---:|---:|---:|---:|---:|
| Samsung | 4.381299 | 4.196570 | 4.22% | 2388 -> 1194 | 14636 -> 7318 |
| WooCommerce | 0.598060 | 0.591283 | 1.13% | 704 -> 376 | 4192 -> 2192 |

The individual baseline and candidate times overlap: Samsung baseline
4.125076/4.637521 versus candidate 4.169414/4.223725;
WooCommerce baseline 0.524041/0.672079 versus candidate
0.653722/0.528844. The cache reduces work but elapsed benefit is weak
relative to noise and extra ownership/lifetime complexity. Do not
integrate on this evidence. Revisit only if further profiling supports it.
Receipt SHA256 f1d97d9cbd94c5f1088a2fbbd886296c1158551ab15a19ef14daf3cf554df303.

## Bounded deferred resource resolution — promising next candidate

Resource extraction previously retains a separate tokenization pass
because effective document base is resolved by PageParser after
parsing. A research-only fourth event consumer uses the unchanged
_ResourceParser to record its raw URL candidates/roles/contexts/CSS
flags, not prematurely resolved URLs. Replay them in source order
through the existing _Collector once the effective document base and
query encoding are known. Maintain duplicate/invalid/unsafe filtering,
CSS decoding, srcset behavior, URL limits and the existing 10000
accepted-reference cap. No network, DOM execution or policy change.

Bound the tentative tape to 10000 candidate entries and 16 MiB
conservative string-payload estimate. This is not a hard total RSS
limit; Python object overhead is separately bounded by entry count.
On overflow or extractor foreign-state disagreement, discard partial
state and use the accepted separate resource pass. No partial output
or increased accepted-reference budget. The prototype uses scoped
patches in a single-threaded experiment process; these are not a
production integration technique. Do not import this experiment in
the crawler runtime.

Seven difficult controls pass on both Python versions: late base
with inline and embedded CSS, invalid base and duplicate attributes,
foreign/rawtext/script contexts, XHTML, Windows-1252/Shift_JIS and
forced tape overflow. The last case confirms exact fallback output.
Full Observation equality including ordered resource references and
contexts in each ABBA trial, actual inspect_response, resources on,
fresh process per trial, fixture loading/serialization outside timing.
Same sixteen Samsung and sixteen WooCommerce stratified documents:

| Python | Corpus | Separate resource pass s | Tape s | Reduction |
|---|---|---:|---:|---:|
| 3.14.7 | Samsung | 4.334895 | 3.753534 | 13.41% |
| 3.14.7 | WooCommerce | 0.420945 | 0.366465 | 12.94% |
| 3.11.9 | Samsung | 3.973075 | 3.423598 | 13.83% |
| 3.11.9 | WooCommerce | 0.412156 | 0.338869 | 17.78% |

All full observation digests equal; 16/16 tapes consumed without
fallback in each corpus trial. Samsung 2447 resource candidate entries,
largest per-document tape 682 entries / estimated 481692 string bytes;
WooCommerce 976 entries, maximum 64 / 39972 string bytes. Peak process
RSS modern Samsung 87535616 -> 87580672 bytes (+45056 bytes, ~0.05%);
other three cases had a small decrease. These small sample process peaks
do not establish a general memory guarantee. No full crawler speed claim.

Receipts SHA256:
- modern 46a681d7ed5034ec0f3ef259bdf02924e50ecf5931b4441ef28bde7def9b0f44
- legacy 0bb515ff4b55292a3cc8af61cc6a108ec4316c0718fa0f9a740e08b5b8fcc5f2

Reproduce: experiments/shared_resource_tape_review.py --root <private
fixture root> --output <fresh JSON>. No raw archived bodies committed.
Next P3 candidate: implement direct nonpatched runtime resource
consumer/finalizer with strict bounded fallback; test complete
source/rendered observation parity on all corpora and IIPC, cap and
adversarial memory cases, real browser/transport behavior, then
controlled end-to-end scheduler performance. Keep all existing defaults,
engine identity and operator installation unchanged in this research PR.
Broader authorized representative public-site P2 remains open.
