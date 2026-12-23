#!/usr/bin/env python3
"""Run one bounded Crawl action recipe; save its observation and returned HTML."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from export_items import valid_url


def load_recipe(path):
    recipe = json.loads(Path(path).read_text(encoding='utf-8'))
    valid_url(recipe['url'])
    steps = recipe['steps']
    if not isinstance(steps, list) or not 1 <= len(steps) <= 5:
        raise ValueError('recipe needs between 1 and 5 click/wait steps')
    for value in [recipe['ready_selector']] + [s.get(k) for s in steps for k in ('click', 'wait_for')]:
        if not isinstance(value, str) or not value.strip() or len(value) > 200:
            raise ValueError('each selector must be a nonempty string of at most 200 characters')
    return recipe


def request_for(recipe):
    from nstdata_ai_crawl import ScrapeRequestDto, JsRenderDto, ActionDto
    actions = []
    for step in recipe['steps']:
        actions += [ActionDto.click(step['click']), ActionDto.wait_selector(step['wait_for'], 5000)]
    return ScrapeRequestDto(url=recipe['url'], formats=['html'], onlyMainContent=False, timeout=60000,
        jsRender=JsRenderDto(waitForSelector=recipe['ready_selector'], actions=actions))


def capture(recipe, out, client):
    from nstdata_ai_crawl import NstDataApiError
    out = Path(out); out.mkdir(parents=True, exist_ok=False)
    row = {'mode':'crawl', 'source_url':recipe['url'], 'captured_at':datetime.now(timezone.utc).isoformat(),
           'status':'error', 'success':False, 'http_status':None, 'truncated':None,
           'configured_steps':len(recipe['steps']), 'stop_reason':'request_failed',
           'completeness':'not_established', 'action_execution_trace':'not_available'}
    try:
        result = client.submit_scrape_task_sync(request_for(recipe))
        row.update(status=result.status, success=result.success, task_id=result.id)
        if result.data is not None:
            row.update(http_status=result.data.metadata.statusCode if result.data.metadata else None, truncated=result.data.truncated)
            if result.status == 'completed' and result.success is True:
                value = result.data.get_html()
                if value is not None:
                    (out/'rendered.html').write_text(value, encoding='utf-8')
                    row['stop_reason'] = 'service_returned_after_recipe'
    except NstDataApiError as error:
        row['error_kind'] = error.kind
    finally:
        (out/'observation.json').write_text(json.dumps(row, indent=2)+'\n', encoding='utf-8')
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recipe', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    token = os.environ.get('NSTDATA_API_TOKEN')
    if not token:
        parser.exit(1, 'Set NSTDATA_API_TOKEN in your environment.\n')
    from nstdata_ai_crawl import NstDataClient
    try:
        recipe = load_recipe(args.recipe)
        with NstDataClient(token, max_response_bytes=4 * 1024 * 1024) as client:
            result = capture(recipe, args.out, client)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, str(error)+'\n')
    print(json.dumps(result))
    return 0 if (args.out/'rendered.html').exists() else 2


if __name__ == '__main__':
    raise SystemExit(main())
