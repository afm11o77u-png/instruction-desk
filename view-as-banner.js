/* 主管理者の「表示を確認」帯。セッションの viewAs を見て全画面で出す。 */
(function(){
 const LABELS={sales:'営業',floor:'現場',floor2:'現場２',floor3:'現場３',warehouse:'倉庫担当',admin:'管理者'};
 function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
 function maskUser(user,key){
  if(!user||!key)return user;
  const u={...user};
  if(key==='admin'){u.role='sales';u.manage=1;u.overview=1;u.mark_kintai=0;u.sales_manager=0}
  else{u.role=key;u.manage=0;u.overview=0;u.mark_kintai=0;u.sales_manager=0}
  return u;
 }
 function paint(label){
  let ban=document.getElementById('viewas-banner');
  if(!label){
   if(ban)ban.remove();
   document.body.classList.remove('view-as-preview');
   return;
  }
  document.body.classList.add('view-as-preview');
  if(!ban){ban=document.createElement('div');ban.id='viewas-banner';document.body.prepend(ban)}
  ban.innerHTML=`いま『${esc(label)}』の見え方を表示中　<button type="button" id="viewas-reset" data-view-as-allow>元に戻す</button>`;
  const btn=document.getElementById('viewas-reset');
  if(btn)btn.onclick=()=>DeskViewAs.clear();
 }
 async function clear(){
  try{
   const r=await fetch('/api/view-as',{method:'POST',headers:{'Content-Type':'application/json','X-Desk-Request':'1'},body:JSON.stringify({viewAs:null}),credentials:'same-origin'});
   const body=await r.json().catch(()=>({}));
   if(!r.ok)throw Error(body.error||'解除できませんでした。');
  }catch(e){
   alert(e.message||'解除できませんでした。');
   return;
  }
  if(typeof setViewAs==='function'){try{await setViewAs(null);return}catch{}}
  location.reload();
 }
 async function applyFromMe(me){
  const key=me&&me.viewAs||null;
  const label=(me&&me.viewAsLabel)||LABELS[key]||key||'';
  window.deskViewAsKey=key;
  paint(key?label:null);
  return key;
 }
 async function boot(){
  try{
   const r=await fetch('/api/me',{headers:{'X-Desk-Request':'1'},credentials:'same-origin',cache:'no-store'});
   if(!r.ok)return;
   const me=await r.json();
   await applyFromMe(me);
  }catch{}
 }
 window.DeskViewAs={maskUser,paint,clear,applyFromMe,boot,labels:LABELS};
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot);
 else boot();
})();
