from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest

from collect import capture, load_recipe, request_for
from export_items import export, csv_cell
try:
    from nstdata_ai_crawl import NstDataClient
except ImportError:
    NstDataClient = None


def row(identity='001', title='Notebook', href='/products/001'):
    return f'<li class="product" data-id="{identity}"><a class="name" href="{href}">{title}</a></li>'


class ExportTests(unittest.TestCase):
    def run_export(self, html, **changes):
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            (folder/'page.html').write_text(html)
            observation=dict(mode='manual',source_url='https://example.test/catalog',captured_at='2026-12-23T00:00:00Z',
                status='completed',success=True,http_status=200,truncated=False,stop_reason='recipe_completed')
            observation.update(changes)
            (folder/'observation.json').write_text(json.dumps(observation))
            result=export(folder/'page.html',folder/'observation.json',folder/'out')
            return result,json.loads((folder/'out/items.json').read_text()),(folder/'out/items.csv').read_text()

    def test_relative_url(self):
        result,rows,_=self.run_export(row())
        self.assertEqual(rows[0]['url'],'https://example.test/products/001')
        self.assertEqual(result['exported_items'],1)

    def test_leading_zero_preserved(self):
        _,rows,_=self.run_export(row())
        self.assertEqual(rows[0]['id'],'001')

    def test_exact_duplicate_collapsed(self):
        result,rows,_=self.run_export(row()+row())
        self.assertEqual(len(rows),1)
        self.assertEqual(result['exact_duplicates'],1)

    def test_conflicting_id_removed_entirely(self):
        result,rows,_=self.run_export(row()+row(title='Different'))
        self.assertEqual(rows,[])
        self.assertEqual(result['conflicting_ids'],['001'])

    def test_missing_identity_rejected(self):
        result,rows,_=self.run_export(row(identity=''))
        self.assertEqual(rows,[])
        self.assertEqual(result['rejected_rows'],1)

    def test_multiple_name_links_rejected(self):
        html='<li class="product" data-id="001"><a class="name" href="/a">A</a><a class="name" href="/b">B</a></li>'
        result,rows,_=self.run_export(html)
        self.assertEqual(result['rejected_rows'],1)
        self.assertEqual(rows,[])

    def test_nested_detail_cannot_hide_ambiguous_name_link(self):
        html='<li class="product" data-id="001"><a class="name" href="/a">A</a><ul><li>Detail</li></ul><a class="name" href="/b">B</a></li>'
        with self.assertRaisesRegex(ValueError,'nested list'):
            self.run_export(html)

    def test_script_url_rejected(self):
        result,_,_=self.run_export(row(href='javascript:alert(1)'))
        self.assertEqual(result['rejected_rows'],1)

    def test_formula_csv_and_canonical_json(self):
        _,rows,csv_text=self.run_export(row(title='=SUM(1,2)'))
        self.assertEqual(rows[0]['title'],'=SUM(1,2)')
        self.assertIn("'=SUM(1,2)",csv_text)

    def test_hidden_formula_prefix(self):
        self.assertEqual(csv_cell('  +1'),"'  +1")

    def test_unknown_truncation_refused(self):
        with self.assertRaisesRegex(ValueError,'incomplete'):
            self.run_export(row(),truncated=None)

    def test_404_refused(self):
        with self.assertRaises(ValueError):
            self.run_export(row(),http_status=404)

    def test_empty_list_visible(self):
        result,rows,_=self.run_export('<ul></ul>')
        self.assertEqual(rows,[])
        self.assertEqual(result['completeness'],'not_established')

    def test_unclosed_row_refused(self):
        with self.assertRaisesRegex(ValueError,'unclosed'):
            self.run_export('<li class="product" data-id="a">')

    def test_recipe_steps_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'recipe.json'
            path.write_text(json.dumps(dict(url='https://example.test/',ready_selector='main',steps=[{'click':'button','wait_for':'li'}]*6)))
            with self.assertRaisesRegex(ValueError,'1 and 5'):
                load_recipe(path)

    def test_output_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            out=Path(directory)/'out';out.mkdir();(out/'keep').write_text('original')
            root=Path(__file__).parent.parent/'examples/demo'
            with self.assertRaises(FileExistsError):
                export(root/'rendered.html',root/'observation.json',out)
            self.assertEqual((out/'keep').read_text(),'original')


@unittest.skipUnless(NstDataClient,'Install requirements.txt for real SDK contract checks')
class SDKTests(unittest.TestCase):
    def test_serialized_action_recipe(self):
        recipe=load_recipe(Path(__file__).parent.parent/'recipe.example.json')
        request=request_for(recipe).to_dict()
        self.assertEqual(len(request['jsRender']['actions']),6)
        self.assertEqual(request['jsRender']['actions'][0],{'selector':'#load-more','type':'click'})
        self.assertEqual(request['formats'],['html'])
        self.assertFalse(request['onlyMainContent'])

    def test_actual_http_and_referenced_html(self):
        requests=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                value={'code':200,'err':False,'data':{'status':'completed','success':True,'id':'fictional',
                    'data':{'htmlRef':'fictional-html','truncated':False,'metadata':{'statusCode':200}}}}
                self.send_response(200);self.end_headers();self.wfile.write(json.dumps(value).encode())
            def do_GET(self):
                self.send_response(200);self.end_headers();self.wfile.write(row().encode())
        with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                with tempfile.TemporaryDirectory() as directory:
                    folder=Path(directory)
                    recipe=load_recipe(Path(__file__).parent.parent/'recipe.example.json')
                    with NstDataClient('fictional-test-token',base_url=f'http://127.0.0.1:{server.server_port}') as client:
                        observation=capture(recipe,folder/'capture',client)
                    result=export(folder/'capture/rendered.html',folder/'capture/observation.json',folder/'export')
                    self.assertEqual(result['exported_items'],1)
                    self.assertEqual(observation['action_execution_trace'],'not_available')
                    self.assertEqual(requests[0]['jsRender']['actions'][-1]['selector'],"#items[data-count='8']")
            finally:
                server.shutdown();thread.join()


if __name__=='__main__':unittest.main()
