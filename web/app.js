import {signal} from "./orb.js";
const $ = s => document.querySelector(s);
const listen=$("#listen"), hint=$("#hint"), input=$("form input"), result=$("article");
const dialog=$("dialog"), mic=$("select"), continuous=$("#continuous"), reduce=$("#reduce");
const history=[];
let recording, busy=false, repeating=false;
continuous.checked=localStorage.continuous==="true";
reduce.checked=localStorage.reduce==null ? matchMedia("(prefers-reduced-motion: reduce)").matches
  : localStorage.reduce==="true";
continuous.onchange=()=>{localStorage.continuous=continuous.checked;repeating=false;};
reduce.onchange=()=>{localStorage.reduce=reduce.checked;render();};
mic.onchange=()=>localStorage.device=mic.value;

async function status(){
  try{
    const res=await fetch("/status");
    const {connected,bpm}=await res.json();
    $("#link").classList.toggle("on",connected);
    $("#connection").textContent=connected?"Live connected":"Live offline";
    $("#tempo").textContent=connected?Number(bpm.toFixed(2))+" BPM":"";
  }catch{
    $("#link").classList.remove("on");
    $("#connection").textContent="Server offline";
    $("#tempo").textContent="";
  }
}
status();
setInterval(()=>{if(!document.hidden&&!busy)status();},6000);

function render(message=""){
  const on=!!recording?.node;
  $("#listen span").textContent=on?"Listening…":recording?"Connecting…":busy?"Processing…":"Listen";
  $("#listen use").setAttribute("href",recording?"#stop":"#mic");
  $("kbd").hidden=busy||!!recording;
  $("#cancel").hidden=!recording&&!repeating;
  listen.disabled=busy;
  $("#send").disabled=input.disabled=busy||!!recording;
  document.querySelectorAll("nav button").forEach(b=>b.disabled=busy||!!recording);
  hint.textContent=message;
  signal(on,0,reduce.checked);
}

