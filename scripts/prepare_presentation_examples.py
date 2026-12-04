"""Prepare visible OCR for the bundled synthetic demos, never user documents.

Run after changing sample PDFs: python scripts/prepare_presentation_examples.py
Requires PyMuPDF, Pillow and the Tesseract CLI. Results are not precomputed:
only literal source readings and page images are bundled. The browser verifies
PDF hashes and runs the same reconciliation engine on every demonstration.
"""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import csv, hashlib, io, json, statistics, subprocess, tempfile
import fitz

ROOT = Path(__file__).resolve().parents[1] / 'website' / 'dist'
OUT = ROOT / 'assets' / 'sample-pages'
OUT.mkdir(parents=True, exist_ok=True)

def prepare(pair):
    case, kind = pair
    path = ROOT / 'sample' / f'{case}_{kind}.pdf'
    lines, pages = [], []
    with fitz.open(path) as doc, tempfile.TemporaryDirectory() as temporary:
        for index, page in enumerate(doc):
            pix = page.get_pixmap(matrix=fitz.Matrix(2.8, 2.8), alpha=False)
            png = Path(temporary) / f'{index}.png'
            pix.save(png)
            tsv = subprocess.run(['tesseract', str(png), 'stdout', '--psm', '4', '-l', 'eng', 'tsv'], check=True, capture_output=True, text=True).stdout
            groups = {}
            for word in csv.DictReader(io.StringIO(tsv), delimiter='\t'):
                if word['level'] != '5' or not word['text'].strip(): continue
                key = tuple(word[k] for k in ('block_num','par_num','line_num'))
                groups.setdefault(key, []).append(word)
            for words in groups.values():
                heights = [int(w['height']) for w in words]
                gap = 1.25 * statistics.median(heights)
                text = ''
                for j, word in enumerate(words):
                    if j:
                        previous = words[j-1]
                        text += '   ' if int(word['left']) - int(previous['left']) - int(previous['width']) > gap else ' '
                    text += word['text']
                x0=min(int(w['left']) for w in words); y0=min(int(w['top']) for w in words)
                x1=max(int(w['left'])+int(w['width']) for w in words); y1=max(int(w['top'])+int(w['height']) for w in words)
                lines.append(dict(page=index,text=text.strip(),conf=sum(float(w['conf']) for w in words)/len(words),bbox=[x0/pix.width,y0/pix.height,x1/pix.width,y1/pix.height]))
            name = f'{case}-{kind}.webp' if len(doc)==1 else f'{case}-{kind}-{index}.webp'
            page.get_pixmap(matrix=fitz.Matrix(1.8,1.8), alpha=False).pil_save(OUT/name,format='WEBP',quality=88)
            pages.append('assets/sample-pages/'+name)
        return case, kind, dict(name=f'sample_{kind}.pdf',pages=len(doc),lines=lines), pages, hashlib.sha256(path.read_bytes()).hexdigest()

if __name__ == '__main__':
    cases = {name:dict(inputs=[None,None],sources=[None,None],hashes=[None,None]) for name in ('difference','match','wrong')}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for case, kind, inputs, pages, digest in pool.map(prepare, [(c,k) for c in cases for k in ('bill','eob')]):
            i = 0 if kind=='bill' else 1
            cases[case]['inputs'][i]=inputs;cases[case]['sources'][i]=pages;cases[case]['hashes'][i]=digest
    (ROOT/'sample'/'preloaded.json').write_text(json.dumps(dict(version=1,cases=cases),separators=(',',':'))+'\n')
    print('Prepared three synthetic examples. No review results or answers are cached.')
