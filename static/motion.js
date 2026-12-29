(() => {
 const box=document.getElementById('motion');
 if (!box) return;
 const form=box.querySelector('form'), grid=box.querySelector('.motion-grid'), status=box.querySelector('[role=status]');
 const url=(form?'http://127.0.0.1:8746':'')+'/api/motion';
 const observer=new IntersectionObserver(entries=>{
   for(const {target,isIntersecting} of entries){
     if(!isIntersecting) target.pause();
     else if(target.muted && !target.hidden && !matchMedia('(prefers-reduced-motion: reduce)').matches) target.play().catch(()=>{});
   }
 },{threshold:0.35});
 async function request(path='',body){
   const r=await fetch(url+path,body?{method:'POST',body,headers:{'X-Motion':'studio'}}:{cache:'no-store'});
   if(!r.ok) throw Error((await r.json().catch(()=>({}))).detail||'Check the file size and try again.');
   return r.json();
 }
 function add(parent,tag,text=''){
   const node=document.createElement(tag);
   node.textContent=text;
   parent.append(node);
   return node;
 }
 async function refresh(){
   const items=await request();
   observer.disconnect();
   grid.replaceChildren();
   if(!form) box.hidden=document.getElementById('motion-link').hidden=!items.length;
   status.textContent=items.length?'':'Your videos will appear here after upload.';
   for(const item of items){
     const card=add(grid,'article'), film=add(card,'video'), pic=add(card,'img');
     const path=url+'/'+item.id+'/';
     film.controls=film.loop=film.playsInline=film.muted=true;
     film.preload='metadata';
     film.poster=pic.src=path+'still.jpg';
     film.src=path+'film.mp4';
     film.setAttribute('aria-label',item.title);
     pic.alt=item.art_title||item.title;
     pic.hidden=true;
     add(card,'small',item.collection);
     add(card,'h3',item.title);
     const caption=add(card,'p',item.art_title||'');
     caption.hidden=true;
     const watch=add(card,'button','Watch Motion Art');
     const view=add(card,'button',item.art_title?'View Original Artwork':'View still');
     function showArt(still){
       film.hidden=still;
       pic.hidden=!still;
       caption.hidden=!still||!item.art_title;
       watch.setAttribute('aria-pressed',String(!still));
       view.setAttribute('aria-pressed',String(still));
       if(still) film.pause();
     }
     showArt(false);
     view.onclick=()=>showArt(true);
     watch.onclick=()=>{
       showArt(false);
       film.play().catch(()=>{});
     };
     if(item.art_title && item.listing_url?.startsWith('https://www.artmajeur.com/jeffrey-mckay/en/artworks/')){
       const buy=add(card,'a','Collect This Artwork');
       buy.href=item.listing_url;
       buy.target='_blank';
       buy.rel='noopener noreferrer';
       buy.setAttribute('aria-label','Collect This Artwork · '+item.art_title);
     }
     observer.observe(film);
     if(form){
       const show=add(card,'button',item.visible?'Hide from local gallery':'Show in local gallery');
       show.onclick=async()=>{
         show.disabled=true;
         try{await request('/'+item.id+'/visibility?visible='+!item.visible,new FormData());await refresh();}
         catch(e){status.textContent=e.message;show.disabled=false;}
       };
     }
   }
 }
 if(form){
   form.video.onchange=()=>{
     const field=form.elements.namedItem('title');
     if(!field.value)field.value=form.video.files[0]?.name.replace(/\.[^.]+$/,'')||'';
   };
   form.onsubmit=async e=>{
     e.preventDefault();
     const data=new FormData(form);
     if(!form.still.files.length)data.delete('still');
     form.querySelector('button').disabled=true;
     status.textContent='Preparing your video. Keep this tab open.';
     try{await request('',data);form.reset();await refresh();status.textContent='Saved privately in Motion Art.';}
     catch(e){status.textContent=e.message;}
     finally{form.querySelector('button').disabled=false;}
   };
 }
 refresh().catch(()=>{if(form)status.textContent='Motion Art is offline. Restart the Motion service and reload.';});
})();
