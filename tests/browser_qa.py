"""Local browser smoke test. Requires Edge launched with CDP on port 9255."""
import base64
import json
import time
import os
from pathlib import Path

import requests
import websocket

BASE = os.environ.get('INKWELL_TEST_URL','http://127.0.0.1:8771')
os.chdir(Path(__file__).resolve().parent.parent)
DOWNLOAD_DIR=Path('out')/f'qa-download-{time.time_ns()}'
DOWNLOAD_DIR.mkdir(parents=True,exist_ok=True)
tab = requests.put('http://127.0.0.1:9255/json/new?about:blank').json()
ws = websocket.create_connection(tab['webSocketDebuggerUrl'], origin='http://127.0.0.1:9255', timeout=20)
counter = 0
events = []


def call(method, params=None):
    global counter
    counter += 1
    ws.send(json.dumps(dict(id=counter, method=method, params=params or {})))
    while True:
        data = json.loads(ws.recv())
        if data.get('id') == counter:
            if 'error' in data:
                raise RuntimeError(data['error'])
            return data.get('result', {})
        events.append(data)


def js(expression):
    result = call('Runtime.evaluate', dict(expression=expression, returnByValue=True, awaitPromise=True))
    if 'exceptionDetails' in result:
        raise RuntimeError(result['exceptionDetails'])
    return result.get('result', {}).get('value')


def wait_for(expression, timeout=20):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if js(f'Boolean({expression})'):
            return
        time.sleep(.2)
    raise AssertionError(f'Timed out: {expression}')


def screenshot(name):
    data = call('Page.captureScreenshot', {'format': 'png', 'captureBeyondViewport': True})
    Path(f'out/{name}.png').write_bytes(base64.b64decode(data['data']))


call('Runtime.enable')
call('Page.enable')
call('Emulation.setDeviceMetricsOverride', dict(width=1440,height=1100,deviceScaleFactor=1,mobile=False))
call('Page.navigate', {'url':BASE})
wait_for("document.querySelector('#file-meta')?.textContent.includes('Ready') && document.querySelector('#page-loading').hidden")
screenshot('desktop')
assert js("document.querySelectorAll('.thumbnail').length") == 3
assert js("document.querySelector('#download').disabled") is False

# The default signature is ready to place but starts off the document.
wait_for("document.querySelector('#signature-image-preview').naturalWidth > 0 && !document.querySelector('#add-signature').disabled")
assert js("document.querySelector('#upload-tab').getAttribute('aria-selected')") == 'true'
assert js("document.querySelectorAll('.placed-signature').length") == 0
js("document.querySelector('#add-signature').click()")
assert js("document.querySelector('.placed-signature img').src === document.querySelector('#signature-image-preview').src")
js("document.querySelector('#delete-signature').click()")
js("document.querySelector('#draw-tab').click()")

# Draw using pointer input, add, drag, resize, undo, redo, duplicate, delete.
box = js("(()=>{const r=document.querySelector('#signature-canvas').getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height}})()")
x,y=box['x']+35,box['y']+80
call('Input.dispatchMouseEvent',dict(type='mousePressed',x=x,y=y,button='left',clickCount=1))
for dx,dy in [(10,-30),(25,-40),(20,20),(5,35),(40,-10),(55,-30),(75,0),(110,-18),(130,-5)]:
    call('Input.dispatchMouseEvent',dict(type='mouseMoved',x=x+dx,y=y+dy,button='left',buttons=1))
