const preview=document.getElementById('preview');
const frame=document.getElementById('device-frame');
let route='photos';
function updateLink(){document.getElementById('standalone').href='prototype.html?scenario='+document.getElementById('scenario').value+'#'+route;}
document.querySelectorAll('[data-device]').forEach(button=>button.onclick=()=>{
  frame.className='device-frame '+button.dataset.device;
  document.querySelectorAll('[data-device]').forEach(item=>item.setAttribute('aria-pressed',String(item===button)));
  document.getElementById('viewport-label').textContent={desktop:'PC 浏览器 · 随可用宽度伸缩',window:'BuckyOS 应用窗口 · 960px',mobile:'手机浏览器 · 390px'}[button.dataset.device];
});
document.querySelectorAll('[data-route]').forEach(button=>button.onclick=()=>{
  route=button.dataset.route;
  preview.contentWindow.postMessage({type:'luz-design-route',route},'*');
  updateLink();
});
document.getElementById('scenario').onchange=()=>{preview.src='prototype.html?scenario='+document.getElementById('scenario').value+'#'+route;updateLink();};
document.getElementById('notes-open').onclick=()=>document.getElementById('notes').showModal();
document.getElementById('notes-close').onclick=()=>document.getElementById('notes').close();
window.addEventListener('message',event=>{
  if(event.source!==preview.contentWindow||event.data?.type!=='luz-design-route-changed')return;
  route=event.data.route;
  document.querySelectorAll('[data-route]').forEach(button=>{
    const match=button.dataset.route===route||(button.dataset.route==='albums'&&/^(album\/|year\/)/.test(route));
    button.classList.toggle('selected',match);
  });
  updateLink();
});
if(innerWidth<600)document.querySelector('[data-device="mobile"]').click();
