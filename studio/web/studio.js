import {landscape,lotus,colors} from './art.js'
const $=id=>document.getElementById(id), all=q=>[...document.querySelectorAll(q)]
const icons={
  tune:'M2 10v4m4-9v14m4-17v20m4-16v12m4-10v8m4-6v4',
  grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  library:'M4 4v16M9 4v16M14 4v16M18 4l4 16',
  help:'M22 12a10 10 0 1 1-20 0a10 10 0 1 1 20 0 M9 9a3 3 0 1 1 4 3q-1 .5-1 2 M12 17v.2',
  spark:'M10 3Q10 12 2 13Q10 14 10 22Q11 14 19 13Q11 12 10 3ZM19 2v6m-3-3h6',
  down:'M6 9l6 6 6-6',bookmark:'M6 3h12v18l-6-4-6 4Z',
  music:'M9 17V5l12-2v12M9 8l12-2M9 17a3.5 3.5 0 1 1-7 0a3.5 3.5 0 1 1 7 0M21 15a3.5 3.5 0 1 1-7 0a3.5 3.5 0 1 1 7 0',
  leaf:'M20 3Q18 5 10 6Q0 8 6 18Q22 24 20 3ZM3 21L15 10',
  wave:'M1 12Q4 12 6 6T12 12T18 18T23 12',
  mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0zM5 10v2a7 7 0 0 0 14 0v-2M12 19v3M9 22h6',
  mix:'M5 3v7m0 4v7m7-18v12m0 4v2m7-18v3m0 4v11M2 10h6v4H2zM9 15h6v4H9zM16 6h6v4h-6z',
  reset:'M3 5v6h6M3 11a9 9 0 1 1 2 7',export:'M12 15V3m-5 5 5-5 5 5M4 13v7h16v-7',
  render:'M3 16v4h18v-4M12 3v12m-5-5 5 5 5-5',
  back:'M5 5v14M19 5 9 12l10 7z',skip:'M3 5v6h6M3 11a9 9 0 1 1 2 7M9 15v-5M13 11a1.5 1.5 0 1 1 3 0v3a1.5 1.5 0 1 1-3 0z',
  volume:'M3 9h4l5-4v14l-5-4H3z M16 8q4 4 0 8M19 5q7 7 0 14',
  silent:'M3 9h4l5-4v14l-5-4H3zM16 10l5 5m0-5-5 5',
  folder:'M2 7V5h7l2 2h10v12H2zM2 10h19',x:'M6 6l12 12M6 18 18 6',
  play:'M6 4L20 12 6 20Z',pause:'M6 5h4v14H6zM14 5h4v14h-4z',
  noise:'M2 9v6m4-10v15m4-12v7m4-12v17m4-13v11m4-9v5',
  water:'M2 7q3-4 7-1t7 0q3-2 6 0M2 13q3-4 7-1t7 0q3-2 6 0M2 19q3-4 7-1t7 0q3-2 6 0',
  check:'M4 13 9 18 20 6'
}
const svg=name=>`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[name]}"/></svg>`
const icon=name=>`<i>${svg(name)}</i>`
all('[data-icon]').forEach(el=>el.innerHTML=svg(el.dataset.icon))
const descriptions=[
  'Deep bronze resonance and felt keys among windblown trees.',
  'Soft glass and bronze drift over rippling water.',
  'Warm harmonics, distant bells and gentle wind.',
  'Soft glass tones and felt keys over flowing water.',
  'Open fifths and chimes above a quiet stream.',
  'A sustained upper A floats over distant wind.',
  'Airy glass and singing bowls above still water.',
  'Warm low tones rise through water and wind.'
]
const audio=$('audio')
const copy=structuredClone,esc=value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const two=n=>String(Math.floor(n)).padStart(2,'0')
const time=t=>(t||0)>=3600?Math.floor(t/3600)+':'+two(t%3600/60)+':'+two(t%60):Math.floor((t||0)/60)+':'+two((t||0)%60)
const hours=m=>Math.floor(m/60)+' h'+(m%60?' '+m%60+' min':'')
const spanText=t=>t<90?Math.max(1,Math.round(t))+' s':t<5400?Math.round(t/60)+' min':hours(Math.round(t/60))
const size=b=>b>=1e9?(b/1e9).toFixed(1)+' GB':Math.max(1,Math.round(b/1e6))+' MB'
const db=v=>`${v>0?'+':''}${Number(v.toFixed(1))} dB`
const fill=el=>el.style.setProperty('--v',((el.value-el.min)/(el.max-el.min)*100)+'%')
let catalog,keys,chakras,s,records=[],current,tab='music',page='studio',bins=[],pending=false
let script='',files=[],takesApproved=false,collectionName='',preview=15,filter='all',noticeTimer,rendering,revision=0
let loadedSettings=''
let forecast={key:null},forecastTimer,advanced=false
const idx=key=>keys.indexOf(key)>=7?0:keys.indexOf(key)
const chakra=()=>chakras[idx(s.base)]
function message(text,bad=false){
  const node=$('notice')
  clearTimeout(noticeTimer);node.textContent=text;node.className=bad?'error':'';node.hidden=false
  noticeTimer=setTimeout(()=>node.hidden=true,bad?8500:3500)
}
function dialog(html){
  $('dialogContent').innerHTML=html
  $('modal').showModal()
}
async function api(endpoint,data){
  const r=await fetch('/api/'+endpoint,data?{method:'POST',headers:{'Content-Type':'application/json','X-Studio':'local'},body:JSON.stringify(data)}:{})
  const body=await r.json()
  if(!r.ok)throw Error(body.error||'Unable to complete that request')
  return body
}
function handle(e){message(e.message||String(e),true)}
window.addEventListener('unhandledrejection',e=>{e.preventDefault();handle(e.reason)})
async function pitch(){
  const r=++revision, note=catalog.notes[chakra()]
  const label=`${chakra()} Chakra · ${note}${s.octave}`
  $('chakraName').textContent=label
  try{
    const result=await api('resolve',{base:s.base,a4:s.a4,octave:s.octave,temperament:s.temperament,exact:s.exact})
    if(r===revision)$('chakraName').innerHTML=`${label} <b></b><span>${result.hz.toFixed(2)} Hz</span>`
  }catch(e){if(r===revision)handle(e)}
}
function refresh(){
  const i=idx(s.base)
  document.documentElement.style.setProperty('--accent',colors[i])
  landscape($('scene'),i)
  $('title').textContent=s.title;$('title').classList.toggle('long',s.title.length>19)
  $('description').textContent=descriptions[keys.indexOf(s.base)>6?7:i]
  $('chakras').innerHTML=chakras.map((c,j)=>`<button data-base="${keys[j]}" class="chakra ${keys[j]===s.base?'on':''}" style="--tone:${colors[j]}" aria-pressed="${keys[j]===s.base}" aria-label="${c} Chakra - ${catalog.notes[c]}">${lotus(j)}<span>${c}</span><small>${catalog.notes[c]}</small></button>`).join('')
  all('.chakra').forEach(el=>el.onclick=()=>loadFactory(el.dataset.base))
  $('duration').value=String(s.duration)
  if(!$('duration').value)$('duration').value='custom'
  $('customTime').hidden=$('duration').value!=='custom';$('durationS').value=s.duration
  $('stems').checked=s.stems;$('format').value=s.format
  updateLength();pitch();mixer();controls()
}
function changeRecipe(state){
  s=copy(state)
  if(script.trim()&&!s.script)message('Draft retained in Affirmations. Approve it to include speech.')
  tab='music';navigate('studio');refresh()
}
function loadFactory(base){
  if((s?.script||s?.layers.length)&&!confirm('Load a speech-free factory preset? Save your current preset first to reopen its approval.'))return
  if(s?.script){script='';files=[];takesApproved=false;collectionName=''}
  // The chosen voice and speech mode carry over to the next preset.
  const choice=s&&!['recording'].includes(s.voice)?{voice:s.voice,speechMode:s.speechMode==='whisper'?'masked':s.speechMode}:{}
  changeRecipe({...catalog.factory[base],...choice})
  const suffix=base.startsWith('hybrid')?(base==='hybrid'?'Without pair':'With pair'):s.title
  const ref=records.find(r=>r.folder.endsWith(' - '+suffix)&&!r.speech)
  if(ref){loadTrack(ref);loadedSettings=JSON.stringify(s);changed()}
}
async function reopen(id){
  const next=await api('load',{id})
  if(script&&!s.script&&!confirm('Replace the current unapproved draft?'))return
  const source=next.script?await api('script',{id:next.script}):{text:'',voice:'flite'}
  script=source.text;takesApproved=source.voice==='recording';files=[];collectionName=''
  changeRecipe(next)
  message('Preset loaded. Generate a preview to hear these settings.')
}
function changed(){
  $('edited').hidden=!current||loadedSettings===JSON.stringify(s)
  $('preview').title='Render the current controls. Playback stays on the last loaded recording.'
  $('seconds').textContent=Math.min(preview,s.duration||preview)+'s'
  if(tab==='speech')outlook()
  estimate()
}
let estimateKey,estimateTimer
function estimate(){
  if(!s)return
  const key=JSON.stringify(s)
  if(key===estimateKey)return
  estimateKey=key
  clearTimeout(estimateTimer)
  estimateTimer=setTimeout(async()=>{
    const line=$('estimate')
    try{
      const e=await api('estimate',{settings:s})
      if(key!==estimateKey)return
      const short=e.required>e.free
      line.className=short?'short':''
      line.textContent=`About ${size(e.output)} of audio`+
        (e.long?` · needs ${size(e.required)} free while rendering · ${size(e.free)} available. It can be paused and resumed.`:'')+
        (short?' Free more space, turn off stems or shorten the recording.':'')+
        (e.rf64?' WAV above 4 GB is written as RF64, which browsers may not play. FLAC is recommended.':'')
      line.hidden=!(e.long||short||e.output>2e8)
    }catch(error){
      if(key!==estimateKey)return
      line.hidden=!(s.duration>=1800)
      line.className='short'
      line.textContent='Storage estimate unavailable. '+error.message
    }
  },300)
}
function updateLength(){preview=Number($('length').value);changed()}
$('length').onchange=updateLength
$('format').onchange=e=>{s.format=e.target.value;changed()}
// Choosing an hour or more starts from storage-friendly output. Both can be changed back.
function setDuration(seconds){
  const became=seconds>=3600&&seconds<=28800&&!(s.duration>=3600)&&(s.stems||s.format!=='flac')
  s.duration=seconds
  all('[data-set=speechStart],[data-key=start],[data-set=start],[data-set=stop],[data-set=hold],[data-set=ramp]').forEach(el=>el.max=seconds)
  if(became){
    s.format='flac';s.stems=false;$('format').value='flac';$('stems').checked=false
    message('For a long recording: switched to FLAC without background stems. You can change either.')
  }
  changed()
}
$('duration').onchange=e=>{
  $('customTime').hidden=e.target.value!=='custom'
  if($('customTime').hidden){setDuration(Number(e.target.value));$('durationS').value=s.duration}
}
$('durationS').oninput=e=>setDuration(Number(e.target.value))
$('stems').onchange=e=>{s.stems=e.target.checked;changed()}