call('Input.dispatchMouseEvent',dict(type='mouseReleased',x=x+130,y=y-5,button='left',clickCount=1))
js("document.querySelector('#add-signature').click()")
assert js("document.querySelectorAll('.placed-signature').length") == 1
screenshot('signed-desktop')
js("(()=>{const s=document.querySelector('.placed-signature'),sc=document.querySelector('#page-scroller');sc.scrollTop=s.offsetTop-sc.clientHeight/2})()")
box=js("(()=>{const r=document.querySelector('.placed-signature').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
left_before=js("document.querySelector('.placed-signature').style.left")
call('Input.dispatchMouseEvent',dict(type='mousePressed',**box,button='left',clickCount=1))
call('Input.dispatchMouseEvent',dict(type='mouseMoved',x=box['x']+25,y=box['y']+35,button='left',buttons=1))
call('Input.dispatchMouseEvent',dict(type='mouseReleased',x=box['x']+25,y=box['y']+35,button='left',clickCount=1))
assert js("document.querySelector('.placed-signature').style.left") != left_before
width_before=js("document.querySelector('.placed-signature').getBoundingClientRect().width")
handle=js("(()=>{const r=document.querySelector('.resize-handle').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
call('Input.dispatchMouseEvent',dict(type='mousePressed',**handle,button='left',clickCount=1))
call('Input.dispatchMouseEvent',dict(type='mouseMoved',x=handle['x']+30,y=handle['y']+12,button='left',buttons=1))
call('Input.dispatchMouseEvent',dict(type='mouseReleased',x=handle['x']+30,y=handle['y']+12,button='left',clickCount=1))
assert js("document.querySelector('.placed-signature').getBoundingClientRect().width") > width_before
js("document.querySelector('#duplicate-signature').click()")
assert js("document.querySelectorAll('.placed-signature').length") == 2
js("document.querySelector('#delete-signature').click()")
assert js("document.querySelectorAll('.placed-signature').length") == 1
js("document.querySelector('#undo').click()")
wait_for("!document.querySelector('#page-loading').hidden === false && document.querySelectorAll('.placed-signature').length === 2")
js("document.querySelector('#redo').click()")
wait_for("!document.querySelector('#page-loading').hidden === false && document.querySelectorAll('.placed-signature').length === 1")
# Drag thumbnails using actual pointer events, then restore their initial order.
source=js("(()=>{const r=document.querySelectorAll('.thumbnail-preview')[2].getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
target=js("(()=>{const r=document.querySelectorAll('.thumbnail-preview')[0].getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+10}})()")
call('Input.dispatchMouseEvent',dict(type='mousePressed',**source,button='left',clickCount=1))
for step in range(1,9):
    call('Input.dispatchMouseEvent',dict(type='mouseMoved',x=source['x']+(target['x']-source['x'])*step/8,y=source['y']+(target['y']-source['y'])*step/8,button='left',buttons=1))
call('Input.dispatchMouseEvent',dict(type='mouseReleased',**target,button='left',clickCount=1))
assert js("[...document.querySelectorAll('.thumbnail')].map(e=>Number(e.dataset.page))") == [2,0,1]
js("document.querySelectorAll('.thumbnail')[0].dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,clientX:130,clientY:300}));document.querySelector('[data-page-action=last]').click()")
js("document.querySelectorAll('.thumbnail')[2].dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,clientX:130,clientY:300}));document.querySelector('[data-page-action=earlier]').click()")
assert js("[...document.querySelectorAll('.thumbnail')].map(e=>Number(e.dataset.page))") == [0,2,1]
js("document.querySelectorAll('.thumbnail')[1].dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,clientX:130,clientY:300}));document.querySelector('[data-page-action=last]').click()")
assert js("[...document.querySelectorAll('.thumbnail')].map(e=>Number(e.dataset.page))") == [0,1,2]

# Right-click page options, including reordering; double-click does not delete.
js("document.querySelectorAll('.thumbnail')[1].dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,clientX:130,clientY:300}))")
assert js("document.querySelector('#page-menu').hidden") is False
js("document.querySelector('[data-page-action=last]').click()")
assert js("[...document.querySelectorAll('.thumbnail')].map(e=>Number(e.dataset.page))") == [0,2,1]
js("document.querySelectorAll('.thumbnail')[2].dispatchEvent(new MouseEvent('dblclick',{bubbles:true}))")
assert js("document.querySelectorAll('.thumbnail').length") == 3
js("document.querySelectorAll('.thumbnail')[2].dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,clientX:130,clientY:300}));document.querySelector('[data-page-action=delete]').click()")
wait_for("document.querySelectorAll('.thumbnail').length === 2")

# Import the supplied JPEG and check transparent background in the resulting signature.
js("document.querySelector('#upload-tab').click()")
node=call('DOM.getDocument')['root']['nodeId']
file_node=call('DOM.querySelector',{'nodeId':node,'selector':'#signature-input'})['nodeId']
call('DOM.setFileInputFiles',{'nodeId':file_node,'files':[str(Path('Signature.jpeg').resolve())]})
wait_for("document.querySelector('#signature-image-preview').src.startsWith('data:image/png')")
js("document.querySelector('#add-signature').click()")
assert js("document.querySelectorAll('.placed-signature').length") == 2
assert js("(()=>{const i=document.querySelector('#signature-image-preview'),c=document.createElement('canvas');c.width=i.naturalWidth;c.height=i.naturalHeight;let x=c.getContext('2d');x.drawImage(i,0,0);return x.getImageData(0,0,1,1).data[3]===0})()")

# Edit the existing name, with actual source-object removal, then format it.
js("document.querySelector('#tool-edit-text').click()")
wait_for("document.querySelector('[aria-label=\"Edit text: Alex Morgan\"]') !== null")
js("document.querySelector('[aria-label=\"Edit text: Alex Morgan\"]').click();document.querySelector('#text-content').focus();document.querySelector('#text-content').select()")
call('Input.insertText',{'text':'Taylor Jordan'})
js("document.querySelector('#text-content').blur()")
wait_for("document.querySelector('#page-loading').hidden && document.querySelector('.placed-text')")
js("document.querySelector('#text-size').value='14';document.querySelector('#text-size').dispatchEvent(new Event('change'));document.querySelector('#text-color').value='#2b5a91';document.querySelector('#text-color').dispatchEvent(new Event('change'))")
assert js("document.querySelector('#text-content').value") == 'Taylor Jordan'
assert js("document.querySelectorAll('[aria-label=\"Edit text: Alex Morgan\"]').length") == 0

# Add and edit a new text box directly on the page.
js("document.querySelector('#tool-add-text').click()")
point=js("(()=>{const r=document.querySelector('#page-scroller').getBoundingClientRect();return {x:r.x+100,y:r.y+150}})()")
call('Input.dispatchMouseEvent',dict(type='mousePressed',**point,button='left',clickCount=1))
call('Input.dispatchMouseEvent',dict(type='mouseReleased',**point,button='left',clickCount=1))
assert js("document.activeElement.classList.contains('inline-text-editor')")
call('Input.insertText',{'text':'Added project note'})
js("document.activeElement.blur()")
assert js("document.querySelectorAll('.placed-text').length") == 2

# Add a regular image, keeping the existing signatures and text.
js("document.querySelector('#tool-image').click()")
file_node=call('DOM.querySelector',{'nodeId':node,'selector':'#image-input'})['nodeId']
call('DOM.setFileInputFiles',{'nodeId':file_node,'files':[str(Path('Signature.jpeg').resolve())]})
wait_for("document.querySelectorAll('.placed-signature').length === 3")
screenshot('editor-desktop')

# Export through the real UI and validate the downloaded file separately.
call('Browser.setDownloadBehavior',{'behavior':'allow','downloadPath':str(DOWNLOAD_DIR.resolve())})
js("document.querySelector('#download').click()")
wait_for("!document.querySelector('#download').disabled && document.querySelector('#toast').textContent.includes('saved')")
time.sleep(.5)
assert (DOWNLOAD_DIR/'Welcome agreement-edited.pdf').exists()
from pypdf import PdfReader
downloaded=PdfReader(DOWNLOAD_DIR/'Welcome agreement-edited.pdf')
assert 'Taylor Jordan' in downloaded.pages[0].extract_text()
assert 'Added project note' in downloaded.pages[0].extract_text()
assert downloaded.pages[0].extract_text().count('Alex Morgan')==1
assert 'Ready when you are.' in downloaded.pages[1].extract_text()
assert len(downloaded.pages[0].images)==3

call('Emulation.setDeviceMetricsOverride',dict(width=390,height=844,deviceScaleFactor=1,mobile=True))
js('window.scrollTo(0,0)')
time.sleep(.3)
assert js('document.documentElement.scrollWidth <= window.innerWidth')
screenshot('mobile')
js("document.querySelector('#remove-current-page').click()")
js("document.querySelector('[data-page-action=delete]').click()")
wait_for("document.querySelector('#page-counter').textContent==='Page 1 of 1'")
js("document.querySelector('#mobile-undo').click()")
wait_for("document.querySelector('#page-counter').textContent==='Page 1 of 2' && !document.querySelector('#page-loading').hidden === false")
# Restore the post-export state so replacing the document doesn't need confirmation.
js("document.querySelector('#download').click()")
wait_for("!document.querySelector('#download').disabled && document.querySelector('#toast').textContent.includes('saved')")
call('Emulation.setDeviceMetricsOverride',dict(width=1440,height=1100,deviceScaleFactor=1,mobile=False))

# Upload an actual PDF using the file picker.
file_node=call('DOM.querySelector',{'nodeId':node,'selector':'#pdf-input'})['nodeId']
call('DOM.setFileInputFiles',{'nodeId':file_node,'files':[str((DOWNLOAD_DIR/'Welcome agreement-edited.pdf').resolve())]})
wait_for("document.querySelector('#filename').textContent==='Welcome agreement-edited.pdf' && !document.querySelector('#page-loading').hidden === false")
assert js("document.querySelectorAll('.thumbnail').length") == 2
assert js("document.querySelector('#sample-badge').hidden") is True
js("document.querySelector('#start-over').click()")
wait_for("!!document.querySelector('.empty-state')")
assert js("document.querySelector('#download').disabled") is True
errors=[e for e in events if e.get('method')=='Runtime.exceptionThrown']
assert not errors, errors
print('PASS: signatures, movement/resizing, undo/redo, page menu/reorder/delete, existing text replacement, formatting, inline new text, image insertion, exported text/images/order, mobile layout/page menu/undo, PDF re-upload, close; no JavaScript exceptions.')
ws.close()
