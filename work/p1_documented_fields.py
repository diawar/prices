import os
from pathlib import Path
import json
import runpy
import urllib.request
from urllib.error import HTTPError
w=Path(__file__).resolve().parent
legacy=runpy.run_path(os.environ['P1_READER'])
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None
req=urllib.request.Request(os.environ['P1_BASE_URL'].rstrip('/') + '/api/v3/api-docs',headers={'Authorization':'Bearer '+legacy['token'],'Accept':'application/json'})
try:
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=12) as response:
        spec=json.load(response)
        print([p for p in spec.get('paths',{}) if any(k in p for k in ('catalog','special','price'))])
        print([n for n,s in spec.get('components',{}).get('schemas',{}).items() if 'pricespecial' in str(s).lower()])
        (w/'p1_api_schema.json').write_text(json.dumps(spec),encoding='utf-8')
except (HTTPError,ValueError) as e: print(type(e).__name__,getattr(e,'code',''))
