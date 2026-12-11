"""PDF object inspection, real object removal, and editable content export."""
import base64
import ctypes
import io
import math
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont


def normalize_pdf(data):
    writer = PdfWriter(clone_from=io.BytesIO(data))
    for page in writer.pages:
        if page.rotation:
            page.transfer_rotation_to_content()
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def inspect_page(data, index):
    with pdfium.PdfDocument(data) as doc:
        if not 0 <= index < len(doc):
            raise ValueError("This page doesn't exist.")
        page = doc[index]
        textpage = page.get_textpage()
        try:
            left, bottom, right, top = page.get_bbox()
            width, height = right - left, top - bottom
            result, matrices = [], []
            for source, obj in enumerate(page.get_objects()):
                while len(matrices) > obj.level:
                    matrices.pop()
                parent = matrices[-1] if matrices else pdfium.PdfMatrix()
                full = obj.get_matrix().multiply(parent)
                if obj.type == pdfium.raw.FPDF_PAGEOBJ_FORM:
                    matrices.append(full)
                    continue
                if obj.type not in (pdfium.raw.FPDF_PAGEOBJ_TEXT, pdfium.raw.FPDF_PAGEOBJ_IMAGE):
                    continue
                x0, y0, x1, y1 = parent.on_rect(*obj.get_bounds())
                x, y = max(0, (x0-left)/width), max(0, (top-y1)/height)
                w, h = min(1-x, (x1-x0)/width), min(1-y, (y1-y0)/height)
                if w <= 0 or h <= 0:
                    continue
                item = dict(source=source, page=index, x=x, y=y, width=w, height=h)
                if obj.type == pdfium.raw.FPDF_PAGEOBJ_TEXT:
                    obj.textpage = textpage
                    text = obj.extract().rstrip()
                    if not text.strip():
                        continue
                    font = obj.get_font().get_base_name()
                    size = obj.get_font_size() * math.hypot(full.a, full.b)
                    rgba = [ctypes.c_uint() for _ in range(4)]
                    pdfium.raw.FPDFPageObj_GetFillColor(obj, *[ctypes.byref(v) for v in rgba])
                    color = '#'+''.join(f'{min(v.value,255):02x}' for v in rgba[:3])
                    family = 'mono' if 'cour' in font.lower() else 'serif' if any(n in font.lower() for n in ('times','serif','georgia')) else 'sans'
                    item.update(kind='text',text=text,font=family,fontSize=max(1,min(200,size)),
                                bold='bold' in font.lower(),italic=any(n in font.lower() for n in ('italic','oblique')),
                                color=color,align='left',originalFont=font)
                    # Align the replacement's baseline to horizontal original text.
                    if abs(full.b) < .001 and abs(full.c) < .001:
                        item['x'] = max(0,min(.999,(full.e-left)/width))
                        item['y'] = max(0,(top-full.f-size*.9)/height)
                        item['height'] = min(1-item['y'],size*1.25/height)
                        item['width'] = min(1-item['x'], max(w+.015,.03))
                else:
                    item.update(kind='image')
                result.append(item)
            return result
        finally:
            textpage.close()
            page.close()


def source_page(data, index, removed):
    """Isolate a page before editing so shared Form XObjects on other pages survive."""
    reader = PdfReader(io.BytesIO(data))
    writer = PdfWriter()
    page = writer.add_page(reader.pages[index])
    if page.rotation:
        page.transfer_rotation_to_content()
    result = io.BytesIO()
    writer.write(result)
    if not removed:
        return result.getvalue()
    if any(type(i) is not int or i < 0 for i in removed):
        raise ValueError('Invalid original object reference.')
    with pdfium.PdfDocument(result.getvalue()) as doc:
        page = doc[0]
        try:
            objects = list(page.get_objects())
            for index in removed:
                if index >= len(objects) or objects[index].type not in (pdfium.raw.FPDF_PAGEOBJ_TEXT,pdfium.raw.FPDF_PAGEOBJ_IMAGE):
                    raise ValueError('This original object is no longer available. Reopen the document.')
            for index in sorted(set(removed),reverse=True):
                obj = objects[index]
                page.remove_obj(obj)
                obj.close()
            page.gen_content()
            output = io.BytesIO()
            doc.save(output)
            return output.getvalue()
        finally:
            page.close()


