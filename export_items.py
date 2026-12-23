#!/usr/bin/env python3
"""Export an explicitly marked dynamic list without treating recipe completion as completeness."""
import argparse
import csv
from datetime import datetime
from html.parser import HTMLParser
import json
from pathlib import Path
from urllib.parse import urljoin, urlsplit


def valid_url(value):
    parsed = urlsplit(value)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username is not None or parsed.password is not None:
        raise ValueError('use an HTTP(S) URL without embedded credentials')
    return value


class Items(HTMLParser):
    """Site adapter: li.product[data-id] containing one a.name[href]."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self.current, self.anchor = [], None, None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'li' and self.current is not None:
            raise ValueError('nested list rows inside a product are unsupported')
        if tag == 'li' and 'product' in attrs.get('class', '').split():
            self.current = {'id': attrs.get('data-id', ''), 'links': []}
        if self.current is not None and tag == 'a' and 'name' in attrs.get('class', '').split():
            if self.anchor is not None:
                raise ValueError('nested product name links are unsupported')
            self.anchor = {'href': attrs.get('href', ''), 'text': []}

    def handle_data(self, data):
        if self.anchor is not None:
            self.anchor['text'].append(data)

    def handle_endtag(self, tag):
        if tag == 'a' and self.anchor is not None:
            self.current['links'].append({'href': self.anchor['href'], 'title': ' '.join(''.join(self.anchor['text']).split())})
            self.anchor = None
        if tag == 'li' and self.current is not None:
            self.rows.append(self.current)
            self.current = None


def csv_cell(value):
    # Quoting alone does not prevent spreadsheets from interpreting formulas.
    return "'" + value if value.lstrip(' \t\r\n').startswith(('=', '+', '-', '@')) or value.startswith(('\t', '\r', '\n')) else value


def export(html_path, observation_path, out):
    observation = json.loads(Path(observation_path).read_text(encoding='utf-8'))
    if observation.get('mode') not in {'local-browser-demo', 'crawl', 'manual'}:
        raise ValueError('unknown observation mode')
    source = valid_url(observation['source_url'])
    stamp = datetime.fromisoformat(observation['captured_at'].replace('Z', '+00:00'))
    if stamp.tzinfo is None:
        raise ValueError('captured_at needs a timezone')
    code = observation.get('http_status')
    if (observation.get('status') != 'completed' or observation.get('success') is not True
            or type(code) is not int or not 200 <= code < 300 or observation.get('truncated') is not False):
        raise ValueError('observation is incomplete or unsuccessful; inspect observation.json')
    html_path = Path(html_path)
    if html_path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError('HTML exceeds 4 MiB limit')
    html = html_path.read_text(encoding='utf-8')
    parser = Items(); parser.feed(html); parser.close()
    if parser.current is not None or parser.anchor is not None:
        raise ValueError('unclosed product markup')
    if len(parser.rows) > 200:
        raise ValueError('this example accepts at most 200 observed rows')
    by_id, rejects, conflicts, duplicates = {}, [], set(), 0
    for number, raw in enumerate(parser.rows, 1):
        if not raw['id'].strip() or len(raw['links']) != 1 or not raw['links'][0]['title'] or not raw['links'][0]['href'].strip():
            rejects.append({'row': number, 'reason': 'missing_or_ambiguous_fields'}); continue
        link = raw['links'][0]
        try:
            url = valid_url(urljoin(source, link['href']))
        except ValueError:
            rejects.append({'row': number, 'reason': 'unsupported_item_url'}); continue
        row = {'id': raw['id'].strip(), 'title': link['title'], 'url': url}
        if row['id'] in by_id:
            if row == by_id[row['id']]:
                duplicates += 1
            else:
                conflicts.add(row['id'])
                rejects.append({'row': number, 'id': row['id'], 'reason': 'conflicting_duplicate_id'})
        else:
            by_id[row['id']] = row
    rows = [row for key, row in by_id.items() if key not in conflicts]
    summary = {'mode': observation['mode'], 'observed_rows': len(parser.rows), 'exported_items': len(rows),
               'exact_duplicates': duplicates, 'conflicting_ids': sorted(conflicts), 'rejected_rows': len(rejects),
               'stop_reason': observation.get('stop_reason', 'not_recorded'), 'completeness': 'not_established',
               'csv_policy': 'Formula-like display values are prefixed with an apostrophe; items.json retains originals.'}
    out = Path(out); out.mkdir(parents=True, exist_ok=False)
    (out/'items.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    with (out/'items.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=['id', 'title', 'url']); writer.writeheader()
        writer.writerows({key: csv_cell(value) for key, value in row.items()} for row in rows)
    for name, value in [('summary.json', summary), ('rejected.json', rejects), ('observation.json', observation)]:
        (out/name).write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    (out/'rendered.html').write_text(html, encoding='utf-8')
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--html', type=Path, required=True)
    parser.add_argument('--observation', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    try:
        result = export(args.html, args.observation, args.out)
    except (ValueError, TypeError, KeyError, OSError) as error:
        parser.exit(1, f'Export not written: {error}\n')
    print(json.dumps(result))
    return 2 if result['rejected_rows'] or not result['exported_items'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