function output(title,text){
  result.hidden=false;
  $("article strong").textContent=title;
  const pre=$("article pre");
  pre.textContent=text;
  pre.scrollTop=pre.scrollHeight;
  result.classList.toggle("error",text.includes("Error:"));
}
$("article .close").onclick=()=>result.hidden=true;
async function submit(job){
  if(busy||recording||!job)return;
  if(job==="/listen"){start(true);return;}
  busy=true;
  const voice=typeof job!=="string";
  let title=voice?"Voice command":job,text="",done=false;
  render(voice?"Transcribing locally…":"");
  output(title,"…");
  try{
    const res=await fetch("/command",{method:"POST",body:job,
      headers:{"X-Abletonius":"1","Content-Type":voice?"audio/wav":"text/plain"}});
    if(!res.ok)throw Error(res.status===409?"Another command is running.":"Command unavailable. Check the server.");
    const reader=res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer="";
    while(true){
      const chunk=await reader.read();
      if(chunk.done)break;
      buffer+=chunk.value;
      const lines=buffer.split("\n");
      buffer=lines.pop();
      for(const line of lines){
        const event=JSON.parse(line);
        if(!event){done=true;break;}
        if(event.transcript){title=event.transcript;hint.textContent="";}
        if(event.output)text+=event.output;
      }
      output(title,text.trim()||"…");
    }
    if(!done)throw Error("Connection lost. Check Live before retrying.");
  }catch(e){text+="\nError: "+e.message;repeating=false;}
  if(text.includes("Listening stopped."))repeating=false;
  text=text.trim()||"Done";
  history.unshift({title,text});
  history.length=Math.min(history.length,50);
  output(title,text);
  busy=false;
  render();
  status();
  if(repeating)start(true);
}
$("form").onsubmit=e=>{
  e.preventDefault();
  const cmd=input.value.trim();
  if(!cmd){input.focus();return;}
  input.value="";submit(cmd);
};
function wav(rec){
  const size=rec.count*2, bytes=new ArrayBuffer(44+size), view=new DataView(bytes);
  const tag=(i,s)=>[...s].forEach((c,j)=>view.setUint8(i+j,c.charCodeAt(0)));
  const u32=(i,n)=>view.setUint32(i,n,true);
  const u16=(i,n)=>view.setUint16(i,n,true);
  tag(0,"RIFF");u32(4,size+36);tag(8,"WAVEfmt ");u32(16,16);u16(20,1);u16(22,1);
  u32(24,rec.ctx.sampleRate);u32(28,rec.ctx.sampleRate*2);u16(32,2);u16(34,16);
  tag(36,"data");u32(40,size);
  let pos=44;
  for(const block of rec.blocks)for(const x of block){
    view.setInt16(pos,Math.max(-1,Math.min(1,x))*32767,true);pos+=2;
  }
  return bytes;
}
function release(stream){stream?.getTracks().forEach(t=>t.stop());}
function finish(send=false,message=""){
  const rec=recording;
  recording=null;
  if(!send)repeating=false;
  if(rec){
    clearTimeout(rec.timer);
    rec.node?.disconnect();
    release(rec.stream);
    rec.ctx?.close();
    if(send&&!rec.spoke){message="No speech detected";repeating=false;}
  }
  render(message);
  if(send&&rec?.spoke)submit(wav(rec));
}
async function start(loop){
  if(busy||recording)return;
  repeating=loop;
  const rec=recording={blocks:[],count:0,peak:0,spoke:false};
  render("Waiting for microphone access…");
  try{
    rec.ctx=new AudioContext({sampleRate:16000});
    await rec.ctx.resume();
    if(recording!==rec)return;
    rec.stream=await navigator.mediaDevices.getUserMedia({audio:{
      deviceId:localStorage.device?{exact:localStorage.device}:undefined,channelCount:1}});
    if(recording!==rec)return release(rec.stream);
    rec.stream.getAudioTracks()[0].onended=()=>{if(recording===rec)finish(false,"Microphone disconnected");};
    await rec.ctx.audioWorklet.addModule("/mic.js");
    if(recording!==rec)return;
    rec.node=new AudioWorkletNode(rec.ctx,"mic");
    rec.ctx.createMediaStreamSource(rec.stream).connect(rec.node).connect(rec.ctx.destination);
    render("Pause to send  ·  Esc to cancel");
    rec.timer=setTimeout(()=>{
      if(recording!==rec)return;
      if(repeating&&!rec.spoke){finish();start(true);}
      else finish(true);
    },60000);
    rec.node.port.onmessage=({data})=>{
      if(recording!==rec)return;
      rec.blocks.push(data);
      rec.count+=data.length;
      const rms=Math.sqrt(data.reduce((a,v)=>a+v*v,0)/data.length);
      signal(true,Math.min(1,rms*16),reduce.checked);
      if(rms>.006){
        rec.peak=rec.count;
        rec.spoke=true;
      }
      const silent=(rec.count-rec.peak)/rec.ctx.sampleRate;
      if(rec.count>=60*rec.ctx.sampleRate||rec.spoke&&silent>=2.5)finish(true);
      else if(!rec.spoke&&silent>=15){
        if(repeating){rec.blocks=[];rec.count=0;}
        else finish(false,"No speech detected");
      }
    };
  }catch(e){
    if(recording===rec)finish(false,e.name==="NotAllowedError"?
      "Microphone blocked. Allow access in browser settings.":"Microphone unavailable. Check your input device.");
  }
}
listen.onclick=()=>recording?finish(!!recording.node):start(continuous.checked);
$("#cancel").onclick=()=>finish();
addEventListener("pagehide",()=>finish());
addEventListener("keydown",e=>{
  if(dialog.open)return;
  if(e.key==="Escape"){finish();return;}
  if(e.code==="Space"&&!e.repeat&&!e.target.closest("input,select,button,pre")){
    e.preventDefault();listen.click();
  }
});
function show(id,title){
  document.querySelectorAll("dialog section").forEach(el=>el.hidden=el.id!==id);
  $("h2").textContent=title;
  dialog.showModal();
}
$("dialog .close").onclick=()=>dialog.close();
$("#settings").onclick=async()=>{
  show("options","Listening settings");
  mic.length=1;
  const devices=await navigator.mediaDevices.enumerateDevices();
  for(const d of devices)if(d.kind==="audioinput"&&d.deviceId&&d.deviceId!=="default")
    mic.add(new Option(d.label||"Microphone "+mic.length,d.deviceId));
  if([...mic.options].some(o=>o.value===localStorage.device))mic.value=localStorage.device;
  else delete localStorage.device;
};
$("#history").onclick=()=>{
  const log=$("#log div");
  log.textContent=history.length?"":"No commands in this tab yet.";
  $("#clear").hidden=!history.length;
  for(const {title,text} of history){
    const item=document.createElement("div");
    item.append(document.createElement("strong"),document.createElement("pre"));
    item.firstChild.textContent=title;item.lastChild.textContent=text;log.append(item);
  }
  show("log","Command history");
};
$("#clear").onclick=()=>{history.length=0;result.hidden=true;dialog.close();};
$("#commands").onclick=()=>show("list","Commands");
for(const [cmd,label] of Object.entries({
  "/live":"Open Live","/tracks":"Show tracks","/state":"Inspect selected track","/play":"Play","/stop":"Stop",
  "/instruments":"Browse instruments","/effects":"List effects","/analyze":"Measure Live playback",
  "/reference":"Capture system audio","/compare":"Compare playback","/prefs":"Show preferences"
})){
  const b=document.createElement("button");
  b.textContent=cmd;b.append(document.createElement("span"));b.lastChild.textContent=label;
  b.onclick=()=>{dialog.close();input.value=cmd;input.focus();};
  $("#list").append(b);
}
document.querySelectorAll("[data-cmd]").forEach(b=>b.onclick=()=>submit(b.dataset.cmd));
render();
