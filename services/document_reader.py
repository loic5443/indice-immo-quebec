"""Bounded, local document reading. No uploaded content is sent to an AI provider."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile
from defusedxml import ElementTree

class ReaderError(ValueError):
    pass


MAX_PAGES = 25
MAX_TEXT = 120000


def _ocr(image, seconds=12):
    binary = shutil.which('tesseract')
    if not binary:
        raise ReaderError('La lecture des images n’est pas disponible sur ce serveur.')
    result = subprocess.run([binary,str(image),'stdout','-l','fra+eng','--psm','6'], capture_output=True,
                            timeout=seconds, check=True, env={**os.environ,'OMP_THREAD_LIMIT':'1'})
    return result.stdout.decode('utf-8', errors='replace')[:MAX_TEXT]


def read_file(path):
    suffix = path.suffix.lower()
    blocks, warnings = [], []
    if suffix == '.pdf':
        from pypdf import PdfReader
        reader = PdfReader(path, strict=True)
        if reader.is_encrypted:
            raise ReaderError('PDF protégé : fournissez une copie non protégée autorisée.')
        if len(reader.pages)>MAX_PAGES:
            raise ReaderError('Maximum 25 pages par PDF. Séparez le document.')
        scanned = 0
        with tempfile.TemporaryDirectory(prefix='cenlio-ocr-') as folder:
            for n,page in enumerate(reader.pages,1):
                text = page.extract_text(extraction_mode='layout') or ''
                used_ocr = False
                if len(text.strip())<35:
                    scanned += 1
                    if scanned>6:
                        warnings.append('Seules les six premières pages sans texte ont été lues par reconnaissance d’image.')
                        continue
                    if not shutil.which('pdftoppm') or not shutil.which('tesseract'):
                        warnings.append(f'Page {n} : image non lisible sur ce serveur.')
                        continue
                    prefix = Path(folder)/'page'
                    subprocess.run(['pdftoppm','-f',str(n),'-l',str(n),'-singlefile','-r','160','-scale-to','2200','-png',str(path),str(prefix)],capture_output=True,timeout=12,check=True)
                    text = _ocr(prefix.with_suffix('.png'))
                    used_ocr = True
                blocks.append({'location':f'p. {n}','text':text[:MAX_TEXT], 'ocr':used_ocr})
                if sum(len(b['text']) for b in blocks)>MAX_TEXT:
                    warnings.append('La lecture du texte a été limitée. Vérifiez les pages restantes.')
                    break
    elif suffix in {'.png','.jpg','.jpeg'}:
        from PIL import Image, ImageOps
        with Image.open(path, formats=["PNG"] if suffix == ".png" else ["JPEG"]) as image:
            if image.width*image.height>25000000:
                raise ReaderError('Image trop grande : maximum 25 millions de pixels.')
            image = ImageOps.exif_transpose(image).convert('RGB')
            image.thumbnail((2200,2200))
            with tempfile.TemporaryDirectory(prefix='cenlio-image-') as folder:
                normalized = Path(folder)/'image.png'
                image.save(normalized)
                blocks.append({'location':'image','text':_ocr(normalized), 'ocr':True})
    elif suffix == '.docx':
        with zipfile.ZipFile(path) as archive:
            info = archive.getinfo('word/document.xml')
            if info.file_size>2000000 or sum(i.file_size for i in archive.infolist())>20000000:
                raise ReaderError('Document Word trop volumineux une fois décompressé.')
            root = ElementTree.fromstring(archive.read(info))
            ns = {'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
            for n,p in enumerate(root.findall('.//w:p',ns),1):
                text = ''.join(node.text or '' for node in p.findall('.//w:t',ns))
                if text.strip(): blocks.append({'location':f'paragraphe {n}','text':text,'ocr':False})
            if sum(len(b['text']) for b in blocks)>MAX_TEXT:
                raise ReaderError('Trop de texte dans ce document Word.')
    elif suffix == '.txt':
        text = path.read_text(encoding='utf-8-sig')
        if len(text)>MAX_TEXT: raise ReaderError('Trop de texte : maximum 120 000 caractères.')
        blocks = [{'location':f'ligne {n}','text':line,'ocr':False} for n,line in enumerate(text.splitlines(),1) if line.strip()]
    else:
        raise ReaderError('Format non pris en charge.')
    return {'blocks':blocks,'warnings':warnings}


def main():
    # Parsing and OCR occur outside the web process; the parent enforces wall time.
    if os.name == 'posix':
        import resource
        resource.setrlimit(resource.RLIMIT_AS,(256*1024*1024,256*1024*1024))
        resource.setrlimit(resource.RLIMIT_CPU,(30,30))
    try:
        result = read_file(Path(sys.argv[1]))
    except Exception as error:
        # Never return provider/parser exception text, which may contain document data.
        messages = {'ReaderError':str(error)}
        safe = messages.get(type(error).__name__,'Document illisible, trop complexe ou délai de lecture dépassé. Essayez un PDF plus simple ou complétez les chiffres manuellement.')
        result = {'error':safe[:220]}
    print(json.dumps(result,ensure_ascii=True))


if __name__=='__main__': main()
