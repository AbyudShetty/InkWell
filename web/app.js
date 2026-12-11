'use strict';

const paths = {
  pen:'m14 4 4 4M4 20l4-1L20 7a2.8 2.8 0 0 0-4-4L4 15l-1 6 5-2M5 15l4 4',
  cursor:'m5 3 14 10-7 1-3 7L5 3',text:'M4 5h16M12 5v15M8 20h8', 'text-plus':'M3 5h13M9 5v15M5 20h8m6-9v8m-4-4h8',
  'align-left':'M3 5h18M3 10h12M3 15h18M3 20h12','align-center':'M3 5h18M6 10h12M3 15h18M6 20h12','align-right':'M3 5h18M9 10h12M3 15h18M9 20h12',more:'M5 12h.01M12 12h.01M19 12h.01',
  upload:'M12 16V3m-4 4 4-4 4 4M4 15v5h16v-5', download:'M12 3v12m-4-4 4 4 4-4M4 16v5h16v-5',
  file:'M14 2H5v20h14V7l-5-5Zm0 0v6h5M8 12h8m-8 4h6', help:'M9.1 8a3 3 0 0 1 5.8 1c0 2-3 2-3 4m.1 4h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0',
  undo:'M9 5 4 10l5 5M4 10h10a6 6 0 0 1 0 12', redo:'m15 5 5 5-5 5m5-5H10a6 6 0 0 0 0 12',
  left:'m14 6-6 6 6 6', right:'m10 6 6 6-6 6', minus:'M5 12h14', plus:'M5 12h14m-7-7v14',
  expand:'M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5', layers:'m12 3 10 5-10 5L2 8l10-5ZM2 12l10 5 10-5M2 16l10 5 10-5',
  move:'M12 2v20M2 12h20M9 5l3-3 3 3M9 19l3 3 3-3M5 9l-3 3 3 3m14-6 3 3-3 3',
  image:'M3 3h18v18H3zM3 17l6-6 4 4 3-3 5 5M16 7h.01', reset:'M3 4v6h6M3 10a9 9 0 1 1 2 8',
  copy:'M9 9h12v12H9zM15 9V3H3v12h6', trash:'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
  shield:'m12 2 8 4v6c0 5-8 10-8 10S4 17 4 12V6l8-4Zm-4 10 3 3 5-6',
  lock:'M5 10h14v12H5zM8 10V6a4 4 0 0 1 8 0v4m-4 5v3', close:'m6 6 12 12M6 18 18 6', check:'m5 12 4 4L19 6'
};
const icon = name => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[name] || paths.file}"/></svg>`;
document.querySelectorAll('[data-icon]').forEach(el => el.innerHTML = icon(el.dataset.icon));
const $ = id => document.getElementById(id);
const state = { doc:null, name:'', pages:[], kept:[], current:0, signatures:[], selected:null, draft:null, history:[], future:[], dirty:false, busy:false, zoom:1, tool:'signature', content:new Map() };
let signatureMode = 'upload', uploadedImage = null, uploadedSource = null, ink = '#253d34';
let renderVersion = 0, pageObjectUrl = null, toastTimeout, pendingAction = null, drawing = false, lastPoint, hasInk = false;
const drawCanvas = $('signature-canvas'), ctx = drawCanvas.getContext('2d', {willReadFrequently:true});

function toast(message, error=false) {
  clearTimeout(toastTimeout);
  $('toast').textContent = message;
  $('toast').classList.toggle('error',error);
  $('toast').hidden=false;
  toastTimeout=setTimeout(()=>$('toast').hidden=true,error?6500:3500);
}
async function request(url,options={}) {
  let response;
  try { response=await fetch(url,options); }
  catch { throw new Error('The local app is unavailable. Keep the Inkwell launcher running, then try again.'); }
  if(!response.ok){ const data=await response.json().catch(()=>({}));throw new Error(data.error || 'Something went wrong. Please try again.'); }
  return response;
}
const snapshot=()=>structuredClone({signatures:state.signatures,kept:state.kept,current:state.current});
function remember(before=snapshot()) { state.history.push(before); if(state.history.length>50)state.history.shift(); state.future=[];state.dirty=true; updateControls(); }
function restore(from,to){if(state.busy||!from.length)return;to.push(snapshot());Object.assign(state,from.pop());state.selected=null;state.draft=null;state.dirty=true;renderThumbnails();showPage();updateControls();}
const selectedItem=()=>state.signatures.find(s=>s.id===state.selected)||state.draft;
function askBeforeReplace(action,closing=false){
  if(state.busy)return;
  if(!state.dirty){action();return;}
  pendingAction=action;
  $('replace-message').textContent=closing?'Closing this document will discard your current edits. Download your PDF first if you want to keep them.':'Opening another PDF will discard your current edits. Download your PDF first if you want to keep them.';
  $('replace-dialog').showModal();
}
$('cancel-replace').onclick=()=>{$('replace-dialog').close();pendingAction=null;};
$('confirm-replace').onclick=()=>{const action=pendingAction;pendingAction=null;$('replace-dialog').close();action?.();};
$('replace-dialog').addEventListener('cancel',()=>pendingAction=null);

