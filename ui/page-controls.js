// Pointer shortcuts mirror the editable percentage fields. Page coordinates use
// the visible, rotated page to match the PDF engine.
function percent(event, canvas) {
  const box=canvas.getBoundingClientRect();
  const clamp=value=>Math.min(100,Math.max(0,Math.round(value)));
  return {x:clamp(100*(event.clientX-box.left)/box.width),y:clamp(100*(event.clientY-box.top)/box.height)};
}
function includesPage(value,page) {
  if (!value.trim()) return true;
  return value.split(",").some(part=>{
    const match=part.trim().match(/^(\d+)(?:\s*[-–]\s*(\d+))?$/);
    if (!match) return false;
    const first=Number(match[1]),last=Number(match[2]||first);
    return Math.min(first,last)<=page && page<=Math.max(first,last);
  });
}
export function drawAnnotation(tool,draft,selection=null) {
  const canvas=document.querySelector(".edit-overlay");
  if (!tool || !canvas) return;
  const rect=canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const dpr=window.devicePixelRatio || 1;
  canvas.width=Math.round(rect.width*dpr);
  canvas.height=Math.round(rect.height*dpr);
  const ctx=canvas.getContext("2d");
  ctx.scale(dpr,dpr);
  const opts=draft.opts, w=rect.width/100,h=rect.height/100;
  if (!selection && !includesPage(opts.pages || "",draft.preview.page)) return;
  ctx.strokeStyle="#176342";ctx.lineWidth=1.5;
  if (tool.id==="pdf-add-text" && opts.position==="Custom point") {
    const x=Number(opts.x)*w,y=Number(opts.y)*h;
    ctx.beginPath();ctx.arc(x,y,4,0,Math.PI*2);ctx.stroke();
    ctx.beginPath();ctx.moveTo(x-7,y);ctx.lineTo(x+7,y);ctx.moveTo(x,y-7);ctx.lineTo(x,y+7);ctx.stroke();
  } else if (tool.id==="pdf-redact-area") {
    const {left,top,right,bottom}=selection || opts;
    ctx.fillStyle="rgba(111,50,44,.19)";ctx.strokeStyle="#993e33";
    ctx.fillRect(left*w,top*h,(right-left)*w,(bottom-top)*h);
    ctx.setLineDash([4,3]);ctx.strokeRect(left*w,top*h,(right-left)*w,(bottom-top)*h);
  }
}
function rectangle(first,second) {
  return {left:Math.min(first.x,second.x),top:Math.min(first.y,second.y),right:Math.max(first.x,second.x),bottom:Math.max(first.y,second.y)};
}
export function setupPageControls(main,currentTool,getDraft,refresh,isBusy) {
  let drag=null;
  const redraw=()=>{const tool=currentTool();if (tool) drawAnnotation(tool,getDraft(tool));};
  main.addEventListener("load",event=>{if(event.target.id==="preview-image") redraw();},true);
  window.addEventListener("resize",redraw);
  const save=(values,tool)=>{
    const draft=getDraft(tool);
    for(const [key,value] of Object.entries({...values,pages:draft.preview.page})) draft.opts[key]=String(value);
    refresh();
  };
  main.addEventListener("pointerdown",event=>{
    if (!event.isPrimary||event.button!==0||!event.target.matches(".edit-overlay")||isBusy()) return;
    const tool=currentTool();
    if (!tool) return;
    const point=percent(event,event.target);
    if (tool.id==="pdf-add-text") {save({position:"Custom point",x:Math.min(99,point.x),y:Math.min(99,point.y)},tool);return;}
    drag={canvas:event.target,id:event.pointerId,point,tool};
    event.target.setPointerCapture(event.pointerId);
  });
  main.addEventListener("pointermove",event=>{
    if (drag?.id!==event.pointerId) return;
    drawAnnotation(drag.tool,getDraft(drag.tool),rectangle(drag.point,percent(event,drag.canvas)));
  });
  main.addEventListener("pointerup",event=>{
    if (drag?.id!==event.pointerId) return;
    const area=rectangle(drag.point,percent(event,drag.canvas));
    const tool=drag.tool;
    drag=null;
    if (area.right>area.left && area.bottom>area.top) save(area,tool);else redraw();
  });
  main.addEventListener("pointercancel",()=>{drag=null;redraw();});
}
