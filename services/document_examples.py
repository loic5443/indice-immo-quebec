"""Public fictional documents only; never reads a customer's uploaded files."""
from functools import lru_cache
from io import BytesIO
import zipfile
import threading
from calculations.transition import example, FIELDS
from services.document_import import DATE_LABELS, inspect_documents, apply_suggestions,LOCK
from services.report_service import _register_font


def _pdf(title, lines):
    from reportlab.pdfgen.canvas import Canvas
    out=BytesIO();canvas=Canvas(out);canvas.setFont(_register_font(),10)
    canvas.drawString(40,800,'CENLIO — DOCUMENT FICTIF, AUCUN CLIENT RÉEL')
    canvas.drawString(40,780,title)
    for n,line in enumerate(lines):canvas.drawString(40,750-n*23,line)
    canvas.save();return out.getvalue()


def demo_documents():
    raw=example();labels={**FIELDS,**DATE_LABELS}
    groups=[('hypotheque-fictive.pdf','Relevé et frais fictifs',['mortgage_balance','sale_fees']),
            ('projet-fictif.pdf','Projet vendre pour acheter fictif',[k for k in labels if k not in {'mortgage_balance','sale_fees','cash','income','other_monthly'}]),
            ('budget-fictif.pdf','Budget du ménage fictif',['cash','income','other_monthly'])]
    return [{'name':name,'kind':'worksheet','content':_pdf(title,[labels[key]+' : '+str(raw[key]['value'])+('' if key in DATE_LABELS else ' %' if key=='bridge_rate' else ' $ CA') for key in keys])} for name,title,keys in groups]


def document_demo():
    with LOCK:return _document_demo()


@lru_cache(maxsize=1)
def _document_demo():
    result=inspect_documents(demo_documents(),max_seconds=30)
    unique={}
    for candidate in result['candidates']:
        unique.setdefault(candidate['field'],candidate['id'])
    blank=example()
    for key in {**FIELDS,**DATE_LABELS}:blank[key]={'value':None,'status':'missing','source':''}
    return result,apply_suggestions(blank,result,unique)


def demo_zip():
    out=BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as archive:
        for doc in demo_documents():archive.writestr(doc['name'],doc['content'])
    return out.getvalue()


READINESS_LOCK=threading.Lock()


def import_readiness():
    with READINESS_LOCK:return _import_readiness()


@lru_cache(maxsize=1)
def _import_readiness():
    import shutil
    result,raw=document_demo()
    answer={'text_pdf':len(result['candidates'])>0,'recognized_fields':len({c['field'] for c in result['candidates']}),
            'example_seconds':result['seconds'],'ocr_available':bool(shutil.which('tesseract') and shutil.which('pdftoppm'))}
    if answer['ocr_available']:
        from PIL import Image,ImageDraw,ImageFont
        from pathlib import Path
        import reportlab
        font=ImageFont.truetype(str(Path(reportlab.__file__).parent/'fonts'/'Vera.ttf'),30)
        image=Image.new('RGB',(1400,160),'white');draw=ImageDraw.Draw(image)
        draw.text((24,35),'Solde hypothecaire : 250 000,00 $',font=font,fill='black')
        out=BytesIO();image.save(out,format='PNG')
        with LOCK:read=inspect_documents([{'name':'verification-fictive.png','kind':'mortgage','content':out.getvalue()}],max_seconds=20)
        answer['ocr_verified']=any(c['field']=='mortgage_balance' and c['value']==250000 for c in read['candidates'])
    else:answer['ocr_verified']=False
    return answer