function updateControls(){
  $('undo').disabled=state.busy||!state.history.length;
  $('redo').disabled=state.busy||!state.future.length;
  $('mobile-undo').disabled=$('undo').disabled;
  $('mobile-redo').disabled=$('redo').disabled;
  $('remove-current-page').disabled=state.busy||state.kept.length<2;
  $('download').disabled=state.busy||!state.doc;
  $('open-pdf').disabled=state.busy;
  const position=state.kept.indexOf(state.current);
  $('page-counter').textContent=state.doc?`Page ${position+1} of ${state.kept.length}`:'No document';
  $('previous-page').disabled=!state.doc||position<=0||state.busy;
  $('next-page').disabled=!state.doc||position>=state.kept.length-1||state.busy;
  $('page-total').textContent=state.kept.length;
  if(state.doc)$('file-meta').textContent=`${state.kept.length} ${state.kept.length===1?'page':'pages'}${state.dirty?' · Unsaved changes':' · Ready'}`;
  $('add-signature').disabled=!state.doc||state.busy||!(signatureMode==='draw'?hasInk:uploadedImage);
  $('start-over').disabled=!state.doc||state.busy;
  const selected=selectedItem();
  $('selection-tools').hidden=!selected;
  if(selected)$('signature-size').value=selected.width*100;
  $('canvas-hint').textContent=selected?'Drag to move · pull a corner to resize · Delete to remove':state.tool==='add-text'?'Click the page to add a text box.':state.tool==='edit-text'?'Click text to select it. Double-click to type directly.':'Select an item to move, resize, or edit it.';
  document.querySelectorAll('.tool-button').forEach(b=>b.disabled=state.busy||!state.doc);
  syncInspector();
}

async function openDocument(file=null){
  if(file&&file.size>50*1024*1024){toast('Please choose a PDF smaller than 50 MB.',true);return;}
  if(file&&!file.name.toLowerCase().endsWith('.pdf')&&file.type!=='application/pdf'){toast('Please choose a PDF file.',true);return;}
  state.busy=true;updateControls();
  try{
    const response=await request(file?'/api/open':'/api/sample',{method:'POST',body:file||undefined,headers:{'Content-Type':file?'application/pdf':'application/json'}});
    const data=await response.json();
    if(state.doc)fetch('/api/close',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:state.doc})}).catch(()=>{});
    Object.assign(state,{doc:data.id,pages:data.pages,name:file?file.name:'Welcome agreement.pdf',kept:data.pages.map((_,i)=>i),current:0,signatures:[],selected:null,draft:null,history:[],future:[],dirty:false,zoom:1,content:new Map()});
    $('filename').textContent=state.name;$('sample-badge').hidden=!!file;
    $('page-shell').hidden=false;document.querySelector('.empty-state')?.remove();
    $('zoom-level').textContent='Fit';renderThumbnails();await showPage();
    if(file)toast('PDF opened.');
  }catch(error){toast(error.message,true);if(!state.doc)showEmpty();}
  finally{state.busy=false;updateControls();$('pdf-input').value='';}
}

