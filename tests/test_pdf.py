import base64
import io

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter

from server import export_pdf, register_document, render_page, sample_pdf
from editor_pdf import inspect_page, normalize_pdf
from reportlab.pdfgen import canvas


def signature(page=0, **kwargs):
    output = io.BytesIO()
    Image.new('RGBA', (100, 40), (230, 20, 30, 255)).save(output, format='PNG')
    return dict(page=page, x=.2, y=.3, width=.25, height=.12,
                image='data:image/png;base64,' + base64.b64encode(output.getvalue()).decode(), **kwargs)


def red_bounds(data):
    image = Image.open(io.BytesIO(render_page(data, 0, 1000))).convert('RGB')
    mask = Image.new('L', image.size)
    mask.putdata([255 if r > 150 and g < 70 and b < 80 else 0 for r, g, b in image.get_flattened_data()])
    box = mask.getbbox()
    assert box
    return tuple(v / image.size[i % 2] for i, v in enumerate(box))


@pytest.mark.parametrize('rotation', [0, 90, 180, 270])
@pytest.mark.parametrize('crop', [False, True])
def test_export_signature_matches_visible_coordinates(rotation, crop):
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    if crop:
        page.cropbox.lower_left = (40, 70)
        page.cropbox.upper_right = (560, 730)
    page.rotate(rotation)
    source = io.BytesIO()
    writer.write(source)
    signed = export_pdf(source.getvalue(), [0], [signature()])
    bounds = red_bounds(signed)
    for actual, expected in zip(bounds, (.2, .3, .45, .42)):
        assert actual == pytest.approx(expected, abs=.004)


def test_page_removal_retains_original_content_and_only_kept_signatures():
    result = export_pdf(sample_pdf(), [0, 2], [signature(page=2)])
    reader = PdfReader(io.BytesIO(result))
    assert len(reader.pages) == 2
    assert 'Independent services agreement' in reader.pages[0].extract_text()
    assert 'Ready when you are.' in reader.pages[1].extract_text()
    assert '/XObject' in reader.pages[1]['/Resources']


def test_reject_invalid_documents_and_empty_export():
    with pytest.raises(ValueError):
        register_document(b'not a PDF')
    with pytest.raises(ValueError):
        export_pdf(sample_pdf(), [], [])
    bad = signature()
    bad['x'] = .9
    with pytest.raises(ValueError):
        export_pdf(sample_pdf(), [0], [bad])


def test_reject_password_protected_pdf():
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.encrypt('secret')
    output = io.BytesIO()
    writer.write(output)
    with pytest.raises(ValueError, match='password-protected'):
        register_document(output.getvalue())


def test_edit_existing_text_removes_original_object():
    data=sample_pdf()
    item=next(o for o in inspect_page(data,0) if o.get('text')=='Alex Morgan')
    item.update(text='Taylor Jordan',lines=['Taylor Jordan'],width=.3)
    result=export_pdf(data,[0],[],[item])
    text=PdfReader(io.BytesIO(result)).pages[0].extract_text()
    assert text.count('Alex Morgan')==1  # A different, unedited paragraph still names Alex.
    assert text.count('Taylor Jordan')==1
    objects=inspect_page(result,0)
    assert not any(o.get('text')=='Alex Morgan' for o in objects)
    assert any(o.get('text')=='Taylor Jordan' for o in objects)


def test_nested_form_edit_is_isolated_to_one_page():
    stream=io.BytesIO()
    c=canvas.Canvas(stream,pagesize=(500,700))
    c.beginForm('shared')
    c.drawString(40,500,'Original shared text')
    c.endForm()
    c.doForm('shared');c.showPage();c.doForm('shared');c.save()
    data=stream.getvalue()
    item=next(o for o in inspect_page(data,0) if o.get('text')=='Original shared text')
    item.update(kind='deleted')
    result=export_pdf(data,[0,1],[],[item])
    reader=PdfReader(io.BytesIO(result))
    assert 'Original shared text' not in reader.pages[0].extract_text()
    assert 'Original shared text' in reader.pages[1].extract_text()


def test_reorder_keeps_additions_with_their_original_page():
    item=dict(kind='text',page=2,x=.1,y=.3,width=.6,height=.2,text='Added note',lines=['Added note'],fontSize=18,font='sans',color='#203040')
    image=signature(page=0)
    image['kind']='image'
    result=export_pdf(sample_pdf(),[2,0],[],[item,image])
    reader=PdfReader(io.BytesIO(result))
    assert 'Ready when you are.' in reader.pages[0].extract_text()
    assert 'Added note' in reader.pages[0].extract_text()
    assert 'Added note' not in reader.pages[1].extract_text()
    assert len(reader.pages[1].images)==1


@pytest.mark.parametrize('rotation',[0,90,180,270])
def test_original_text_can_be_deleted_on_rotated_cropped_page(rotation):
    reader=PdfReader(io.BytesIO(sample_pdf()))
    writer=PdfWriter()
    page=writer.add_page(reader.pages[0]);page.cropbox.lower_left=(20,25);page.rotate(rotation)
    output=io.BytesIO();writer.write(output)
    data=normalize_pdf(output.getvalue())
    target=next(o for o in inspect_page(data,0) if o.get('text')=='Alex Morgan')
    target['kind']='deleted'
    result=export_pdf(data,[0],[],[target])
    assert not any(o.get('text')=='Alex Morgan' for o in inspect_page(result,0))