const busInfo={
  resonance:['Chakra resonance','tune','var(--accent)','music'],
  instrument:['Instruments','music','#c3a4ff','music'],
  nature:['Nature sounds','leaf','#7bd5cf','nature'],
  frequency:['Frequency layer','wave','#86bafa','frequency'],
  speech:['Affirmations','mic','#f0afc8','speech'],
  noise:['Coloured noise','noise','#b8b6d1','nature']
}
function mixer(){
  const off={frequency:s.mode==='off',speech:!speechBusOn(),nature:!s.nature.length,noise:s.noise==='off'}
  $('buses').innerHTML=Object.entries(busInfo).map(([k,[label,key,color]])=>{
    const muted=s.mute.includes(k)||(s.solo.length&&!s.solo.includes(k))
    const [min,max]=k==='frequency'?[-60,-12]:k==='speech'?[-24,12]:[-48,12]
    return `<div class="bus ${off[k]?'off':''} ${muted?'muted':''}" style="--tone:${color}" data-k="${k}">
    <button class="openTab" title="Edit ${label}">${icon(key)}${label}</button>
    <div class="row">${['mute','solo'].map(what=>`<button class="ms ${s[what].includes(k)?'on':''}" data-op="${what}" aria-pressed="${s[what].includes(k)}" title="${what} ${label}" aria-label="${what} ${label}" ${off[k]&&!s[what].includes(k)||k==='speech'&&what==='solo'?'disabled':''}>${what[0].toUpperCase()}</button>`).join('')}</div>
    <input aria-label="${label} gain in dB" type="range" min="${min}" max="${max}" step="0.5" value="${s.gain[k]}" ${off[k]?'disabled':''}><output>${db(s.gain[k])}</output></div>`
  }).join('')
  all('.bus').forEach(el=>{
    const k=el.dataset.k,input=el.querySelector('input')
    el.querySelector('.openTab').onclick=()=>{tab=busInfo[k][3];controls();$('controls').scrollIntoView({block:'nearest'})}
    fill(input)
    input.oninput=()=>{s.gain[k]=+input.value;fill(input);el.querySelector('output').value=db(s.gain[k]);changed()}
    el.querySelectorAll('.ms').forEach(b=>b.onclick=()=>{
      const field=b.dataset.op,other=field==='mute'?'solo':'mute'
      s[field]=s[field].includes(k)?s[field].filter(x=>x!==k):[...s[field],k]
      s[other]=s[other].filter(x=>x!==k)
      changed();mixer()
    })
  })
}
$('reset').onclick=()=>{s.gain=copy(catalog.factory[s.base].gain);s.solo=[];s.mute=[];mixer();changed()}
const select=(label,k,options,number=false)=>`<label>${label}<select data-set="${k}" ${number?'data-number':''}>${Object.entries(options).map(([value,text])=>`<option value="${value}" ${String(s[k])===value?'selected':''}>${text}</option>`).join('')}</select></label>`
const num=(label,k,min,max,placeholder='')=>`<label>${label}<input type="number" min="${min}" max="${max}" step="any" data-set="${k}" value="${s[k]??''}" placeholder="${placeholder}"></label>`
const slider=(label,k,max)=>`<div class="slider"><label>${label}<output>${Math.round(s[k]*100)}%</output></label><input type="range" min="0" step="0.01" max="${max}" data-set="${k}" aria-label="${label}" value="${s[k]}"></div>`
function music(){
  return `<div class="fields">
    <div><div class="miniTitle">Reference tuning</div><div class="segmented">${[432,440,'Custom'].map(n=>`<button data-tune="${n}" class="${(n===s.a4||n==='Custom'&&![432,440].includes(s.a4))?'on':''}">${n==='Custom'?n:n+' Hz'}</button>`).join('')}</div></div>
    ${select('Octave','octave',{1:'1 · Deep',2:'2 · Low',3:'3 · Middle',4:'4 · Upper',5:'5 · High'},true)}
    ${select('Instrument','strike',{original:'Preset ensemble',bronze:'Singing bowl',felt:'Felt keys',glass:'Glass bowl',chime:'Chimes',bell:'Bell'})}
    ${select('Resonance','pad',{original:'Preset texture',pad:'Ambient pad',drone:'Harmonic drone',sine:'Soft sine'})}
    ${slider('Harmonics','warmth',2)}${slider('Room depth','wet',1)}
  </div><details id="tuning" ${s.exact!==null||![432,440].includes(s.a4)?'open':''}><summary>Fine tuning &amp; exact frequency</summary><div class="fields">
  ${num('Custom A4 · Hz','a4',300,600)}${num('Exact tonic · Hz','exact',30,8000,'Automatic') }
  ${select('Temperament','temperament',{equal:'Equal',just:'Just intonation'})}
  </div><p>Exact tonic overrides tuning at the selected octave. Clear it to follow A4. Any overtones outside the engine range are checked before rendering.</p></details>`
}
const names={snow:'Okanagan snowmelt',stream:'Geyser Hill stream',wind:'Wind in the trees',droplets:'Synthesized drops'}
function nature(){
  return `<div class="sectionTitle"><h2>Soundscape</h2><button class="mini" id="original">Restore preset</button></div>`+Object.entries(names).map(([id,label])=>`<div class="level">
  <label class="check"><input type="checkbox" data-env="${id}" ${s.nature.includes(id)?'checked':''}>${icon(id==='wind'?'leaf':'water')}${label}</label>
  <input type="range" min="-36" max="6" step=".5" aria-label="${label} gain" data-level="${id}" value="${s.levels[id]}" ${s.nature.includes(id)?'':'disabled'}><output>${db(s.levels[id])}</output></div>`).join('')+
  `<details><summary>Advanced settings</summary><label class="check gap"><input type="checkbox" id="evolve" ${s.evolve?'checked':''}>Vary short field recordings for sessions of 30 minutes or longer</label>`+
  `<div class="fields">${select('Optional coloured noise','noise',{off:'Off',white:'White',pink:'Pink',brown:'Brown'})}${num('Variation seed','seed',0,4294967295)}</div></details><p>Use the checkboxes to mute individual sources. Source trims adjust their balance within the environmental mix. Rain, ocean, birds and fireplace recordings are unavailable.</p>`
}
function frequencies(){
  const beat=['binaural','monaural','isochronic'].includes(s.mode)
  return `<div class="fields">${select('Frequency layer','mode',{off:'Off',binaural:'Binaural beats',monaural:'Monaural beats',isochronic:'Isochronic tone',solfeggio:'Solfeggio',sine:'Custom sine'})}
  ${s.mode==='off'?'':s.mode==='solfeggio'?select('Absolute pitch','carrier',Object.fromEntries(catalog.solfeggio.map(v=>[v,v+' Hz'])),true):num('Carrier · Hz','carrier',30,8000)}
  ${beat?num(s.mode==='isochronic'?'Pulse · Hz':'Difference · Hz','beat',.05,40):''}</div>
  ${s.mode==='off'?'<p>Add an independent tone or stereo pair over the music. The seven chakra presets start with this layer off.</p>':`<div class="fields gap">${num('Start · seconds','start',0,s.duration)}${num('End · seconds','stop',0,s.duration,'Track end')}${s.mode==='solfeggio'?'':`<label class="check"><input id="sweep" type="checkbox" ${s.sweep?'checked':''}>Smooth transition</label>`}</div>
  ${s.sweep?`<div class="fields gap">${num('Hold · seconds','hold',0,s.duration)}${num('Ramp · seconds','ramp',.01,s.duration)}${num('Final carrier · Hz','endCarrier',30,8000)}${beat?num('Final difference · Hz','endBeat',.05,40):''}</div>`:''}
  <p>${s.mode==='binaural'?'Use stereo headphones for separate left and right frequencies. ':''}Carrier values are absolute. The transition begins after the hold and stays at the final value.</p>`}`
}
const MODES={masked:'Masked · under the music',audible:'Audible affirmations','whisper-style':'Whisper-style · processed',whisper:'True whisper',background:'Background only'}
const NOTICES={
  masked:'Words may be audible. Review the transcript before playback.',
  audible:'Affirmations are clearly audible over the music. Review the transcript before playback.',
  'whisper-style':'A processed, breathy treatment. It is not a genuine whisper. Words are audible.',
  whisper:'Plays your own takes, which you declared as genuinely whispered. Words are audible.',
  background:'No affirmation speech will be rendered. Your script stays in the workspace.'
}
const speechBusOn=()=>s.speechMode!=='background'&&Boolean(s.script||s.layers.length)
const defaultVoice=()=>catalog.voices.find(v=>v.id==='kokoro-af_heart'&&v.installed)?'kokoro-af_heart':'flite'
const options=(entries,value)=>entries.map(([v,text,off])=>`<option value="${esc(v)}" ${String(value)===String(v)?'selected':''} ${off?'disabled':''}>${esc(text)}</option>`).join('')
function voiceOptions(value,recording){
  const group=(label,engine)=>`<optgroup label="${label}">${options(catalog.voices.filter(v=>v.engine===engine).map(v=>[v.id,v.label+(v.installed?'':' (not installed)'),!v.installed]),value)}</optgroup>`
  return group('Neural · Kokoro','kokoro')+group('Neural · Piper','piper')+group('Legacy fallback','flite')+
    (recording?`<optgroup label="Your own voice">${options([['recording','Recorded speech']],value)}</optgroup>`:'')
}
const WHISPERS=['whisper-style','whisper']
const modeOptions=(value,recorded,background=true,all=true)=>options(Object.entries(MODES)
  .filter(([k])=>(background||k!=='background')&&(all||!WHISPERS.includes(k)||k===value))
  .map(([k,text])=>k==='whisper'&&!recorded?[k,'True whisper · needs whispered takes',true]:[k,text]),value)
