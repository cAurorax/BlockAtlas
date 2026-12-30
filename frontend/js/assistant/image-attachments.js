import {reviewCapture} from './capture-review.js';
import {encodeUpload} from './assistant-image.js';

// Match the maximum number of photos on a community post.
export const maxImages = 9;

// Keep canvases, crop coordinates and thumbnail metadata out of the request.
export function imageReference(items, text='') {
  const images = items.map(({image,cropped}) => cropped ? {image,cropped:true} : {image});
  const many = images.length>1;
  const data = many ? {kind:'images',images} : {kind:'image',...images[0]};
  if (text) data.text=text;
  const name = many ? images.length+' 张图片' : images[0].cropped ? '图片 · 选区' : '图片';
  return {
    data, icon:'shot', label:name+(text?' · 引用 '+[...text].length+' 字':''),
    thumb:many ? undefined : images[0].image,
    sizeLabel:many ? undefined : items[0].sizeLabel,
  };
}

// Each item retains its own frozen source only while this review is open.
// Reopening a crop starts from that source, without repeated JPEG compression.
export async function reviewImages(sources, load, signal, text='', limit=maxImages) {
  if (signal.aborted) return null;
  const dialog=document.createElement('dialog');
  dialog.className='orb-gallery';
  dialog.setAttribute('aria-label','管理图片附件');
  dialog.innerHTML=`
    <header><strong>图片附件</strong><span role="status"></span></header>
    <div class="orb-gallery-body">
      <details hidden><summary>查看引用文字</summary><div></div></details>
      <div class="orb-gallery-grid"></div>
    </div>
    <footer><small role="alert"></small><button type="button" class="ghost" data-cancel>取消</button>
      <button type="button" data-attach disabled>确认添加</button></footer>`;
  const grid=dialog.querySelector('.orb-gallery-grid'), add=dialog.querySelector('[data-attach]');
  const count=dialog.querySelector('[role=status]'), notice=dialog.querySelector('small');
  if (text) {
    dialog.querySelector('details').hidden=false;
    dialog.querySelector('details div').textContent=text;
  }
  const items=[];
  let result=null, failed=0, loaded=false;
  function draw() {
    const n=items.length;
    count.textContent=loaded ? n+' / '+limit : '正在读取 '+(n+failed)+' / '+sources.length;
    add.disabled=!loaded || n>limit || (!n&&!text);
    add.textContent=!n && text && loaded ? '只保留文字' : '确认添加';
    notice.textContent=n>limit ? '请移除 '+(n-limit)+' 张图片' :
      failed ? failed+' 张图片无法读取，已跳过' : '按编号顺序发送';
    grid.replaceChildren();
    items.forEach((item,i)=>{
      const tile=document.createElement('div');
      tile.className='orb-gallery-item';
      tile.innerHTML=`<button type="button" data-crop aria-label="裁剪第 ${i+1} 张图片">
        <img alt=""><span>${i+1}</span><b>${item.cropped?'已裁剪':'裁剪'}</b></button>
        <button type="button" data-delete aria-label="删除第 ${i+1} 张图片">×</button>`;
      const img=tile.querySelector('img');
      img.src=item.image;
      img.title=item.sizeLabel;
      tile.querySelectorAll('button').forEach(button=>{button.disabled=!loaded});
      tile.querySelector('[data-delete]').onclick=()=>{items.splice(i,1);draw()};
      tile.querySelector('[data-crop]').onclick=async()=>{
        const next=await reviewCapture(item.canvas,{region:item.box,signal});
        if (next && dialog.open) {
          Object.assign(item,next);
          draw();
          grid.children[i].querySelector('[data-crop]').focus({preventScroll:true});
        }
      };
      grid.append(tile);
    });
  }
  const cancel=()=>dialog.close();
  dialog.querySelector('[data-cancel]').onclick=cancel;
  add.onclick=()=>{result=items.map(({image,cropped,sizeLabel})=>({image,cropped,sizeLabel}));dialog.close()};
  document.body.append(dialog);
  dialog.showModal();
  signal.addEventListener('abort',cancel,{once:true});
  const closed=new Promise(resolve=>{
    dialog.onclose=()=>{
      signal.removeEventListener('abort',cancel);
      dialog.remove();
      resolve(result);
    };
  });
  draw();
  // Decode sequentially so large files do not allocate all their bitmaps at once.
  async function prepare() {
    for (const source of sources) {
      if (!dialog.open) return;
      try {
        const canvas=await load(source);
        if (!dialog.open) return;
        items.push({canvas,...encodeUpload(canvas)});
      } catch { failed++; }
      draw();
    }
    loaded=true;
    draw();
  }
  prepare();
  return closed;
}