FONTS = {}
for family, filenames, fallbacks in [
    ('sans', ['arial.ttf','arialbd.ttf','ariali.ttf','arialbi.ttf'], ['Helvetica','Helvetica-Bold','Helvetica-Oblique','Helvetica-BoldOblique']),
    ('serif', ['times.ttf','timesbd.ttf','timesi.ttf','timesbi.ttf'], ['Times-Roman','Times-Bold','Times-Italic','Times-BoldItalic']),
    ('mono', ['cour.ttf','courbd.ttf','couri.ttf','courbi.ttf'], ['Courier','Courier-Bold','Courier-Oblique','Courier-BoldOblique'])]:
    for style, filename in enumerate(filenames):
        path = Path('C:/Windows/Fonts') / filename
        name = f'Inkwell-{family}-{style}'
        if path.exists():
            pdfmetrics.registerFont(TTFont(name,str(path)))
        else:
            name = fallbacks[style]
        FONTS[family,style] = name


def validate_box(item):
    values = [item.get(k) for k in ('x','y','width','height')]
    if any(type(v) not in (float,int) or not math.isfinite(v) for v in values):
        raise ValueError('An element has an invalid position.')
    x,y,w,h = values
    if min(x,y) < 0 or min(w,h) <= 0 or x+w > 1.001 or y+h > 1.001:
        raise ValueError('Keep the entire element inside the page.')
    return values


def draw_element(c, item, left, top, width, height):
    if item.get('kind') == 'deleted':
        return
    x,y,w,h = validate_box(item)
    px,py,pw,ph = left+x*width,top-y*height,w*width,h*height
    c.saveState()
    try:
        # Clip text and images to their editable box, matching the workspace.
        path = c.beginPath()
        path.rect(px,py-ph,pw,ph)
        c.clipPath(path,stroke=0,fill=0)
        if item.get('kind') == 'text':
            text = item.get('text','')
            if not isinstance(text,str) or len(text)>20000:
                raise ValueError('Text boxes support up to 20,000 characters.')
            size = item.get('fontSize',12)
            if type(size) not in (int,float) or not math.isfinite(size) or not 1 <= size <= 200:
                raise ValueError('Choose a font size between 1 and 200.')
            font = FONTS.get((item.get('font','sans'),int(bool(item.get('bold')))+2*int(bool(item.get('italic')))), 'Helvetica')
            color = item.get('color','#303b33')
            if not isinstance(color,str) or len(color)!=7 or color[0]!='#':
                raise ValueError('Choose a valid text color.')
            try:
                rgb = [int(color[i:i+2],16)/255 for i in (1,3,5)]
            except ValueError:
                raise ValueError('Choose a valid text color.') from None
            c.setFillColorRGB(*rgb)
            c.setFont(font,size)
            lines = item.get('lines')
            if not isinstance(lines,list) or not lines or len(lines)>1000 or any(not isinstance(v,str) for v in lines) or ''.join(lines).replace(' ','') != text.replace('\n','').replace('\r','').replace(' ',''):
                lines = text.splitlines() or ['']
            for row,line in enumerate(lines):
                baseline = py-size*.9-row*size*1.25
                if baseline < py-ph-size*.1:
                    break
                tw = pdfmetrics.stringWidth(line,font,size)
                tx = px + (max(0,(pw-tw)/2) if item.get('align')=='center' else max(0,pw-tw) if item.get('align')=='right' else 0)
                c.drawString(tx,baseline,line)
        else:
            image_data = item.get('image','')
            if not image_data.startswith('data:image/png;base64,') or len(image_data)>6_000_000:
                raise ValueError('Please use a smaller PNG or JPEG image.')
            raw = base64.b64decode(image_data.split(',',1)[1],validate=True)
            with Image.open(io.BytesIO(raw)) as image:
                if image.width*image.height>10_000_000:
                    raise ValueError('This image is too large.')
                c.drawImage(ImageReader(image.convert('RGBA')),px,py-ph,pw,ph,mask='auto')
    finally:
        c.restoreState()