function pageUrl(index,width){return `/api/page?id=${encodeURIComponent(state.doc)}&page=${index}&width=${width}`;}
function renderThumbnails(){
  const root=$('thumbnails');root.replaceChildren();
  state.kept.forEach((index,position)=>{
    const item=document.createElement('div');item.className=`thumbnail${index===state.current?' active':''}`;item.dataset.page=index;
    item.draggable=true;
    const select=document.createElement('button');select.className='thumbnail-select';select.setAttribute('aria-label',`View page ${position+1} (original page ${index+1})`);select.setAttribute('aria-current',index===state.current?'page':'false');
    const preview=document.createElement('span');preview.className='thumbnail-preview';
    const img=document.createElement('img');img.src=pageUrl(index,180);img.alt='';img.loading='lazy';img.draggable=false;preview.append(img);
    if(state.signatures.some(s=>s.page===index)){const marker=document.createElement('span');marker.className='signed-marker';marker.innerHTML=icon('check');preview.append(marker);}
    const label=document.createElement('span');label.className='thumbnail-label';label.textContent=`Page ${position+1}`;
    select.append(preview,label);select.onclick=()=>navigateTo(index);
    const more=document.createElement('button');more.className='thumbnail-menu';more.setAttribute('aria-label',`Options for page ${position+1}`);more.setAttribute('aria-haspopup','menu');more.innerHTML=icon('more');
    more.onclick=event=>{event.stopPropagation();const r=more.getBoundingClientRect();openPageMenu(index,r.right,r.bottom);};
    item.addEventListener('contextmenu',event=>{event.preventDefault();openPageMenu(index,event.clientX,event.clientY);});
    item.addEventListener('dragstart',event=>{draggedPage=index;event.dataTransfer.effectAllowed='move';event.dataTransfer.setData('application/x-inkwell-page',String(index));item.classList.add('dragging');});
    item.addEventListener('dragover',event=>{if(draggedPage===null)return;event.preventDefault();event.dataTransfer.dropEffect='move';const r=item.getBoundingClientRect();item.classList.toggle('drop-after',event.clientY>r.top+r.height/2);item.classList.toggle('drop-before',event.clientY<=r.top+r.height/2);});
    item.addEventListener('dragleave',()=>item.classList.remove('drop-before','drop-after'));
    item.addEventListener('drop',event=>{if(draggedPage===null)return;event.preventDefault();event.stopPropagation();const r=item.getBoundingClientRect(),after=event.clientY>r.top+r.height/2;const order=state.kept.filter(p=>p!==draggedPage);order.splice(order.indexOf(index)+(after?1:0),0,draggedPage);if(index!==draggedPage)reorderPages(order);finishPageDrag();});
    item.addEventListener('dragend',finishPageDrag);item.append(select,more);root.append(item);
  });
}
async function showPage(){
  if(!state.doc)return;
  const version=++renderVersion;
  const current=state.current;
  const page=state.pages[current];
  $('page-loading').hidden=false;$('signature-layer').hidden=true;
  $('page-shell').style.aspectRatio=`${page.width} / ${page.height}`;
  setZoom(state.zoom);updateControls();
  document.querySelectorAll('.thumbnail').forEach(el=>{el.classList.toggle('active',Number(el.dataset.page)===current);el.querySelector('button').setAttribute('aria-current',Number(el.dataset.page)===current?'page':'false');});
  try{
    const removed=state.signatures.filter(s=>s.page===current&&s.source!==undefined).map(s=>s.source);
    const result=removed.length?await request('/api/preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:state.doc,page:current,removed})}):await request(pageUrl(current,1500));const blob=await result.blob();
    if(version!==renderVersion)return;
    const url=URL.createObjectURL(blob);const image=new Image();image.src=url;
    await image.decode().catch(()=>{URL.revokeObjectURL(url);throw new Error('This page could not be displayed. Please try another PDF.');});
    if(version!==renderVersion){URL.revokeObjectURL(url);return;}
    if(pageObjectUrl)URL.revokeObjectURL(pageObjectUrl);pageObjectUrl=url;
    $('pdf-page').src=url;$('pdf-page').alt=`Page ${current+1} of ${state.name}`;
    $('page-loading').hidden=true;$('signature-layer').hidden=false;renderPlacements();await loadSourceContent(current,version);
  }catch(error){if(version===renderVersion){$('page-loading').hidden=true;toast(error.message,true);}}
}
function navigateTo(index){if(state.busy||!state.kept.includes(index))return;state.current=index;state.selected=null;state.draft=null;$('source-layer').replaceChildren();$('page-scroller').scrollTop=0;showPage();}
function removePage(index){if(state.busy||state.kept.length<2)return;remember();const position=state.kept.indexOf(index);state.kept=state.kept.filter(p=>p!==index);state.signatures=state.signatures.filter(s=>s.page!==index);if(state.current===index)state.current=state.kept[Math.min(position,state.kept.length-1)];state.selected=null;state.draft=null;renderThumbnails();showPage();toast('Page deleted. Use Undo to restore it.');}
function setZoom(value){state.zoom=Math.max(.6,Math.min(2.5,value));$('page-shell').style.width=`${state.zoom*100}%`;$('zoom-level').textContent=state.zoom===1?'Fit':`${Math.round(state.zoom*100)}%`;}
$('previous-page').onclick=()=>navigateTo(state.kept[state.kept.indexOf(state.current)-1]);
$('next-page').onclick=()=>navigateTo(state.kept[state.kept.indexOf(state.current)+1]);
$('remove-current-page').innerHTML=icon('more');$('remove-current-page').setAttribute('aria-label','Current page options');$('remove-current-page').title='Page options';
$('remove-current-page').onclick=()=>{const r=$('remove-current-page').getBoundingClientRect();openPageMenu(state.current,r.left,r.bottom);};
$('zoom-out').onclick=()=>setZoom(state.zoom-.15);$('zoom-in').onclick=()=>setZoom(state.zoom+.15);$('zoom-fit').onclick=()=>setZoom(1);
$('undo').onclick=()=>restore(state.history,state.future);$('redo').onclick=()=>restore(state.future,state.history);
$('mobile-undo').onclick=()=>$('undo').click();$('mobile-redo').onclick=()=>$('redo').click();
$('open-pdf').onclick=()=>$('pdf-input').click();
$('pdf-input').onchange=()=>{const file=$('pdf-input').files[0];if(file)askBeforeReplace(()=>openDocument(file));};

function switchMode(mode){signatureMode=mode;for(const name of ['draw','upload']){const active=name===mode;$(name+'-panel').hidden=!active;$(name+'-tab').classList.toggle('active',active);$(name+'-tab').setAttribute('aria-selected',String(active));$(name+'-tab').tabIndex=active?0:-1;}updateControls();}
$('draw-tab').onclick=()=>switchMode('draw');$('upload-tab').onclick=()=>switchMode('upload');
document.querySelector('.signature-tabs').addEventListener('keydown',event=>{if(['ArrowLeft','ArrowRight','Home','End'].includes(event.key)){event.preventDefault();switchMode(event.key==='Home'?'draw':event.key==='End'?'upload':signatureMode==='draw'?'upload':'draw');$(signatureMode+'-tab').focus();}});
function drawPoint(event){const box=drawCanvas.getBoundingClientRect();return{x:(event.clientX-box.left)*drawCanvas.width/box.width,y:(event.clientY-box.top)*drawCanvas.height/box.height};}
drawCanvas.addEventListener('pointerdown',event=>{
  if(event.button!==0)return;event.preventDefault();drawing=true;drawCanvas.setPointerCapture(event.pointerId);lastPoint=drawPoint(event);
  ctx.strokeStyle=ink;ctx.fillStyle=ink;ctx.lineWidth=2.2*drawCanvas.width/drawCanvas.getBoundingClientRect().width;ctx.lineCap='round';ctx.lineJoin='round';
  ctx.beginPath();ctx.arc(lastPoint.x,lastPoint.y,ctx.lineWidth/2,0,Math.PI*2);ctx.fill();hasInk=true;$('draw-placeholder').hidden=true;updateControls();
});
drawCanvas.addEventListener('pointermove',event=>{if(!drawing)return;const points=event.getCoalescedEvents?.()||[event];for(const item of points){const p=drawPoint(item);ctx.beginPath();ctx.moveTo(lastPoint.x,lastPoint.y);ctx.lineTo(p.x,p.y);ctx.stroke();lastPoint=p;}});
function finishDrawing(){drawing=false;}drawCanvas.addEventListener('pointerup',finishDrawing);drawCanvas.addEventListener('pointercancel',finishDrawing);drawCanvas.addEventListener('lostpointercapture',finishDrawing);
$('clear-signature').onclick=()=>{ctx.clearRect(0,0,drawCanvas.width,drawCanvas.height);hasInk=false;$('draw-placeholder').hidden=false;updateControls();};
document.querySelectorAll('.color-swatch').forEach(button=>button.onclick=()=>{
  ink=button.dataset.color;document.querySelectorAll('.color-swatch').forEach(b=>{b.classList.toggle('selected',b===button);b.setAttribute('aria-pressed',String(b===button));});
  if(hasInk){ctx.globalCompositeOperation='source-in';ctx.fillStyle=ink;ctx.fillRect(0,0,drawCanvas.width,drawCanvas.height);ctx.globalCompositeOperation='source-over';}
});
function cropSignature(source){
  const c=source.getContext('2d',{willReadFrequently:true}),{width:w,height:h}=source;const pixels=c.getImageData(0,0,w,h);let left=w,top=h,right=-1,bottom=-1;
  for(let y=0;y<h;y++)for(let x=0;x<w;x++)if(pixels.data[(y*w+x)*4+3]>35){left=Math.min(left,x);right=Math.max(right,x);top=Math.min(top,y);bottom=Math.max(bottom,y);}
  if(right<left)throw new Error('No signature found. Try a darker signature or turn off background removal.');
  const result=document.createElement('canvas');result.width=right-left+17;result.height=bottom-top+17;
  result.getContext('2d').drawImage(source,left,top,right-left+1,bottom-top+1,8,8,right-left+1,bottom-top+1);
  return{image:result.toDataURL('image/png'),ratio:result.width/result.height};
}
function prepareUploadedSignature(){
  if(!uploadedSource)return;
  try{
    const c=document.createElement('canvas');const factor=Math.min(1,1400/Math.max(uploadedSource.naturalWidth,uploadedSource.naturalHeight));
    c.width=Math.round(uploadedSource.naturalWidth*factor);c.height=Math.round(uploadedSource.naturalHeight*factor);const context=c.getContext('2d',{willReadFrequently:true});context.drawImage(uploadedSource,0,0,c.width,c.height);
    if($('remove-background').checked){const pixels=context.getImageData(0,0,c.width,c.height);for(let i=0;i<pixels.data.length;i+=4){const light=Math.min(pixels.data[i],pixels.data[i+1],pixels.data[i+2]);pixels.data[i+3]=Math.round(pixels.data[i+3]*Math.max(0,Math.min(1,(245-light)/65)));}context.putImageData(pixels,0,0);}
    uploadedImage=cropSignature(c);$('signature-image-preview').src=uploadedImage.image;$('choose-signature').hidden=true;$('uploaded-preview').hidden=false;
  }catch(error){uploadedImage=null;$('signature-image-preview').removeAttribute('src');toast(error.message,true);}
  updateControls();
}
async function loadDefaultSignature(){
  const image = new Image();
  image.src = '/signature.jpg';
  try { await image.decode(); } catch { return; }
  if (uploadedSource) return;
  uploadedSource = image;
  prepareUploadedSignature();
}
$('choose-signature').onclick=()=>$('signature-input').click();$('replace-signature').onclick=()=>$('signature-input').click();$('remove-background').onchange=prepareUploadedSignature;
$('signature-input').onchange=async()=>{
  const file=$('signature-input').files[0];if(!file)return;
  if(!['image/png','image/jpeg'].includes(file.type)){toast('Choose a PNG or JPG signature image.',true);return;}
  if(file.size>10*1024*1024){toast('Choose a signature image smaller than 10 MB.',true);return;}
  const url=URL.createObjectURL(file);
  try{const image=new Image();image.src=url;await image.decode();if(image.naturalWidth*image.naturalHeight>30_000_000)throw new Error('Please use an image smaller than 30 megapixels.');uploadedSource=image;prepareUploadedSignature();}
  catch(error){toast(error.message==='The source image cannot be decoded.'?'This image could not be opened. Try another PNG or JPG.':error.message,true);}
  finally{URL.revokeObjectURL(url);$('signature-input').value='';}
};

function addSignature(){
  if(!state.doc||state.busy)return;
  try{
    let asset=uploadedImage;
    if(signatureMode==='draw'){
      const source=document.createElement('canvas'),rect=drawCanvas.getBoundingClientRect();
      source.width=900;source.height=Math.round(900*rect.height/rect.width);
      source.getContext('2d').drawImage(drawCanvas,0,0,source.width,source.height);
      asset=cropSignature(source);
    }
    if(!asset)return;
    remember();const page=state.pages[state.current];let width=.32,height=width*page.width/(page.height*asset.ratio);
    if(height>.35){height=.35;width=height*page.height*asset.ratio/page.width;}
    const signature={id:crypto.randomUUID(),kind:'signature',page:state.current,image:asset.image,x:(1-width)/2,y:visiblePageY(height),width,height};
    signature.y=Math.min(signature.y,1-height);state.signatures.push(signature);state.selected=signature.id;renderPlacements();renderThumbnails();updateControls();
    toast('Signature added.');
  }catch(error){toast(error.message,true);}
}
$('add-signature').onclick=addSignature;
function applyPosition(el,s){el.style.left=`${s.x*100}%`;el.style.top=`${s.y*100}%`;el.style.width=`${s.width*100}%`;el.style.height=`${s.height*100}%`;}
function selectSignature(id){state.selected=id;state.draft=null;document.querySelectorAll('.placed-element').forEach(el=>el.classList.toggle('selected',el.dataset.id===id));updateControls();renderSourceTargets();}
function renderPlacements(){
  const layer=$('signature-layer');layer.replaceChildren();
  state.signatures.filter(s=>s.page===state.current&&s.kind!=='deleted').forEach(s=>{
    const el=document.createElement('div');el.className=`placed-element ${s.kind==='text'?'placed-text':'placed-signature'}${s.id===state.selected?' selected':''}`;el.dataset.id=s.id;el.tabIndex=0;el.setAttribute('role','button');el.setAttribute('aria-label',`${s.kind||'Signature'}. Drag to move, use arrow keys to adjust, or Delete to remove.`);
    if(s.kind==='text'){const canvas=document.createElement('canvas');canvas.className='text-render';el.append(canvas);paintText(canvas,s);el.addEventListener('dblclick',event=>{event.preventDefault();startInlineEdit(s,el);});}
    else{const img=document.createElement('img');img.src=s.image;img.draggable=false;img.alt=s.kind==='image'?'Image':'Your signature';el.append(img);}
    const handle=document.createElement('span');handle.className='resize-handle';handle.setAttribute('aria-hidden','true');el.append(handle);applyPosition(el,s);
    el.addEventListener('focus',()=>selectSignature(s.id));el.addEventListener('pointerdown',event=>startDrag(event,el,s));layer.append(el);
  });renderSourceTargets();updateControls();
}
function startDrag(event,el,s){
  if(event.button!==0||state.busy||event.target.isContentEditable)return;event.preventDefault();event.stopPropagation();selectSignature(s.id);el.focus({preventScroll:true});
  const before=snapshot(),start={...s},box=$('signature-layer').getBoundingClientRect(),x=event.clientX,y=event.clientY,resizing=event.target.classList.contains('resize-handle');let changed=false;
  el.setPointerCapture(event.pointerId);
  function move(e){
    const dx=(e.clientX-x)/box.width,dy=(e.clientY-y)/box.height;
    if(resizing&&s.kind==='text'){s.width=Math.max(.03,Math.min(1-s.x,start.width+dx));s.height=Math.max(.015,Math.min(1-s.y,start.height+dy));paintText(el.querySelector('canvas'),s);}
    else if(resizing){const ratio=start.height/start.width;const maxWidth=Math.min(1-start.x,(1-start.y)/ratio);s.width=Math.max(Math.min(.03,maxWidth),Math.min(maxWidth,start.width+Math.max(dx,dy/ratio)));s.height=s.width*ratio;}
    else{s.x=Math.max(0,Math.min(1-s.width,start.x+dx));s.y=Math.max(0,Math.min(1-s.height,start.y+dy));}
    changed=changed||Math.abs(dx)+Math.abs(dy)>.002;applyPosition(el,s);updateControls();
  }
  function end(){el.removeEventListener('pointermove',move);el.removeEventListener('pointerup',end);el.removeEventListener('pointercancel',end);el.removeEventListener('lostpointercapture',end);if(changed)remember(before);}
  el.addEventListener('pointermove',move);el.addEventListener('pointerup',end);el.addEventListener('pointercancel',end);el.addEventListener('lostpointercapture',end);
}
$('page-shell').addEventListener('pointerdown',event=>{if(event.button!==0||event.target.closest('.placed-element,.source-hit'))return;if(state.tool==='add-text'){event.preventDefault();const r=$('page-shell').getBoundingClientRect();addText((event.clientX-r.left)/r.width,(event.clientY-r.top)/r.height);}else selectSignature(null);});
function removeSelected(){const s=selectedItem();if(!s||state.busy)return;remember();state.signatures=state.signatures.filter(e=>e.id!==s.id);if(s.source!==undefined)state.signatures.push({...s,kind:'deleted'});state.selected=null;state.draft=null;renderPlacements();renderThumbnails();if(s.source!==undefined)showPage();updateControls();}
$('delete-signature').onclick=removeSelected;
$('duplicate-signature').onclick=()=>{const original=selectedItem();if(!original||state.busy)return;if(original.kind==='image'&&!original.image){toast('Use Replace image before duplicating this original image.');return;}remember();const copy={...original,id:crypto.randomUUID(),x:Math.min(1-original.width,original.x+.03),y:Math.min(1-original.height,original.y+.04)};delete copy.source;state.signatures.push(copy);state.selected=copy.id;state.draft=null;renderPlacements();renderThumbnails();};
let sizeSnapshot=null;
$('signature-size').addEventListener('input',()=>{
  let s=selectedItem();if(!s||s.kind==='image'&&!s.image)return;if(!sizeSnapshot)sizeSnapshot=snapshot();s=ensureMutable();
  const ratio=s.height/s.width,maxWidth=Math.min(1-s.x,(1-s.y)/ratio);s.width=Math.min(Number($('signature-size').value)/100,maxWidth);s.height=s.width*ratio;
  const el=document.querySelector(`.placed-element[data-id="${s.id}"]`);if(el){applyPosition(el,s);if(s.kind==='text')paintText(el.querySelector('canvas'),s);}
});
$('signature-size').addEventListener('change',()=>{if(sizeSnapshot){remember(sizeSnapshot);sizeSnapshot=null;}updateControls();});

$('download').onclick=async()=>{
  if(state.busy||!state.doc)return;state.busy=true;updateControls();const label=$('download').querySelector('span:last-child');label.textContent='Preparing…';
  try{
    const signatures=[],elements=state.signatures.map(s=>s.kind==='text'?{...s,lines:wrapText(s)}:s.kind==='signature'||!s.kind?{...s,kind:'image'}:s);
    const response=await request('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:state.doc,pages:state.kept,signatures,elements})});
    const blob=await response.blob();const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=state.name.replace(/\.pdf$/i,'')+'-edited.pdf';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),15000);state.dirty=false;toast('PDF saved.');
  }catch(error){toast(error.message,true);}
  finally{state.busy=false;label.textContent='Download PDF';updateControls();}
};
function showEmpty(){
  ++renderVersion;$('page-shell').hidden=true;document.querySelector('.empty-state')?.remove();
  const empty=document.createElement('div');empty.className='empty-state';empty.innerHTML=`${icon('file')}<h2>Open a PDF</h2><p>Drop a file here to start editing.</p><button class="button button-primary">Choose PDF ${icon('upload')}</button><button class="text-button">Try the sample document</button>`;
  empty.querySelector('.button').onclick=()=>$('pdf-input').click();empty.querySelector('.text-button').onclick=()=>openDocument();$('page-scroller').append(empty);
}
async function closeDocument(){
  try{await request('/api/close',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:state.doc})});}
  catch(error){toast(error.message,true);return;}
  Object.assign(state,{doc:null,pages:[],kept:[],signatures:[],selected:null,draft:null,history:[],future:[],dirty:false,content:new Map()});
  $('filename').textContent='No document';$('sample-badge').hidden=true;$('file-meta').textContent='Open a PDF to begin.';
  if(pageObjectUrl){URL.revokeObjectURL(pageObjectUrl);pageObjectUrl=null;}$('pdf-page').removeAttribute('src');$('source-layer').replaceChildren();$('signature-layer').replaceChildren();$('thumbnails').replaceChildren();showEmpty();updateControls();toast('Document closed.');
}
$('start-over').onclick=()=>askBeforeReplace(closeDocument,true);
$('help-button').onclick=()=>$('help-dialog').showModal();document.querySelectorAll('.dialog-close,.dialog-done').forEach(button=>button.onclick=()=>$('help-dialog').close());
let dragDepth=0;
window.addEventListener('dragenter',event=>{if(event.dataTransfer?.types.includes('Files')){event.preventDefault();dragDepth++;$('drop-overlay').hidden=false;}});
window.addEventListener('dragleave',()=>{dragDepth=Math.max(0,dragDepth-1);if(!dragDepth)$('drop-overlay').hidden=true;});
window.addEventListener('dragover',event=>{if(event.dataTransfer?.types.includes('Files'))event.preventDefault();});
window.addEventListener('drop',event=>{event.preventDefault();dragDepth=0;$('drop-overlay').hidden=true;const file=event.dataTransfer.files[0];if(file)askBeforeReplace(()=>openDocument(file));});
window.addEventListener('blur',()=>{dragDepth=0;$('drop-overlay').hidden=true;});
window.addEventListener('keydown',event=>{
  const editing=['INPUT','TEXTAREA','SELECT'].includes(document.activeElement.tagName)||document.activeElement.isContentEditable;if(editing||document.querySelector('dialog[open]'))return;
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='z'){event.preventDefault();event.shiftKey?restore(state.future,state.history):restore(state.history,state.future);return;}
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='y'){event.preventDefault();restore(state.future,state.history);return;}
  if(event.key==='Escape'){selectSignature(null);return;}
  if(['Delete','Backspace'].includes(event.key)&&state.selected){event.preventDefault();removeSelected();return;}
  const s=state.signatures.find(s=>s.id===state.selected);
  if(s&&['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(event.key)){event.preventDefault();remember();const n=event.shiftKey?.015:.002;s.x=Math.max(0,Math.min(1-s.width,s.x+({'ArrowLeft':-n,'ArrowRight':n}[event.key]||0)));s.y=Math.max(0,Math.min(1-s.height,s.y+({'ArrowUp':-n,'ArrowDown':n}[event.key]||0)));const el=document.querySelector(`.placed-element[data-id="${s.id}"]`);if(el)applyPosition(el,s);}
});
window.addEventListener('beforeunload',event=>{if(state.dirty){event.preventDefault();event.returnValue='';}});
window.addEventListener('pagehide',()=>{if(state.doc)navigator.sendBeacon('/api/close',new Blob([JSON.stringify({id:state.doc})],{type:'application/json'}));});

