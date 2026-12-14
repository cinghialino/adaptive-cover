"""Build a code-only Marketplace archive from the integration directory."""
from pathlib import Path
import json,zipfile,ast
root=Path(__file__).resolve().parents[1]
component=root/'custom_components/adaptive_cover'
manifest=json.loads((component/'manifest.json').read_text())
assert manifest['domain']=='adaptive_cover'
out=root/'dist/adaptive_cover.zip';out.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as archive:
    for path in sorted(component.rglob('*')):
        if not path.is_file() or '__pycache__' in path.parts or path.suffix=='.pyc':continue
        if path.name.startswith('.') or path.name in ['secrets.yaml','secrets.yml']:raise ValueError('Configuration or hidden file in release')
        if path.suffix=='.py':ast.parse(path.read_text(),filename=str(path))
        archive.write(path,path.relative_to(component))
with zipfile.ZipFile(out) as archive:
    assert json.loads(archive.read('manifest.json'))['version']==manifest['version']
print(out.name,'version',manifest['version'],'verified')
