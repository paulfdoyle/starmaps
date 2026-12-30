// This entry loads only Mars assets; the native app already owns its star map.
if(new URLSearchParams(location.search).get('host')==='starmaps'){
 document.documentElement.classList.add('starmaps-native-host');
 let opened=false,timer;
 new MutationObserver(()=>{
  if(document.querySelector('dialog.mars-demo[open]')){opened=true;clearTimeout(timer);return;}
  if(opened){clearTimeout(timer);timer=setTimeout(()=>{if(!window.starmapsHostSuspended&&!document.querySelector('dialog.mars-demo[open]'))location.hash='starmaps-back';},100);}
 }).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['open']});
}