// Page organization. The original page number remains the identity of its edits.
let draggedPage=null, menuPage=null;
function finishPageDrag(){draggedPage=null;document.querySelectorAll('.thumbnail').forEach(el=>el.classList.remove('dragging','drop-before','drop-after'));}
function reorderPages(order){if(state.busy||JSON.stringify(order)===JSON.stringify(state.kept))return;remember();state.kept=order;renderThumbnails();updateControls();}
function closePageMenu(){ $('page-menu').hidden=true; }
function openPageMenu(page,x,y){
  if(state.busy||!state.kept.includes(page))return;
  menuPage=page;const position=state.kept.indexOf(page),menu=$('page-menu');
  $('page-menu-title').textContent=`Page ${position+1}`;
  menu.querySelectorAll('button').forEach(b=>{const action=b.dataset.pageAction;b.disabled=action==='delete'?state.kept.length===1:['earlier','first'].includes(action)?position===0:position===state.kept.length-1;});
  menu.hidden=false;menu.style.left=`${Math.max(8,Math.min(x,window.innerWidth-menu.offsetWidth-8))}px`;menu.style.top=`${Math.max(8,Math.min(y,window.innerHeight-menu.offsetHeight-8))}px`;
  menu.querySelector('button:not(:disabled)')?.focus({preventScroll:true});
}
$('page-menu').querySelectorAll('button').forEach(button=>button.onclick=()=>{
  const page=menuPage,action=button.dataset.pageAction;closePageMenu();if(action==='delete'){removePage(page);return;}
  const position=state.kept.indexOf(page),order=state.kept.filter(p=>p!==page);
  const target=action==='first'?0:action==='last'?order.length:action==='earlier'?position-1:position+1;
  order.splice(target,0,page);reorderPages(order);
});
$('page-menu').addEventListener('keydown',event=>{
  if(event.key==='Escape'){closePageMenu();return;}
  if(['ArrowDown','ArrowUp','Home','End'].includes(event.key)){event.preventDefault();const buttons=[...$('page-menu').querySelectorAll('button:not(:disabled)')],i=buttons.indexOf(document.activeElement);buttons[event.key==='Home'?0:event.key==='End'?buttons.length-1:(i+(event.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length]?.focus();}
});
document.addEventListener('pointerdown',event=>{if(!event.target.closest('#page-menu,.thumbnail-menu,#remove-current-page'))closePageMenu();});
window.addEventListener('resize',closePageMenu);
$('page-scroller').addEventListener('contextmenu',event=>{if(!state.doc)return;event.preventDefault();openPageMenu(state.current,event.clientX,event.clientY);});

// Text and image inspector.
const fontFamilies={sans:'Arial',serif:'Times New Roman',mono:'Courier New'};
let textInputSession=false, replacingImage=false;
function setTool(tool){
  state.tool=tool;state.selected=null;state.draft=null;
  document.querySelectorAll('[data-tool]').forEach(button=>{const active=button.dataset.tool===tool;button.classList.toggle('active',active);button.setAttribute('aria-pressed',String(active));});
  $('tool-hint').textContent=({select:'Select an item to move or resize.', 'edit-text':'Click existing text to edit it.', 'add-text':'Click the page to place a text box.', signature:'Add your signature, draw, or upload an image.'})[tool]||'';
  $('page-shell').classList.toggle('adding-text',tool==='add-text');renderPlacements();
}
document.querySelectorAll('[data-tool]').forEach(button=>button.onclick=()=>setTool(button.dataset.tool));
function syncInspector(){
  const item=selectedItem(),isText=item?.kind==='text',isImage=item?.kind==='image';
  const signature=!isText&&!isImage&&(state.tool==='signature'||item?.kind==='signature');
  $('inspector-title').textContent=isText?'Text':isImage?'Image':signature?'Signature':'Properties';
  $('inspector-icon').innerHTML=icon(isText?'text':isImage?'image':signature?'pen':'cursor');
  $('text-properties').hidden=!isText;$('image-properties').hidden=!isImage;$('signature-properties').hidden=!signature;
  $('inspector-empty').hidden=!!item||signature;
  $('signature-size').disabled=!!item&&isImage&&!item.image;
  if(isText){
    if(document.activeElement!==$('text-content'))$('text-content').value=item.text;
    if(document.activeElement!==$('text-size'))$('text-size').value=Math.round(item.fontSize*10)/10;
    $('text-font').value=item.font;$('text-color').value=item.color;
    for(const name of ['bold','italic']){$('text-'+name).classList.toggle('active',!!item[name]);$('text-'+name).setAttribute('aria-pressed',String(!!item[name]));}
    document.querySelectorAll('.alignment-button').forEach(b=>{const active=(item.align||'left')===b.dataset.align;b.classList.toggle('active',active);b.setAttribute('aria-pressed',String(active));});
    const lines=wrapText(item),page=state.pages[item.page];$('text-overflow').hidden=lines.length*item.fontSize*1.25<=item.height*page.height+.1;
  }
  if(isImage){$('selected-image-preview').parentElement.hidden=!item.image;if(item.image)$('selected-image-preview').src=item.image;}
}
function ensureMutable(refresh=true){
  if(state.draft){const item={...state.draft};state.signatures.push(item);state.selected=item.id;state.draft=null;if(refresh)showPage();return item;}
  return selectedItem();
}
function textFont(item){return `${item.italic?'italic ':''}${item.bold?'bold ':''}${item.fontSize}px "${fontFamilies[item.font]||'Arial'}"`;}
function wrapText(item){
  const page=state.pages[item.page];if(!page)return[item.text||''];const measure=document.createElement('canvas').getContext('2d');measure.font=textFont(item);
  const width=item.width*page.width,lines=[];
  for(const paragraph of (item.text||'').replace(/\r/g,'').split('\n')){
    if(!paragraph){lines.push('');continue;}
    let line='';
    for(const token of paragraph.match(/\S+\s*|\s+/g)||[]){
      if(line&&measure.measureText(line+token).width>width){lines.push(line.trimEnd());line='';}
      if(measure.measureText(token.trimEnd()).width>width){for(const char of token){if(line&&measure.measureText(line+char).width>width){lines.push(line);line='';}line+=char;}}
      else line+=token;
    }
    lines.push(line.trimEnd());
  }
  return lines;
}
function paintText(canvas,item){
  if(!canvas)return;const page=state.pages[item.page],width=item.width*page.width,height=item.height*page.height,scale=2;
  canvas.width=Math.max(1,Math.ceil(width*scale));canvas.height=Math.max(1,Math.ceil(height*scale));
  const c=canvas.getContext('2d');c.scale(scale,scale);c.font=textFont(item);c.fillStyle=item.color;c.textBaseline='alphabetic';
  c.textAlign=item.align||'left';const x=item.align==='center'?width/2:item.align==='right'?width:0;
  wrapText(item).forEach((line,i)=>c.fillText(line,x,item.fontSize*.9+i*item.fontSize*1.25));
}
function fitTextBox(item){
  const page=state.pages[item.page];
  if(item.source!==undefined&&!item.text.includes('\n')){
    const c=document.createElement('canvas').getContext('2d');c.font=textFont(item);
    item.width=Math.min(1-item.x,Math.max(item.width,(c.measureText(item.text).width+2)/page.width));
  }
  item.height=Math.min(1-item.y,Math.max(item.height,wrapText(item).length*item.fontSize*1.25/page.height));
}
function visiblePageY(height=.1){
  const shell=$('page-shell').getBoundingClientRect(),scroller=$('page-scroller').getBoundingClientRect();
  return Math.max(0,Math.min(1-height,(scroller.top+scroller.height/2-shell.top)/shell.height-height/2));
}
function addText(x=.15,y=visiblePageY()){
  if(!state.doc||state.busy)return;remember();
  x=Math.max(0,Math.min(.94,x));y=Math.max(0,Math.min(.97,y));
  const item={id:crypto.randomUUID(),kind:'text',page:state.current,text:'Type here',x:Math.max(0,Math.min(.9,x)),y:Math.max(0,Math.min(.95,y)),width:Math.min(.4,1-x),height:Math.min(.12,1-y),font:'sans',fontSize:14,color:'#303b33',bold:false,italic:false,align:'left'};
  state.signatures.push(item);setTool('select');state.selected=item.id;renderPlacements();renderThumbnails();
  startInlineEdit(item,document.querySelector(`.placed-element[data-id="${item.id}"]`),true);
}
async function loadSourceContent(page,version){
  const doc=state.doc;
  if(!state.content.has(page)){
    const response=await request(`/api/content?id=${encodeURIComponent(doc)}&page=${page}`),data=await response.json();
    if(state.doc!==doc)return;state.content.set(page,data.objects);
  }
  if(version===renderVersion)renderSourceTargets();
}
function renderSourceTargets(){
  const layer=$('source-layer');layer.replaceChildren();
  if(!['select','edit-text'].includes(state.tool))return;
  if(state.tool==='edit-text'&&state.content.has(state.current))$('tool-hint').textContent=(state.content.get(state.current)||[]).some(o=>o.kind==='text')?'Click existing text to edit it.':'No editable text found. Use Add text for scanned or outlined pages.';
  const changed=new Set(state.signatures.filter(s=>s.page===state.current&&s.source!==undefined).map(s=>s.source));
  for(const obj of state.content.get(state.current)||[]){
    if(changed.has(obj.source))continue;
    if(state.tool==='edit-text'&&obj.kind!=='text')continue;
    const button=document.createElement('button');button.className=`source-hit ${state.tool==='edit-text'?'show-outline':''}${state.draft?.source===obj.source?' source-selected':''}`;button.dataset.source=obj.source;
    button.title=obj.kind==='text'?'Click to edit text':'Select original image';button.setAttribute('aria-label',obj.kind==='text'?`Edit text: ${obj.text.slice(0,90)}`:'Select original image');applyPosition(button,obj);
    button.addEventListener('pointerdown',event=>event.stopPropagation());
    button.onclick=event=>{event.stopPropagation();state.draft={...obj,id:`original-${obj.page}-${obj.source}`};state.selected=state.draft.id;document.querySelectorAll('.placed-element').forEach(el=>el.classList.remove('selected'));updateControls();layer.querySelectorAll('.source-hit').forEach(el=>el.classList.toggle('source-selected',el===button));};
    button.ondblclick=async event=>{if(obj.kind!=='text')return;event.preventDefault();remember();const item=ensureMutable(false);await showPage();const el=document.querySelector(`.placed-element[data-id="${item.id}"]`);if(el)startInlineEdit(item,el);};
    layer.append(button);
  }
}
function changeText(changes,session=false){
  const selected=selectedItem();if(!selected||selected.kind!=='text')return;
  if(!session||!textInputSession){remember();if(session)textInputSession=true;}
  const item=ensureMutable();Object.assign(item,changes);fitTextBox(item);
  const el=document.querySelector(`.placed-element[data-id="${item.id}"]`);
  if(el){applyPosition(el,item);paintText(el.querySelector('canvas'),item);}else renderPlacements();
  updateControls();
}
$('text-content').addEventListener('input',()=>changeText({text:$('text-content').value},true));
$('text-content').addEventListener('blur',()=>textInputSession=false);
$('text-size').addEventListener('change',()=>{const size=Number($('text-size').value);if(size>=1&&size<=200)changeText({fontSize:size});else syncInspector();});
$('text-font').onchange=()=>changeText({font:$('text-font').value});
$('text-color').onchange=()=>changeText({color:$('text-color').value});
for(const name of ['bold','italic'])$('text-'+name).onclick=()=>changeText({[name]:!selectedItem()?.[name]});
document.querySelectorAll('.alignment-button').forEach(b=>b.onclick=()=>changeText({align:b.dataset.align}));
function startInlineEdit(item,el,selectAll=false){
  if(!el||el.querySelector('.inline-text-editor'))return;
  selectSignature(item.id);const editor=document.createElement('div'),page=state.pages[item.page],scale=$('page-shell').getBoundingClientRect().width/page.width;
  editor.className='inline-text-editor';editor.contentEditable='plaintext-only';editor.setAttribute('role','textbox');editor.setAttribute('aria-label','Edit text on page');editor.setAttribute('aria-multiline','true');editor.spellcheck=false;editor.textContent=item.text;
  editor.style.fontFamily=fontFamilies[item.font];editor.style.fontSize=`${item.fontSize*scale}px`;editor.style.fontWeight=item.bold?'bold':'normal';editor.style.fontStyle=item.italic?'italic':'normal';editor.style.color=item.color;editor.style.textAlign=item.align;
  el.querySelector('canvas').hidden=true;el.append(editor);editor.focus();
  if(selectAll){const range=document.createRange();range.selectNodeContents(editor);const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);}
  let recorded=false;
  editor.addEventListener('input',()=>{if(!recorded){remember();recorded=true;}item.text=editor.innerText.replace(/\r/g,'').slice(0,20000);fitTextBox(item);applyPosition(el,item);syncInspector();});
  editor.addEventListener('keydown',event=>{if(event.key==='Escape'){event.preventDefault();editor.blur();}event.stopPropagation();});
  editor.addEventListener('blur',()=>{editor.remove();const canvas=el.querySelector('canvas');if(canvas){canvas.hidden=false;paintText(canvas,item);}updateControls();});
}
$('tool-image').onclick=()=>{replacingImage=false;$('image-input').click();};
$('replace-image').onclick=()=>{replacingImage=true;$('image-input').click();};
$('image-input').onchange=async()=>{
  const file=$('image-input').files[0];if(!file)return;
  if(!['image/png','image/jpeg','image/webp'].includes(file.type)||file.size>10*1024*1024){toast('Choose a PNG, JPG, or WebP smaller than 10 MB.',true);return;}
  const url=URL.createObjectURL(file);
  try{
    const image=new Image();image.src=url;await image.decode();if(image.naturalWidth*image.naturalHeight>30_000_000)throw new Error('Choose an image smaller than 30 megapixels.');
    const c=document.createElement('canvas'),factor=Math.min(1,1600/Math.max(image.naturalWidth,image.naturalHeight));c.width=Math.round(image.naturalWidth*factor);c.height=Math.round(image.naturalHeight*factor);c.getContext('2d').drawImage(image,0,0,c.width,c.height);
    const data=c.toDataURL('image/png');if(data.length>6_000_000)throw new Error('This image is too detailed. Choose a smaller image.');
    remember();let item;
    if(replacingImage&&selectedItem()?.kind==='image'){item=ensureMutable();item.image=data;}
    else{const page=state.pages[state.current],ratio=c.width/c.height;let width=.35,height=width*page.width/(page.height*ratio);if(height>.4){height=.4;width=height*page.height*ratio/page.width;}item={id:crypto.randomUUID(),kind:'image',page:state.current,image:data,width,height,x:(1-width)/2,y:visiblePageY(height)};state.signatures.push(item);}
    setTool('select');state.selected=item.id;renderPlacements();renderThumbnails();toast('Image added.');
  }catch(error){toast(error.message,true);}finally{URL.revokeObjectURL(url);$('image-input').value='';replacingImage=false;}
};
new ResizeObserver(()=>{document.querySelectorAll('.text-render').forEach(canvas=>{const item=state.signatures.find(s=>s.id===canvas.parentElement.dataset.id);if(item)paintText(canvas,item);});}).observe($('page-shell'));
openDocument();
loadDefaultSignature();
