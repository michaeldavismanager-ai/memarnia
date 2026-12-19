const $=s=>document.querySelector(s), grid=$('#grid'), modal=$('#viewer')
const liked=new Set(JSON.parse(localStorage.memarniaLikes||'[]'))
const bookmarks=new Set(JSON.parse(localStorage.saved||'[]'))
let items=[], list=[], sources={}, sort=1,type=0, single=localStorage.view==='1', onlySaved=false, current, cols
const icon=name=>'<i data-i="'+name+'"></i>'
function icons(){
 document.querySelectorAll('i[data-i]').forEach(i=>i.style.setProperty('--i','url('+new URL('static/i/'+i.dataset.i+'.svg',document.baseURI).href+')'))
}
function theme(){
 document.body.classList.toggle('dark',localStorage.theme==='dark')
 $('#theme').innerHTML=icon(localStorage.theme==='dark'?'sun':'moon')
 icons()
}
theme()
$('#theme').onclick=()=>{localStorage.theme=localStorage.theme==='dark'?'light':'dark';theme()}
function buttons(id,callback){
 const group=$(id)
 Array.from(group.children).forEach((b,n)=>b.onclick=()=>{
  group.querySelector('.active').classList.remove('active')
  b.classList.add('active');callback(n);render()
 })
}
buttons('#sort',n=>sort=n)
buttons('#types',n=>type=n)
buttons('#views',n=>{single=!!n;localStorage.view=n})
if(single)$('#views button:last-child').click()
$('#source').onchange=render
$('#query').oninput=render
$('#saved').onclick=()=>{
 onlySaved=!onlySaved
 $('#saved').classList.toggle('active',onlySaved)
 $('#saved').setAttribute('aria-pressed',onlySaved)
 $('#query').value=$('#source').value=''
 $('#types button').click()
}
function actions(p){
 return '<footer data-id="'+p.id+'"><button class="like '+(p.liked?'on':'')+'" title="Подобається">'+icon('heart')+p.score+'</button><button class="save '+(bookmarks.has(p.id)?'on':'')+'" title="Зберегти">'+icon('bookmark')+'</button><button class="share" title="Поділитися">'+icon('send')+'</button></footer>'
}
function columns(){return single?1:innerWidth<700?2:innerWidth<1000?3:4}
const embedded=p=>p.source==='youtube'&&p.duration===null&&/^https:\/\/www\.youtube\.com\/shorts\/[a-zA-Z0-9_-]{11}$/.test(p.url)
const isVideo=p=>p.duration>0||embedded(p)
const socialPost=p=>['tiktok','instagram','youtube'].includes(p.source)
function player(p,play){
 if(embedded(p)){
  const code=p.url.slice(-11)
  return '<iframe class="short" title="YouTube Shorts" allowfullscreen allow="autoplay; fullscreen; encrypted-media; picture-in-picture" referrerpolicy="strict-origin-when-cross-origin" src="https://www.youtube-nocookie.com/embed/'+code+'?playsinline=1&amp;autoplay='+(play?1:0)+'"></iframe><a target="_blank" rel="noopener" class="ytlink" href="'+p.url+'">Відкрити на YouTube ↗</a>'
 }
 if(!isVideo(p))return '<img alt="Мем" src="media/'+p.id+'.webp">'
 return '<video controls playsinline preload="metadata" '+(play?'autoplay':'')+' poster="media/'+p.id+'.webp" src="media/'+p.id+'.mp4"></video>'
}
function render(){
 const term=$('#query').value.trim().toLowerCase()
 list=items.filter(p=>(!onlySaved||bookmarks.has(p.id))&&(!type||type===(isVideo(p)?2:1))&&(!$('#source').value||p.source===$('#source').value)&&
 (p.caption+' '+sources[p.source]+' '+p.source).toLowerCase().includes(term))
 if(!sort){
  const top=video=>list.filter(p=>isVideo(p)===video).sort((a,b)=>b.score-a.score)
  const pics=top(false), vids=top(true)
  list=[]
  while(pics.length||vids.length)list.push(...pics.splice(0,2),...vids.splice(0,1),...pics.splice(0,2))
 }
 cols=columns()
 grid.style.setProperty('--cols',cols)
 grid.style.maxWidth=single?'570px':''
 const lanes=Array.from({length:cols},()=>({total:0,html:''}))
 for(const p of list){
  const lane=lanes.reduce((a,b)=>a.total<=b.total?a:b)
  const d=p.duration
  const badge=socialPost(p)?'<span class="platform">'+sources[p.source]+'</span>':''
  lane.html+='<article><button class="pic" data-id="'+p.id+'"><img loading="lazy" alt="Мем від '+sources[p.source]+'" width="'+p.w+'" height="'+p.h+'" src="media/'+p.id+'.webp">'+badge+(embedded(p)?'<span class="play">▶</span>':'')+(d?'<span class="play">▶</span><time>'+Math.floor(d/60)+':'+String(d%60).padStart(2,'0')+'</time>':'')+'</button>'+actions(p)+'</article>'
  lane.total+=p.h/p.w+.24
 }
 grid.innerHTML=lanes.map(l=>'<div>'+l.html+'</div>').join('')
 $('#message').textContent=list.length?'':onlySaved?'Немає збережених мемів за цими умовами':$('#source').value==='youtube'?'Поки немає нових Shorts. Перевірте інші джерела.':'Мемів не знайдено'
 $('#random').disabled=!list.length
 icons()
}
window.onresize=()=>{if(cols!==columns())render()}
function openPost(p,play=true){
 current=p
 if(!modal.open)modal.showModal()
 history.replaceState(null,'','#'+p.id)
 modal.innerHTML='<section><a target="_blank" rel="noopener" href="'+p.url+'">'+icon('send')+sources[p.source]+'</a><button title="Попередній">'+icon('arrow-left')+'</button><button title="Наступний">'+icon('arrow-right')+'</button><button title="Закрити">'+icon('x')+'</button></section>'+
 player(p,play)+actions(p)
 if(socialPost(p)){
  const desc=document.createElement('div')
  desc.className='social-caption'
  desc.textContent=p.caption
  modal.querySelector('section').after(desc)
 }
 const video=modal.querySelector('video')
 if(video)video.addEventListener('error',()=>{
  const retry=document.createElement('button')
  retry.className='retry'
  retry.textContent='Повторити завантаження'
  retry.onclick=()=>openPost(p)
  video.replaceWith(retry)
 },{once:true})
 const [prev,next,close]=modal.querySelectorAll('section button')
 prev.onclick=()=>move(-1);next.onclick=()=>move(1);close.onclick=()=>modal.close()
 icons()
}
function move(n){if(list.length)openPost(list[(list.indexOf(current)+n+list.length)%list.length])}
modal.onclose=()=>{modal.innerHTML='';history.replaceState(null,'',location.pathname)}
modal.onclick=e=>{if(e.target===modal)modal.close()}
document.onkeydown=e=>{
 if(!modal.open||e.target.tagName==='VIDEO')return
 if(e.key==='ArrowLeft')move(-1)
 if(e.key==='ArrowRight')move(1)
}
$('#random').onclick=()=>{if(list.length)openPost(list[Math.floor(Math.random()*list.length)])}
let timer
function toast(msg){
 const el=$('#toast')||document.createElement('div');el.id='toast'
 ;(modal.open?modal:document.body).append(el)
 el.style.display='block';el.textContent=msg
 clearTimeout(timer);timer=setTimeout(()=>{el.style.display='none';document.body.append(el)},2000)
}
document.addEventListener('click',async e=>{
 const btn=e.target.closest('button')
 if(!btn)return
 if(btn.matches('.pic'))return openPost(items.find(p=>p.id===btn.dataset.id))
 const footer=btn.closest('footer')
 if(!footer)return
 const id=footer.dataset.id,p=items.find(p=>p.id===id)
 if(btn.matches('.save')){
  if(bookmarks.has(id))bookmarks.delete(id);else bookmarks.add(id)
  localStorage.saved=JSON.stringify([...bookmarks])
  if(onlySaved)render()
 }else if(btn.matches('.like')){
  if(p.liked)liked.delete(id);else liked.add(id)
  localStorage.memarniaLikes=JSON.stringify([...liked])
  p.liked=!p.liked;p.score+=p.liked?1:-1
 }else{
  const url=location.origin+location.pathname+'#'+id
  try{await navigator.clipboard.writeText(url);toast('Посилання скопійовано')}catch{prompt('Скопіюй посилання',url)}
 }
 document.querySelectorAll('footer[data-id="'+id+'"]').forEach(f=>f.outerHTML=actions(p))
 icons()
})
function follow(){
 const target=items.find(p=>p.id===location.hash.slice(1))
 if(target)openPost(target,false)
}
window.onhashchange=follow
function updateFeed(){return fetch('feed.json',{cache:'no-cache'}).then(r=>r.json()).then(data=>{
 items=data.posts.map(p=>({...p,liked:liked.has(p.id),score:p.score+Number(liked.has(p.id))}));sources=data.sources
 if($('#source').options.length===1)Object.entries(sources).forEach(([id,name])=>$('#source').add(new Option(name,id)))
 render();if(!modal.open)follow()
}).catch(()=>$('#message').textContent='Не вдалося завантажити стрічку. Оновіть сторінку.')
}
updateFeed()
setInterval(()=>{if(!document.hidden&&!modal.open)updateFeed()},300000)