const panText=v=>Math.abs(v)<.01?'Centre':`${v<0?'Left':'Right'} ${Math.round(Math.abs(v)*100)}%`
const approvedCollections=()=>catalog.collections.filter(c=>c.script)
function loopToggle(value,attribute){
  return `<div><div class="miniTitle">Loop affirmations</div><div class="segmented">${[[true,'On'],[false,'Off']].map(([v,text])=>`<button ${attribute}="${v}" class="${value===v?'on':''}" aria-pressed="${value===v}">${text}</button>`).join('')}</div></div>`
}
function combineFields(){
  const rows=approvedCollections().filter(c=>c.script!==s.script&&(s.voice!=='recording'||c.recording))
  const unknown=s.more.filter(id=>!rows.some(c=>c.script===id))
  return `<div class="miniTitle group">Combine approved collections</div>${rows.length||unknown.length?
    `<div class="picks">${[...rows.map(c=>[c.script,`${c.name} · ${c.lines}`]),...unknown.map(id=>[id,'Earlier approved script'])]
      .map(([id,text])=>`<label class="check"><input type="checkbox" data-more="${id}" ${s.more.includes(id)?'checked':''}>${esc(text)}</label>`).join('')}</div>
    <p>Combined scripts join the main voice after the workspace script, in the order ticked. Each line keeps its exact approved wording.</p>`
    :'<p>Save and approve another collection to combine it with this one.</p>'}`
}
function layerCard(layer,i){
  const known=approvedCollections()
  const scripts=known.map(c=>[c.script,`${c.name} · ${c.lines}`])
  if(s.script&&!known.some(c=>c.script===s.script))scripts.unshift([s.script,'Workspace script'])
  if(!scripts.some(([id])=>id===layer.script))scripts.push([layer.script,'Earlier approved script'])
  const recorded=layer.voice==='recording'
  const hasTakes=recorded||known.some(c=>c.script===layer.script&&c.recording)
  const field=(label,key,min,max,step)=>`<label>${label}<input type="number" min="${min}" max="${max}" step="${step}" data-key="${key}" value="${layer[key]??''}" ${key==='passGap'&&!layer.loop?'disabled':''}></label>`
  return `<div class="voiceCard" data-layer="${i}">
  <div class="sectionTitle"><h3>Voice ${i+2}</h3><div class="row">
    ${['mute','solo'].map(k=>`<button class="ms ${layer[k]?'on':''}" data-flag="${k}" aria-pressed="${layer[k]}" title="${k} voice ${i+2}" aria-label="${k} voice ${i+2}">${k[0].toUpperCase()}</button>`).join('')}
    <button class="mini" data-hear>Hear voice</button><button class="mini" data-drop>Remove</button></div></div>
  <div class="fields"><label>Collection<select data-key="script">${options(scripts,layer.script)}</select></label>
    <label>Voice<select data-key="voice">${voiceOptions(layer.voice,hasTakes)}</select></label>
    <label>Speech mode<select data-key="mode">${modeOptions(layer.mode,recorded,false)}</select></label>
    ${loopToggle(layer.loop,'data-layer-loop')}
    <label>Playback order<select data-key="order">${options([['sequential','Script order'],['shuffled','Shuffled · repeatable']],layer.order)}</select></label>
    ${field('Starts · seconds','start',0,s.duration,'any')}${field('Gap between lines · s','lineGap',0,60,.1)}${field('Gap between passes · s','passGap',0,600,.5)}
    <div class="slider"><label>Level<output>${db(layer.gain)}</output></label><input type="range" min="-24" max="12" step=".5" data-key="gain" value="${layer.gain}" aria-label="Voice ${i+2} level"></div>
    <div class="slider"><label>Stereo position<output>${panText(layer.pan)}</output></label><input type="range" min="-1" max="1" step=".05" data-key="pan" value="${layer.pan}" aria-label="Voice ${i+2} stereo position"></div>
  </div></div>`
}
function speech(){
  const recorded=s.voice==='recording',background=s.speechMode==='background'
  return `<div class="sectionTitle"><h2>Affirmation script</h2><span id="approval">${s.script?'Approved · internal':'Draft · speech off'}</span></div>
  <div class="library"><select id="collection" aria-label="Saved collections"><option value="">Saved collections…</option>${options(catalog.collections.map(c=>[c.id,`${c.name} · ${c.lines} ${c.lines===1?'line':'lines'}${c.script?'':' · draft'}`]),'')}</select>
    <label class="ghost file">Import text<input id="import" type="file" accept=".txt,text/plain" hidden></label><button class="ghost" id="keep">Save collection</button></div>
  <textarea id="script" spellcheck="false" aria-label="Exact script" placeholder="Enter one approved line per phrase."></textarea>
  <div class="fields gap essentials">
    <div><label for="voice">Voice</label><div class="voicePick"><select id="voice" ${background?'disabled':''}>${voiceOptions(s.voice,true)}</select>
      <button class="ghost" id="hear" title="Hear a short neutral sentence in this voice" aria-label="Hear this voice" ${background||recorded&&!(s.script&&takesApproved)?'disabled':''}>${icon('play')}</button></div></div>
    <label>Speech mode<select data-set="speechMode">${modeOptions(s.speechMode,recorded,true,false)}</select></label>
    ${loopToggle(s.loop,'data-loop')}</div>
  ${recorded?`<p>Choose one PCM WAV per nonblank line, in order. Confirm the list before approval.</p><input type="file" id="takes" multiple accept=".wav"><p id="order">${files.map(f=>esc(f.name)).join(' · ')}</p>`:''}
  <p class="problem" id="outlookProblem" role="alert" hidden></p>
  <p>${NOTICES[s.speechMode]}</p>
  <div class="actions"><button class="primary" id="approve">Review &amp; approve</button><button class="ghost" id="remove">Clear workspace</button></div>
  <details class="advanced" id="advanced" ${advanced?'open':''}><summary>${icon('tune')}Advanced Settings${icon('down')}</summary>
  <div class="fields">${num('Speech starts · seconds','speechStart',0,s.duration)}${select('Playback order','order',{sequential:'Script order',shuffled:'Shuffled · repeatable'})}
  <label>Gap between lines · s<input type="number" min="0" max="60" step="0.1" data-set="lineGap" value="${s.lineGap??''}"></label>
  <label>Gap between passes · s<input type="number" min="0" max="600" step="0.5" data-set="passGap" value="${s.passGap??''}" ${s.loop?'':'disabled'}></label>
  <div class="slider"><label>Stereo position<output>${panText(s.pan)}</output></label><input type="range" id="pan" min="-1" max="1" step=".05" value="${s.pan}" aria-label="Main voice stereo position"></div>
  <label>Whisper treatments<select id="treatment">${options([['','None'],['whisper-style','Whisper-style · processed, not recommended'],['whisper',recorded?'True whisper · your whispered takes':'True whisper · needs whispered takes',!recorded]],WHISPERS.includes(s.speechMode)?s.speechMode:'')}</select></label>
  ${s.layers.length?`<div class="row flags"><label class="check"><input type="checkbox" data-main="voiceMute" ${s.voiceMute?'checked':''}>Mute main voice</label><label class="check"><input type="checkbox" data-main="voiceSolo" ${s.voiceSolo?'checked':''}>Solo main voice</label></div>`:''}</div>
  ${combineFields()}
  <div class="miniTitle group">Additional voices</div>
  ${s.layers.map(layerCard).join('')}
  <div class="actions tight"><button class="ghost" id="addVoice" ${s.layers.length>2||!(s.script||approvedCollections().length)?'disabled':''}>Add a voice</button></div>
  <dl class="stats" id="outlook"></dl><p id="outlookNote" aria-live="polite"></p>
  <p>Looping repeats complete passes and never cuts an affirmation short. The speech fader trims the main voice from its mode level: masked −24 dB, audible +6 dB, whisper +3 dB against the background. Where voices overlap, they are turned down so that together they stay no louder than the loudest one alone. Shuffled order follows the variation seed on the Nature tab.</p></details>`
}
function outlook(){
  const key=JSON.stringify([s.script,s.more,s.voice,s.speechMode,s.layers,s.duration,s.loop,s.lineGap,s.passGap,s.order,s.speechStart,s.voiceMute,s.voiceSolo,s.seed])
  if(forecast.key!==key){
    const mine=forecast={key}
    clearTimeout(forecastTimer)
    if(speechBusOn())forecastTimer=setTimeout(()=>api('schedule',{settings:s})
      .then(data=>mine.data=data,e=>mine.error=e.message).then(()=>forecast===mine&&showOutlook()),250)
  }
  showOutlook()
}
function showOutlook(){
  if(!$('outlook'))return
  const on=speechBusOn(),data=on&&forecast.data
  const lines=data?data.lines:script.replace(/^\ufeff/,'').split(/\r\n|\r|\n/).filter(x=>x.trim()).length
  const every=data&&data.interval_s
  const stats=[['Affirmations',lines],['Looping',s.loop?'On':'Off'],['Repetitions',data&&data.passes?data.passes+'×':'—'],
    ['Occurrences',data&&data.occurrences?data.occurrences:'—'],['Repeats every',every?'≈ '+(every<90?Math.round(every)+' s':time(every)):'—']]
  $('outlook').innerHTML=stats.map(([k,v])=>`<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')
  const muted=s.mute.includes('speech')||s.solo.length&&!s.solo.includes('speech')
  const problem=on?[muted&&'Affirmations are muted in the mixer.',forecast.error].filter(Boolean).join(' '):''
  const alert=$('outlookProblem')
  if(alert.textContent!==problem)alert.textContent=problem
  alert.hidden=!problem
  $('outlookNote').textContent=s.speechMode==='background'?'Background only: no voice is scheduled.'
    :!on?'Approve the script to calculate its schedule. Repetition settings never change the approved text.'
    :forecast.error?'No schedule for these settings.'
    :!data?'Calculating from the approved takes…'
    :data.pending?`${data.pending} new voice takes are made on the first preview or render. The schedule appears after that.`
    :`In the ${time(s.duration)} recording, speech runs from ${time(data.first_s)} to ${time(data.last_s)}${data.voices>1?` across ${data.voices} voices. Repetitions describe the main voice`:''}. Previews render its opening only.`
}
const asData=f=>new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=reject;reader.readAsDataURL(f)})
const sample=new Audio()
async function hear(button,voice,mode,id){
  button.disabled=true
  try{
    const query=new URLSearchParams({voice,mode:mode==='background'?'masked':mode})
    if(id)query.set('script',id)
    const r=await fetch('/audition?'+query)
    if(!r.ok)throw Error((await r.json()).error||'That voice is unavailable')
    audio.pause();sample.pause()
    if(sample.src)URL.revokeObjectURL(sample.src)
    sample.src=URL.createObjectURL(await r.blob());sample.volume=audio.volume;sample.muted=audio.muted
    await sample.play()
  }catch(e){handle(e)}
  button.disabled=false
}
audio.addEventListener('play',()=>sample.pause())
function useScript(id){
  s.script=id;s.mute=s.mute.filter(k=>k!=='speech');s.solo=[]
}
function dropRecordedVoice(){
  if(s.voice==='recording'&&!takesApproved)s.voice=defaultVoice()
  if(s.voice!=='recording'&&s.speechMode==='whisper')s.speechMode='masked'
}
function bindSpeech(){
  function invalidate(){
    s.script=null;s.more=[];takesApproved=false;$('approval').textContent='Draft · speech off';mixer();changed()
    if(s.voice==='recording')$('hear').disabled=true
  }
  $('script').value=script
  $('script').oninput=e=>{script=e.target.value;invalidate()}
  $('import').onchange=async e=>{
    const f=e.target.files[0];if(!f)return
    if(f.size>64000)return message('Script must be 64,000 bytes or less',true)
    try{script=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await f.arrayBuffer())}
    catch{return message('That file is not UTF-8 text.',true)}
    collectionName=f.name.replace(/\.txt$/i,'').slice(0,80)
    invalidate();controls()
  }
  $('collection').onchange=async e=>{
    const id=e.target.value;if(!id)return
    if(script.trim()&&!s.script&&!confirm('Replace the current unapproved draft?'))return controls()
    const item=await api('collections/load',{id})
    script=item.text;files=[];collectionName=item.name;takesApproved=item.recording;s.more=[]
    if(item.script){useScript(item.script);if(item.recording)s.voice='recording'}else s.script=null
    dropRecordedVoice();mixer();controls();changed()
    message(item.script?'Opened approved collection · '+item.name:'Opened draft · '+item.name+'. Review and approve it to include speech.')
  }
  $('keep').onclick=()=>{
    if(!script.trim())return message('Write or import a script before saving it.',true)
    dialog(`<h2>Save collection</h2><p>${s.script?'Saves this approved version under a name.':'Saves this draft. It stays silent until you approve it.'} Approved versions are never edited in place.</p>
      <label>Collection name<input type="text" id="newName" maxlength="80" value="${esc(collectionName)}"></label>
      <button class="primary" id="store">Save collection</button><p id="saveError"></p>`)
    $('newName').select()
    $('store').onclick=async()=>{
      const name=$('newName').value.trim()
      if(name!==collectionName&&catalog.collections.some(c=>c.name===name)&&!confirm(`Point “${name}” at this text instead?`))return
      $('store').disabled=true
      try{
        const result=await api('collections/save',{name,script:s.script,text:s.script?null:script})
        catalog.collections=result.collections;collectionName=name;$('modal').close();controls();message('Collection saved · '+name)
      }catch(e){$('saveError').textContent=e.message;$('store').disabled=false}
    }
  }
  $('voice').onchange=e=>{
    const wasRecording=s.voice==='recording'
    s.voice=e.target.value;files=[]
    // The approval covers the exact text, so synthetic voices can be swapped freely.
    if(s.voice==='recording'&&!takesApproved){s.script=null;s.more=[]}
    if(wasRecording!==(s.voice==='recording'))s.more=[]
    if(s.voice!=='recording'&&s.speechMode==='whisper')s.speechMode='masked'
    mixer();controls();changed()
  }
  $('hear').onclick=e=>hear(e.currentTarget,s.voice,s.speechMode,s.voice==='recording'?s.script:null)
  if($('takes'))$('takes').onchange=e=>{
    files=[...e.target.files];$('order').textContent=files.map(f=>f.name).join(' · ');invalidate()
  }
  $('remove').onclick=()=>{
    if(script&&!confirm('Clear the current workspace? Saved versions stay private.'))return
    script='';files=[];collectionName='';invalidate();dropRecordedVoice();controls()
  }
  $('treatment').onchange=e=>{s.speechMode=e.target.value||'masked';mixer();controls();changed()}
  $('pan').oninput=e=>{s.pan=+e.target.value;fill(e.target);e.target.parentNode.querySelector('output').value=panText(s.pan);changed()}
  fill($('pan'))
  all('[data-main]').forEach(el=>el.onchange=()=>{s[el.dataset.main]=el.checked;changed()})
  all('[data-more]').forEach(el=>el.onchange=()=>{
    const id=el.dataset.more
    s.more=el.checked?[...s.more,id]:s.more.filter(x=>x!==id);changed()
  })
  $('addVoice').onclick=()=>{
    const first=s.script||approvedCollections()[0].script
    const other=catalog.voices.find(v=>v.installed&&v.id!==s.voice&&!s.layers.some(l=>l.voice===v.id))
    s.layers.push({script:first,more:[],voice:other?other.id:'flite',mode:'masked',gain:0,pan:s.layers.length%2?.4:-.4,
      loop:s.loop,lineGap:s.lineGap,passGap:s.passGap,order:s.order,start:s.speechStart,mute:false,solo:false})
    mixer();controls();changed()
  }
  all('.voiceCard').forEach(card=>{
    const i=+card.dataset.layer,layer=s.layers[i]
    card.querySelectorAll('[data-key]').forEach(el=>{
      const key=el.dataset.key
      if(el.type==='range'){
        fill(el)
        el.oninput=()=>{layer[key]=+el.value;fill(el);el.parentNode.querySelector('output').value=key==='pan'?panText(layer[key]):db(layer[key]);changed()}
      }else el.onchange=()=>{
        layer[key]=el.type==='number'?(el.value===''?null:Number(el.value)):el.value
        if(key==='script'){layer.more=[];if(layer.voice==='recording'&&!approvedCollections().some(c=>c.script===layer.script&&c.recording))layer.voice='flite'}
        if(layer.voice!=='recording'&&layer.mode==='whisper')layer.mode='masked'
        if(key==='script'||key==='voice')controls()
        changed()
      }
    })
    card.querySelectorAll('[data-layer-loop]').forEach(b=>b.onclick=()=>{layer.loop=b.dataset.layerLoop==='true';controls();changed()})
    card.querySelectorAll('[data-flag]').forEach(b=>b.onclick=()=>{const k=b.dataset.flag;layer[k]=!layer[k];controls();changed()})
    card.querySelector('[data-hear]').onclick=e=>hear(e.currentTarget,layer.voice,layer.mode,layer.voice==='recording'?layer.script:null)
    card.querySelector('[data-drop]').onclick=()=>{
      s.layers.splice(i,1)
      if(!s.layers.length){s.voiceMute=false;s.voiceSolo=false}
      mixer();controls();changed()
    }
  })
  $('approve').onclick=()=>{
    const recorded=s.voice==='recording'
    if(!script.trim())return message('Enter or import the exact script first.',true)
    if(recorded&&(!files.length||files.some(f=>f.size>64000000)||files.reduce((a,f)=>a+f.size,0)>128000000))return message('Select PCM WAV files up to 64 MB each and 128 MB total.',true)
    const voiceName=recorded?files.map(f=>esc(f.name)).join(' · '):'Offline synthetic voices. You can change the voice later without changing this text.'
    dialog(`<h2>Review exact script</h2><pre></pre><p>${voiceName}</p>
      ${recorded?'<label class="check"><input type="checkbox" id="whispered">These recordings are genuinely whispered.</label>':''}
      <label class="check"><input type="checkbox" id="confirmed">I approve this text and have rights for internal use of the selected voice or recordings.</label>
      <button class="primary" id="confirmText">Approve &amp; include</button><p id="approvalError"></p>`)
    $('dialogContent').querySelector('pre').textContent=script
    $('confirmText').onclick=async()=>{
      if(!$('confirmed').checked){$('approvalError').textContent='Confirm internal approval first.';return}
      $('confirmText').disabled=true
      try{
        const whispered=recorded&&$('whispered').checked
        const a=await api('approve',{text:script,confirmed:true,takes:recorded?await Promise.all(files.map(asData)):[],whispered})
        useScript(a.id);takesApproved=recorded;s.more=[]
        const draft=catalog.collections.find(c=>c.name===collectionName&&!c.script)
        if(draft&&(await api('collections/load',{id:draft.id})).text===script)
          catalog.collections=(await api('collections/save',{name:collectionName,script:a.id})).collections
        $('modal').close();mixer();controls();changed();message('Approved locally. Save a preset or collection to reopen this version.')
      }catch(e){$('approvalError').textContent=e.message;$('confirmText').disabled=false}
    }
  }
}
function controls(){
  all('[data-tab]').forEach(el=>el.classList.toggle('on',el.dataset.tab===tab))
  $('controls').innerHTML=({music,nature,frequency:frequencies,speech})[tab]()
  if(tab==='speech'){bindSpeech();outlook();$('advanced').ontoggle=e=>advanced=e.target.open}
  all('[data-set]').forEach(el=>{
    const key=el.dataset.set
    function update(){
      let v=el.value
      if(el.type==='number'||el.type==='range'||el.hasAttribute('data-number'))v=v===''?null:Number(v)
      s[key]=v
      if(el.type==='range'){
        fill(el);el.parentNode.querySelector('output').value=Math.round(v*100)+'%'
      }
      if(key==='speechMode'){mixer();controls();changed();return}
      if(key==='mode'){
        if(v==='solfeggio'){s.carrier=528;s.sweep=false}
        controls()
      }
      if(['octave','temperament','exact','a4'].includes(key)){
        if(key==='a4')all('[data-tune]').forEach(b=>b.classList.toggle('on',b.dataset.tune===String(v)||b.dataset.tune==='Custom'&&![432,440].includes(v)))
        pitch()
      }
      mixer();changed()
    }
    if(el.type==='range'){fill(el);el.oninput=update}else el.onchange=update
  })
  all('[data-loop]').forEach(b=>b.onclick=()=>{s.loop=b.dataset.loop==='true';controls();changed()})
  all('[data-tune]').forEach(b=>b.onclick=()=>{
    if(b.dataset.tune==='Custom'){
      $('tuning').open=true;document.querySelector('[data-set=a4]').select()
    }else{s.a4=+b.dataset.tune;s.exact=null;pitch();controls();changed()}
  })
  all('[data-env]').forEach(b=>b.onchange=()=>{
    let k=b.dataset.env
    s.nature=b.checked?[...s.nature,k]:s.nature.filter(x=>x!==k)
    controls();mixer();changed()
  })
  all('[data-level]').forEach(el=>{
    fill(el)
    el.oninput=()=>{fill(el);s.levels[el.dataset.level]=+el.value;el.nextElementSibling.value=db(+el.value);changed()}
  })
  if($('evolve'))$('evolve').onchange=e=>{s.evolve=e.target.checked;changed()}
  if($('original'))$('original').onclick=()=>{
    const base=catalog.factory[s.base];s.levels=copy(base.levels);s.nature=copy(base.nature);controls();mixer();changed()
  }
  if($('sweep'))$('sweep').onchange=e=>{s.sweep=e.target.checked;controls();changed()}
}
all('[data-tab]').forEach(el=>el.onclick=()=>{tab=el.dataset.tab;controls()})
$('save').onclick=()=>{
  dialog(`<h2>Save a new preset</h2><p>Your copy stays on this computer. Factory presets and earlier saves are preserved.${script&&!s.script?' Unapproved drafts are excluded.':''}</p>
    <label>Preset name<input type="text" id="newName" maxlength="80" value="${esc(s.title)}"></label>
    <button class="primary" id="store">Save preset</button><p id="saveError"></p>`)
  $('newName').select()
  $('store').onclick=async()=>{
    $('store').disabled=true
    try{
      const name=$('newName').value.trim()
      const data=await api('save',{settings:{...s,title:name}})
      s.title=name;catalog.saved=data.saved;$('modal').close()
      $('title').textContent=name;$('title').classList.toggle('long',name.length>19);changed();message('Saved to Presets · '+name)
    }catch(e){$('saveError').textContent=e.message;$('store').disabled=false}
  }
}
function navigate(to){
  page=to;all('[data-page]').forEach(b=>b.classList.toggle('on',b.dataset.page===page))
  $('browser').hidden=page==='studio';$('studio').hidden=page!=='studio'
  if(page==='library')library()
  if(page==='presets')presets()
  window.scrollTo(0,0)
}
all('[data-page]').forEach(b=>b.onclick=()=>navigate(b.dataset.page))
function presets(){
  function card(item,saved=false){
    const i=idx(item.base),tone=colors[i]
    return `<button class="panel card" style="--tone:${tone}" data-${saved?'saved':'factory'}="${saved?item.id:item.base}">${lotus(i)}<span>${esc(item.title)}<small>${i===0&&item.base!=='root'?'Hybrid · '+(item.base==='hybrid'?'Without pair':'With pair'):chakras[i]+' Chakra · '+catalog.notes[chakras[i]]}</small></span></button>`
  }
  $('browser').innerHTML=`<h1>Presets</h1><p>Load a starting point, then save your changes as a new version.</p>
  <h2>My presets</h2>${catalog.saved.length?`<div class="cards">${catalog.saved.map(x=>card(x,true)).join('')}</div>`:'<p>No custom presets yet. Use Save preset in the studio.</p>'}
  <h2>Factory collection</h2><div class="cards">${Object.values(catalog.factory).map(x=>card(x)).join('')}</div>`
  all('[data-factory]').forEach(b=>b.onclick=()=>loadFactory(b.dataset.factory))
  all('[data-saved]').forEach(b=>b.onclick=()=>reopen(b.dataset.saved))
}
const recordName=r=>r.title.replace(/^.+? Chakra - [A-G] - /,'').replace(/^Hybrid Signature - /,'')
function library(){
  const items=records.filter(r=>filter==='all'||(r.preview?'preview':'render')===filter)
  $('browser').innerHTML=`<div class="sectionTitle"><h1>Render library</h1>
  <div class="segmented">${[['all','All'],['render','Renders'],['preview','Previews']].map(([k,v])=>`<button class="${k===filter?'on':''}" data-filter="${k}">${v}</button>`).join('')}</div></div>
  <p>Local masters and isolated stems. Verification reflects the engine report at render time.</p>
  <div class="gap">${items.map(r=>`<div class="panel listItem"><button class="round" data-listen="${r.id}" aria-label="Play ${esc(r.title)}">${icon('play')}</button>
    <div><h3>${esc(recordName(r))} ${r.preview?'· Preview':''} ${r.speech?'· Includes speech':''}</h3><p>${new Date(r.time*1000).toLocaleString()} · ${time(r.seconds)} · ${r.tracks[0].split('.')[1].toUpperCase()} · ${r.hz/1000} kHz · ${r.lufs} LUFS-I · ${r.peak} dBTP</p></div>
    <span class="${r.passed?'badge':''}">${r.passed?'Verified':'Review'}</span>
    <button class="ghost" data-details="${r.id}">Recipe</button><button data-open="${r.id}" aria-label="Open folder">${icon('folder')}</button></div>`).join('')||'<p>No matching audio yet.</p>'}</div>`
  all('[data-filter]').forEach(b=>b.onclick=()=>{filter=b.dataset.filter;library()})
  all('[data-listen]').forEach(b=>b.onclick=()=>review(records.find(r=>r.id===b.dataset.listen),true))
  all('[data-open]').forEach(b=>b.onclick=()=>api('open',{id:b.dataset.open}))
  all('[data-details]').forEach(b=>b.onclick=async()=>{
    const r=records.find(r=>r.id===b.dataset.details),d=await api('details',{id:r.id})
    dialog(`<h2>${esc(r.title)}</h2><p>${esc(r.folder)} · ${r.tracks.length} audio files</p>${d.disclosure?`<pre>${esc(d.disclosure)}</pre>`:''}<pre>${esc(JSON.stringify(d.recipe,null,2))}</pre><button class="primary" id="listen">Load in player</button>`)
    $('listen').onclick=()=>{$('modal').close();loadTrack(r)}
  })
}
async function review(item,play=false,snapshot=''){
  if(!item.speech)return loadTrack(item,play)
  const d=await api('details',{id:item.id})
  dialog(`<h2>Speech disclosure</h2><pre>${esc(d.disclosure)}</pre><button class="primary" id="listen">${play?'Play recording':'Load in player'}</button>`)
  $('listen').onclick=()=>{$('modal').close();loadTrack(item,play);loadedSettings=snapshot;changed()}
}
function loadTrack(item,play=false){
  current=item
  loadedSettings='';changed()
  $('trackName').textContent=recordName(item)+(item.preview?' · Preview':'')
  $('trackName').title=item.folder
  $('track').innerHTML=item.tracks.map(t=>`<option value="${t}">${t.startsWith('Master')?'Master mix':t.split('.')[0]} · ${t.split('.')[1].toUpperCase()}</option>`).join('')
  landscape($('cover'),Math.max(0,chakras.indexOf(item.chakra)))
  switchStem(play)
}
function switchStem(play=false){
  audio.pause()
  const query=new URLSearchParams({id:current.id,track:$('track').value})
  bins=[];draw();$('end').textContent=time(current.seconds)
  const url='/audio?'+query
  audio.src=url
  if(play)audio.play().catch(handle)
  api('wave?'+query).then(result=>{if(audio.getAttribute('src')===url){bins=result;draw()}}).catch(handle)
}
function draw(){
  const canvas=$('wave'),ctx=canvas.getContext('2d'),w=canvas.clientWidth,h=canvas.clientHeight
  canvas.width=2*w;canvas.height=2*h;ctx.scale(2,2)
  const count=Math.floor(w/3.25),top=Math.max(...bins,.000001),fraction=audio.currentTime/(audio.duration||1)
  for(let i=0;i<count;i++){
    const piece=bins.slice(Math.floor(i*bins.length/count),Math.ceil((i+1)*bins.length/count))
    const amp=Math.max(2,Math.pow(Math.max(0,...piece)/top,.75)*(h-3))
    ctx.fillStyle=i/count<fraction?'#d3baff':'#797393'
    ctx.fillRect(i*w/count,(h-amp)/2,2,amp)
  }
}
new ResizeObserver(draw).observe($('waveWrap'))
function updatePlay(){
  $('play').innerHTML=icon(audio.paused?'play':'pause')
  $('play').setAttribute('aria-label',audio.paused?'Play':'Pause')
}
audio.onplay=audio.onpause=updatePlay;updatePlay()
audio.onloadedmetadata=()=>{$('end').textContent=time(audio.duration);$('seek').max=audio.duration;draw()}
audio.ontimeupdate=()=>{$('pos').textContent=time(audio.currentTime);$('seek').value=audio.currentTime;draw()}
audio.onerror=()=>message('Playback failed. Check the file in its output folder or use Chrome or Edge.',true)
$('seek').oninput=e=>{if(audio.readyState)audio.currentTime=+e.target.value}
$('track').onchange=()=>{
  if(/^(Dry|Treated) speech/.test($('track').value)&&+$('volume').value>25){
    $('volume').value=25;volume();message('Playback volume lowered for the louder dry reference.')
  }
  switchStem()
}
$('play').onclick=()=>{if(!current)return message('Generate a preview or load a recording from Library.');if(audio.paused)audio.play().catch(handle);else audio.pause()}
$('back').onclick=()=>audio.currentTime=0
$('forward').onclick=()=>{if(current)audio.currentTime=Math.min(audio.currentTime+10,audio.duration||0)}
function volume(){
  audio.volume=+$('volume').value/100;fill($('volume'));$('volumeBtn').innerHTML=icon(audio.muted||!audio.volume?'silent':'volume')
}
$('volume').oninput=()=>{audio.muted=false;volume()};volume()
$('volumeBtn').onclick=()=>{audio.muted=!audio.muted;volume()}
$('folder').onclick=()=>current&&api('open',{id:current.id})

function lock(active){
  pending=active
  $('preview').disabled=active;$('render').disabled=active
  $('status').hidden=!active
}
async function start(isPreview){
  if(pending)return
  if(script&&!s.script&&s.speechMode!=='background'&&!confirm('This script is unapproved. Continue without it?'))return
  lock(true)
  $('status').textContent='Preparing recipe…'
  try{
    rendering=JSON.stringify(s)
    await api('render',{settings:s,preview:isPreview?preview:null})
    poll()
  }catch(e){lock(false);handle(e)}
}
async function poll(){
  let job
  try{
    job=await api('status')
    $('connection').textContent='Engine online';$('connection').className='online'
  }catch{
    $('connection').textContent='Disconnected';$('connection').className=''
    $('status').textContent='Reconnecting to the local renderer…'
    return setTimeout(poll,2000)
  }
  if(job.status==='running'){
    lock(true)
    const seconds=time((Date.now()/1000)-job.start)
    const overall=job.long&&job.ratio!=null?` · ${Math.floor(job.ratio*100)}%`:''
    const left=job.remaining!=null?` · about ${spanText(job.remaining)} left`:''
    $('status').innerHTML=`<span>${job.cancelled?'Stopping at next checkpoint…':esc(job.stage)}${overall} · ${seconds}${left}</span>
    <progress aria-label="${job.long?'Overall progress':'Stage progress'}" ${job.ratio==null?'':`value="${job.ratio}" max="1"`}></progress>
    <button id="cancel" ${job.cancelled?'disabled':''}>${job.long?'Pause':'Cancel'}</button>`
    $('cancel').onclick=()=>api('cancel',{id:job.id})
    return setTimeout(poll,job.long?1500:500)
  }
  const snapshot=rendering;rendering=null;lock(false)
  forecast={key:null};estimateKey=null
  if(tab==='speech')outlook()
  savedWork().catch(handle);estimate()
  if(job.status==='error')return message(job.error,true)
  if(job.status==='cancelled')return message('Cancelled. No output published.')
  if(job.status==='paused')return message('Paused. Resume the saved recording under Output.')
  if(job.status==='done'){
    records=await api('library')
    if(page==='library'){filter='all';library()}
    const result=records.find(r=>r.id===job.result)
    if(!result)return message('Output unavailable. Refresh the library.',true)
    await review(result,false,snapshot)
    if(!result.speech){loadedSettings=snapshot||'';changed()}
    message(`${result.preview?'Preview ready':'Render verified'} · ${time(result.seconds)} · ${result.lufs} LUFS-I · ${result.peak} dBTP`)
  }
}
async function savedWork(){
  const items=await api('saved')
  const box=$('savedWork')
  box.hidden=!items.length
  box.innerHTML=items.length?'<h3>Unfinished recordings</h3>'+items.map(x=>`<div class="savedItem"><strong>${esc(x.title)}</strong>
    <p>${spanText(x.duration_s)} · ${Math.floor(x.progress*100)}% checkpoint · ${size(x.bytes)} used${x.running?' · rendering now':''}</p>
    <p>${esc(x.name)}${x.stage?' · '+esc(x.stage):''}</p>
    ${x.running?'':`<div class="row"><button class="ghost" data-resume="${esc(x.name)}">Resume</button><button class="ghost" data-discard="${esc(x.name)}">Discard</button></div>`}</div>`).join(''):''
  all('[data-resume]').forEach(b=>b.onclick=async()=>{
    if(pending)return message('Wait for the current render to finish first.')
    lock(true);$('status').textContent='Checking saved work…';rendering=null
    try{await api('resume',{name:b.dataset.resume});poll()}catch(e){lock(false);handle(e)}
  })
  all('[data-discard]').forEach(b=>b.onclick=async()=>{
    if(!confirm('Delete the unfinished recording '+b.dataset.discard+'? This cannot be undone.'))return
    await api('discard',{name:b.dataset.discard});await savedWork()
  })
}
async function version(){
  const v=await api('version')
  if(!v.stale)return
  $('connection').textContent='Restart needed';$('connection').classList.add('stale')
  message('The studio files changed since this server started. Finish any render, then close and reopen the studio.',true)
}
$('preview').onclick=()=>start(true)
$('render').onclick=()=>start(false)
$('help').onclick=()=>dialog(`<h2>Using NextLevel Studio</h2>
<p>Choose a chakra to load its factory score and available reference recording. The landscape and tonic describe your selected recipe. The player always names the actual loaded audio.</p>
<p>Make adjustments, then use Preview. Changes are rendered offline. Select a shorter preview to hear just the opening. Set a longer preview if your script will not fit.</p>
<p>M mutes a layer. S solos enabled layers together. Resonance and instruments share the music bus. Noise and field recordings share the nature bus. The faders set relative balance before common loudness matching. Playback volume is independent.</p>
<p>Recordings of 30 minutes or more are built in saved segments. Pause them, close the studio or restart the computer, then resume under Output. Changing an approved script or the recipe starts a new recording.</p>
<p>Save a preset to keep your settings. Render audio creates a verified local master. Choose a stem below the player title to inspect it. Reduce playback volume before switching to dry speech.</p>
<p>Affirmations: write or open a collection, approve it, then choose a voice and a speech mode. The play button beside the voice speaks a neutral sentence, not your script. Masked speech sits under the music; audible mode is for clear affirmations. Whisper-style is processed speech. True whisper uses only recordings you declare as whispered. Extra voices and combined collections are under Advanced Settings.</p>
<p>Begin at low volume. Chakra associations are musical conventions. Technical verification cannot determine comfort or whether every listener will hear the speech.</p>`)
async function init(){
  const [data,list,status]=await Promise.all([api('catalog'),api('library'),api('status')])
  catalog=data;keys=Object.keys(data.factory);chakras=Object.keys(data.notes);records=list
  $('connection').className='online';$('connection').textContent='Engine online'
  loadFactory('heart')
  await savedWork();await version()
  if(status.status==='running')poll()
}
init().catch(handle)
