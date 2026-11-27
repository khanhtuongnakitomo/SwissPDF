import "./style.css";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { getCurrentWebview } from "@tauri-apps/api/webview";
import { open as pickNative } from "@tauri-apps/plugin-dialog";
import { icon } from "./icons.js";
import { navigation, library, toolScreen, recentScreen, engineScreen, editorScreen, previewPanel, loadError, selectChoices, canPreview, canPreviewOffice, setOfficeExtensions, categories, unavailable, extension, basename } from "./views.js";
import { setupPageControls, drawAnnotation } from "./page-controls.js";

const state = { view:"home", category:"", filter:"", search:"", ops:[], engines:{}, ready:false, error:"", selected:"", drafts:new Map(), jobs:[], running:"" };
const main = document.getElementById("main-content");
const search = document.getElementById("search");
const toast = document.getElementById("toast");
let toastTimer, loadingCatalog = false;
document.querySelectorAll("[data-icon]").forEach(node => node.innerHTML = icon(node.dataset.icon));
function message(value) { return String(value?.message || value); }
function announce(text) {
  clearTimeout(toastTimer);
  toast.hidden=false;
  toast.textContent=text;
  toastTimer=setTimeout(()=>{toast.hidden=true;},5500);
}
function getDraft(tool) {
  if (!state.drafts.has(tool.id)) state.drafts.set(tool.id, {
    files:[], opts:Object.fromEntries(tool.options.map(opt=>[opt.key, String(opt.default ?? (opt.type==="select" ? opt.choices?.[0] : "") ?? "")])),
    destination:"", result:null, error:"", preview:{path:"",page:1,pages:0}
  });
  return state.drafts.get(tool.id);
}
function getTool() { return state.ops.find(op=>op.id===state.selected); }
function officeExtensions() { return state.ops.filter(op=>["convert-office","convert-drawing"].includes(op.id)).flatMap(op=>op.inputs); }
function refresh() {
  document.getElementById("navigation").innerHTML=navigation(state);
  document.querySelector(".side-footer .nav-link").classList.toggle("selected", state.view==="engines");
  document.getElementById("engine-dot").classList.toggle("ready", state.ready);
  if (state.error) {main.innerHTML=loadError(state.error); return;}
  if (!state.ready) return;
  const tool=getTool();
  const title = state.view==="tool" ? tool.title : state.view==="recent" ? "Recent activity" : state.view==="engines" ? "Local engines" : state.view==="studio" ? "Office editor" : state.search.trim() ? "Search results" : state.category ? state.category : "Tool library";
  document.getElementById("crumb").textContent=title;
  main.innerHTML=state.view==="tool" ? toolScreen(state,tool,getDraft(tool)) : state.view==="recent" ? recentScreen(state) : state.view==="engines" ? engineScreen(state) : state.view==="studio" ? editorScreen(state) : library(state);
  document.title=title+" · SwissPDF";
}
function refreshPreview(draft,tool) {
  const target=document.getElementById("preview-panel");
  if (target && state.view==="tool" && state.selected===tool.id) target.innerHTML=previewPanel(draft,tool);
}
function go(view, {category="",id=""}={}) {
  state.view=view; state.category=category; state.filter=""; state.search=""; search.value="";
  state.selected=id;
  closeMenu(); refresh();
  document.querySelector(".workbench").scrollTop=0;
  window.scrollTo(0,0);
  main.focus({preventScroll:true});
}
function closeMenu() {
  document.body.classList.remove("menu-open");
  document.querySelector(".mobile-menu").setAttribute("aria-expanded","false");
}
async function start() {
  if (loadingCatalog) return;
  loadingCatalog=true;
  state.error="";
  try {
    if (!isTauri()) throw Error("Open SwissPDF in its desktop window to connect to the local file engines.");
    const result=await invoke("catalog");
    state.ops=result.operations; state.engines=result.engines; state.ready=true;
    setOfficeExtensions(officeExtensions());
  } catch (err) {state.error=message(err);}
  finally {loadingCatalog=false;refresh();}
}
async function preview(path,page,draft,tool,loadOffice=false) {
  const previous=draft.preview;
  const token={ path, page, pages:previous.path===path?previous.pages:0, loading:canPreview(path)||(loadOffice && canPreviewOffice(path)), dataUrl:"",error:"" };
  draft.preview=token;
  refreshPreview(draft,tool);
  if (!path || !token.loading) return;
  try {
    const data=await invoke("preview_file",{file:path,page});
    if (draft.preview!==token) return;
    if (!/^data:image\/(?:png|jpeg|webp);base64,/i.test(data.dataUrl)) throw Error("The engine returned an unreadable preview.");
    Object.assign(token,{dataUrl:data.dataUrl,pages:data.pages,width:data.width,height:data.height});
  } catch (err) {
    if (draft.preview===token) token.error=message(err);
  } finally {
    if (draft.preview===token) {token.loading=false;refreshPreview(draft,tool);}
  }
}
function syncChoices(tool,draft) {
  for (const opt of tool.options.filter(o=>o.type==="select")) {
    const choices=selectChoices(tool,opt,draft.files);
    if (!choices.includes(draft.opts[opt.key])) draft.opts[opt.key]=choices.includes(opt.default)?opt.default:choices[0]||"";
  }
}
function addFiles(paths,tool,draft) {
  if (!paths?.length) return;
  if (state.running===tool.id) {announce("This tool is still working.");return;}
  if (!tool.multiple && paths.length>1) {announce("Choose one file for this tool.");return;}
  const wrong=paths.filter(path=>!tool.inputs.includes(extension(path)));
  const accepted=paths.filter(path=>tool.inputs.includes(extension(path)));
  if (!accepted.length) {announce("This tool doesn’t accept "+(wrong.length===1 ? basename(wrong[0]) : "those file types")+".");return;}
  const old=tool.multiple ? draft.files : [];
  const seen=new Set(old.map(path=>path.toLowerCase()));
  const fresh=accepted.filter(path=>{
    const lower=path.toLowerCase();
    if (seen.has(lower)) return false;
    seen.add(lower); return true;
  });
  if (!fresh.length) {announce("Those files are already in the list.");return;}
  draft.files=[...old,...fresh]; draft.error="";draft.result=null;
  syncChoices(tool,draft);
  const showNew=!draft.files.includes(draft.preview.path);
  if (showNew) preview(draft.files[0],1,draft,tool);
  refresh();
  if (wrong.length) announce("Skipped "+wrong.length+" unsupported "+(wrong.length===1?"file.":"files."));
}
async function selectInput(tool,draft) {
  const value=await pickNative({multiple:tool.multiple,directory:false,title:'Choose input '+(tool.multiple?'files':'file'),filters:[{name:"Supported files",extensions:tool.inputs}]});
  if (value) addFiles(Array.isArray(value)?value:[value],tool,draft);
}
async function run(tool,draft) {
  if (state.running || draft.files.length<(tool.minFiles || 1)) return;
  state.running=tool.id;draft.error="";draft.result=null;refresh();
  try {
    const args={op:tool.id,files:[...draft.files],opts:{...draft.opts},destination:draft.destination};
    const result=await invoke("process_job",args);
    draft.result=result.files;
    state.jobs.unshift({title:tool.title,op:tool.id,files:result.files,time:new Date()});
    // Show the first viewable output so edits can be checked immediately.
    const output=result.files.find(canPreview);
    if (output) preview(output,1,draft,tool);
    announce("Saved "+result.files.length+" "+(result.files.length===1?"file.":"files."));
  } catch (err) {draft.error=message(err); if (state.selected!==tool.id) announce(tool.title+" failed. Open the tool for details.");}
  finally {state.running="";refresh();}
}
async function editor() {
  if (!state.ready) return;
  if (unavailable(state.engines.libreoffice)) {go("engines");announce("LibreOffice must be available to open the editor.");return;}
  const extensions=["pdf",...officeExtensions()];
  const path=await pickNative({multiple:false,directory:false,title:"Open in LibreOffice",filters:[{name:"Office documents and PDFs",extensions}]});
  if (typeof path==="string") {
    await invoke("edit_document",{path});
    announce("Opened "+basename(path)+" in LibreOffice.");
  }
}
const actions = {
  home:()=>go("home"),engines:()=>go("engines"),editor,retry:start,
  "new-document":async button=>{
    await invoke("new_document",{kind:button.dataset.kind});
    announce("Opened a new file in LibreOffice.");
  },
  "toggle-menu":()=>{const open=document.body.classList.toggle("menu-open");document.querySelector(".mobile-menu").setAttribute("aria-expanded",String(open));},
  nav:button=>{const nav=button.dataset.nav; categories[nav] ? go("home",{category:nav}):go(nav);},
  tool:button=>{if (state.ops.some(op=>op.id===button.dataset.id)) go("tool",{id:button.dataset.id});},
  filter:button=>{state.filter=button.dataset.category;refresh();document.querySelector('.filter.active')?.focus({preventScroll:true});},
  "clear-search":()=>go("home"),
  pick:(button,tool,draft)=>selectInput(tool,draft),
  destination:async(button,tool,draft)=>{
    const selected=await pickNative({directory:true,multiple:false,title:"Choose output folder",...(draft.destination?{defaultPath:draft.destination}:{})});
    if (typeof selected==="string") {draft.destination=selected;refresh();}
  },
  "reset-destination":(button,tool,draft)=>{draft.destination="";refresh();},
  "preview-input":(button,tool,draft,i)=>{preview(draft.files[i],1,draft,tool);refresh();},
  "preview-output":(button,tool,draft,i)=>{preview(draft.result[i],1,draft,tool,true);refresh();},
  "load-office-preview":(button,tool,draft)=>preview(draft.preview.path,1,draft,tool,true),
  "prev-page":(button,tool,draft)=>preview(draft.preview.path,Math.max(1,draft.preview.page-1),draft,tool,true),
  "next-page":(button,tool,draft)=>preview(draft.preview.path,Math.min(draft.preview.pages,draft.preview.page+1),draft,tool,true),
  remove:(button,tool,draft,i)=>{
    const [removed]=draft.files.splice(i,1);
    draft.result=null;draft.error="";syncChoices(tool,draft);
    if (!draft.files.includes(draft.preview.path) || draft.preview.path===removed) preview(draft.files[Math.min(i,draft.files.length-1)]||"",1,draft,tool);
    refresh();
  },
  "move-up":(button,tool,draft,i)=>moveFile(draft,i,-1),
  "move-down":(button,tool,draft,i)=>moveFile(draft,i,1),
  run:(button,tool,draft)=>run(tool,draft),
  open:(button,tool,draft,i)=>openOutput(button,draft,i,false),
  reveal:(button,tool,draft,i)=>openOutput(button,draft,i,true)
};
function moveFile(draft,i,delta) {
  const target=i+delta;
  if (target<0 || target>=draft.files.length) return;
  [draft.files[target],draft.files[i]]=[draft.files[i],draft.files[target]];
  draft.result=null;draft.error="";
  refresh();
  document.querySelector('[data-action="'+(delta===1?"move-down":"move-up")+'"][data-index="'+target+'"]:enabled')?.focus({preventScroll:true});
}
function openOutput(button,draft,i,reveal) {
  const job=button.closest("[data-job]");
  const path=(job ? state.jobs[Number(job.dataset.job)].files : draft.result)[i];
  if (!reveal && !unavailable(state.engines.libreoffice) && canPreviewOffice(path)) {
    return invoke("edit_document",{path});
  }
  return invoke("open_path",{path,reveal});
}
document.addEventListener("click", async event=>{
  const button=event.target.closest("button[data-action]");
  if (!button) {if (!event.target.closest(".sidebar")) closeMenu();return;}
  const handler=actions[button.dataset.action];
  if (!handler || button.disabled) return;
  try {
    const tool=getTool();
    await handler(button,tool,tool?getDraft(tool):null,Number(button.dataset.index));
  } catch (err) {announce(message(err));}
});
main.addEventListener("input", event=>{
  const key=event.target.dataset.option;
  if (key && state.view==="tool") {
    const draft=getDraft(getTool()); draft.opts[key]=event.target.value;
    drawAnnotation(getTool(),draft);
  }
});
search.addEventListener("input",()=>{
  state.search=search.value;state.filter="";state.category="";state.view="home";state.selected="";
  refresh();document.querySelector(".workbench").scrollTop=0;
});
document.addEventListener("keydown", event=>{
  if ((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="k") {event.preventDefault();closeMenu();search.focus();search.select();}
  if (event.key==="Escape") {
    closeMenu();
    if (document.activeElement===search) {if (search.value) go("home");else search.blur();}
  }
});
function clearDrop() {document.body.classList.remove("drag-active");}
if (isTauri()) getCurrentWebview().onDragDropEvent(event=>{
  const type=event.payload.type;
  if (type==="enter" || type==="over") {
    if (state.view==="tool") document.body.classList.add("drag-active");
  } else if (type==="drop") {
    clearDrop();
    const tool=getTool();
    if (state.view==="tool" && tool) addFiles(event.payload.paths,tool,getDraft(tool));
    else announce("Open a tool, then drop your files into it.");
  } else clearDrop();
}).catch(err=>announce("File drop is unavailable. Use Choose file. "+message(err)));
setupPageControls(main,()=>state.view==="tool" ? getTool() : null,getDraft,refresh,()=>Boolean(state.running));
start();

