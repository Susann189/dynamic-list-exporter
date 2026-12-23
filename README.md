### TL;DR

- Run a bounded click-and-wait recipe before exporting the rows observed in a dynamic list.
- Use an explicit readiness selector after each click, rather than treating a completed click as proof that new content arrived.
- Deduplicate identical records by item ID, and withhold conflicting IDs for review.
- Inspect a real local Chromium demo first; the separate Nstdata Crawl collection path needs your own credentials and a reachable target page.

A “Load more” button changes which records exist in the page DOM. Reading the initial HTML can miss later rows, while clicking repeatedly without a stopping rule can produce an uncertain collection.

This example uses a short recipe: wait for the initial list, click once, wait for the next list state, then repeat within a fixed bound. The saved HTML is parsed into JSON and CSV, with a summary of observed rows, duplicates and rejected records.

The optional online collector uses [Nstdata Crawl page actions](https://docs.nstdata.io/docs/sdks/python/overview) to perform that recipe before returning HTML. Export rules remain local code. The included catalog is an original fictional fixture, and the committed output was produced with a local Chromium browser.

## Examine the captured list and its export

The committed example contains eight observed list rows and seven exported item records.

One item appears twice with the same ID, name and URL, so the exporter keeps one copy. A sample label begins with `=` to exercise the CSV display policy. No product, store or transaction in the fixture is real.

Open [items.json](examples/demo/items.json), [items.csv](examples/demo/items.csv) and [summary.json](examples/demo/summary.json). The [observation record](examples/demo/observation.json) identifies the mode as `local-browser-demo`, records three completed steps and preserves the local source URL.

The source URL points to a temporary loopback server that stopped after the demo. It is evidence of where that run occurred, rather than a persistent public catalog link. The saved HTML and exported records remain available.

## Run the original fixture in a browser

The browser demo needs Python 3.10+, Node.js 22.12+ and a Chromium executable.

The local export tests and actual browser interactions were executed. The installed SDK was also exercised against a fictional local HTTP response. Collection with valid service credentials has not been executed for this article.

Install the pinned local browser library:

```bash
npm ci
```

The published demo used an existing Chromium executable selected with `PLAYWRIGHT_CHROMIUM_EXECUTABLE`. A fresh browser download was not executed during verification. To install the Chromium build expected by the pinned package, use:

```bash
npx playwright-core install chromium
```

If you maintain an existing compatible browser, export its executable path as `PLAYWRIGHT_CHROMIUM_EXECUTABLE` before running the demo. Set `PYTHON` to your Python executable if it is not available as `python3`.

```bash
node demo.mjs --out runs/demo
```

The demo serves [fixtures/index.html](fixtures/index.html) on a temporary loopback port, opens the page, completes the three configured click-and-wait steps and invokes the Python exporter. Browser requests are restricted to the temporary fixture origin, and the browser and server close when the run finishes.

The result has `observed_rows: 8`, `exported_items: 7`, `exact_duplicates: 1` and `rejected_rows: 0`. Use a new output directory on the next run; existing outputs are preserved.

## Describe a bounded interaction recipe

The recipe names the initial readiness selector and each subsequent click-and-wait pair.

[recipe.example.json](recipe.example.json) contains the three steps used by the fixture. Its URL is an example value that must be replaced before online use; the public Example Domain does not contain the fixture's list or buttons.

The fixture starts with two rows. After each click, its `data-count` changes to four, six and eight. A selector such as `#items[data-count='4']` becomes visible only after that batch has been appended.

The local browser uses Playwright locators, whose [actionability checks](https://playwright.dev/docs/actionability) wait for conditions such as visibility and an enabled button before clicking. The later selector wait checks the application state separately. The service collector serializes the configured clicks and selector waits through the SDK; the local browser run does not establish identical service execution.

The collector accepts one to five steps. It sends one page request with the recipe, rather than automatically creating a new task for each click. A step should wait for a meaningful, visible state. A selector that already matched before the click offers little evidence that the list advanced.

## Adapt the item parser to the target markup

The supplied site adapter reads flat `li.product[data-id]` rows containing exactly one `a.name[href]`.

The parser preserves IDs as strings, including leading zeroes, normalizes whitespace in the link text and resolves relative item URLs against the configured source URL. Use a final, direct-return source URL when relative links are present; this SDK response does not establish a final document URL after redirects. The adapter rejects nested list rows and does not execute JavaScript itself or infer which text was visible to a visitor.

Review the target's HTML and change the adapter before using a different layout. It is intentionally small and does not promise generic extraction from arbitrary stores, virtualized tables or infinite feeds. Use pages you maintain or are authorized to collect.

Each row needs an ID, one nonempty name and one HTTP(S) link. Identical records with the same ID are collapsed. If one ID has conflicting values, every record for that ID is withheld, and `rejected.json` names the conflict. Missing and ambiguous fields also remain visible as rejected rows.

## Keep canonical data separate from spreadsheet display values

The JSON export retains the extracted strings, while CSV applies a display-oriented formula-prefix policy.

The exporter prefixes common formula-like cell values with an apostrophe and writes CSV through the standard library. For example, the fixture's label beginning with `=` remains unchanged in JSON and receives a prefix in CSV.

This policy is a limited precaution, not a universal spreadsheet security guarantee. [OWASP's CSV injection guidance](https://community.owasp.org/attacks/CSV_Injection) explains that behavior varies across spreadsheet applications and subsequent save-and-reopen cycles. Import untrusted data as text, and use `items.json` for programmatic processing that requires the original values.

## Collect a page through the service

Online collection requires the pinned Python SDK, Crawl API access and available credits.

Install the dependency in a Python environment used by this project:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Publish the fictional fixture at an HTTPS location you control, or choose an authorized page and adapt the recipe and parser. Edit `recipe.example.json` with that reachable URL and matching selectors. A cloud collector cannot reach the demo's loopback server on your machine.

Export `NSTDATA_API_TOKEN` in the same terminal. The script does not load `.env` files automatically. The [SDK guide](https://github.com/nstdata-ai/crawl-py/blob/main/docs/guide.md) documents request options, action helpers and the content getters used to read returned HTML references.

The following request uses the live service and consumes credits. This authenticated path remains unverified; configure one approved page and inspect its saved observation before exporting:

```bash
python collect.py --recipe recipe.example.json --out captures/first
python export_items.py --html captures/first/rendered.html --observation captures/first/observation.json --out runs/first
```

Collection records the configured step count, task outcome and available HTTP/truncation metadata. The service response does not supply this example with a per-action execution trace. Its stop reason is therefore `service_returned_after_recipe`, rather than a claimed count of individually verified service clicks.

Saving an HTML response does not mean it passed export acceptance. The exporter requires a completed successful observation, known 2xx target status and explicit non-truncation. Unknown or partial results are refused so you can inspect the capture first.

## Review the stop reason and rejected records

The summary describes the observed export without claiming that every possible item was collected.

The demo stops after its configured three steps. Even though the fixture's button is disabled at that point, the export still records `completeness: not_established`. A production page may have filters, personalized views or a larger inventory beyond the recipe.

Run the meaningful local checks after changing the adapter or recipe handling:

```bash
python -m unittest discover -s tests -v
```

Install the SDK first to include its HTTP contract checks. Those checks bind a loopback port and use a fictional token; they do not execute browser actions in the service. The separate browser demo establishes that the original fixture and local recipe work together.

Inspect rejected records and the saved HTML before changing selectors or increasing the step bound. Keep a separate observation for each run so the exported rows remain tied to the interaction settings that produced them.

## FAQ

**Q: Can I inspect the results without an API key?**

Yes. View the committed JSON and CSV, or run the local browser demo. Only service collection requires API access.

**Q: Does the demo contact Nstdata?**

No. The demo uses local Chromium and an original loopback fixture. The online collector is a separate script.

**Q: Can I run the service against localhost?**

The service cannot access this machine's loopback fixture. Host an authorized demo page at a reachable URL and update the recipe.

**Q: Why does a completed recipe not prove completeness?**

A completed recipe establishes only its bounded interaction scope. The page may expose additional items through other filters or states.

**Q: What happens when duplicate IDs disagree?**

The exporter withholds all records for the conflicting ID and records the issue for review. It does not choose a winner silently.

**Q: Will the supplied parser work on every dynamic list?**

No. It handles the fixture's documented flat markup. Inspect and adapt the parser, readiness selectors and item identity rules for your authorized target.
