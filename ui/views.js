import { icon } from "./icons.js";
import fontLicense from "./fonts/OFL.txt?url";

export const safe = value => String(value ?? "").replace(/[&<>"']/g, character =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
export const basename = path => String(path).split(/[/\\]/).pop();
export const extension = path => (basename(path).match(/\.([^.]+)$/)?.[1] || "").toLowerCase();
export const categories = { Convert: "convert", Organize: "layers", Edit: "edit" };
export const categoryText = {
  Convert: "Change file formats across documents, PDFs, and images.",
  Organize: "Combine files, split documents, and arrange pages.",
  Edit: "Update document content, page details, and PDF settings."
};
const featureIds = ["convert-office", "pdf-merge", "images-to-pdf"];
const featuredArt = ["office", "merge", "picture"];
const featuredLabels = ["Convert Office files", "Merge PDFs", "Images to PDF"];
const featuredText = ["Convert documents, spreadsheets, and slides.", "Bring several PDFs together in the order you choose.", "Turn a collection of images into one PDF."];
const previewExts = new Set(["pdf", "png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "gif"]);
export const canPreview = path => previewExts.has(extension(path));
const officeExts = new Set();
export const setOfficeExtensions = values => values.forEach(ext => officeExts.add(ext));
export const canPreviewOffice = path => officeExts.has(extension(path));
const colours = { Convert: "green", Organize: "ochre", Edit: "violet" };
const engineNames = { libreoffice: "LibreOffice", pymupdf: "PyMuPDF", pillow: "Pillow", python: "Python", tesseract: "Tesseract OCR", openpyxl: "openpyxl", rust: "Rust", tauri: "Tauri" };
export const unavailable = value => !value || /^(unavailable|missing|not installed|not found)$/i.test(value);

function toolIcon(tool) {
  const id = tool.id;
  if (/unlock|protect/.test(id)) return "lock";
  if (/cut|extract|split/.test(id)) return "scissors";
  if (/image|png|jpg/.test(id)) return "image";
  if (/slides/.test(id)) return "slides";
  if (/merge|combine|reorder/.test(id)) return "layers";
  if (/redact|replace|edit/.test(id)) return "edit";
  if (/rotate/.test(id)) return "rotate";
  if (/watermark/.test(id)) return "stamp";
  if (/number/.test(id)) return "list";
  if (/compress/.test(id)) return "compact";
  if (/text/.test(id)) return "text";
  return categories[tool.category] || "file";
}
function illustration(name) {
  if (name === "office") return '<div class="art art-office" aria-hidden="true"><i class="art-grid"></i><div class="paper back-sheet"><b>W</b><i></i><i></i><i></i></div><div class="paper front-sheet"><i class="fold"></i><b>PDF</b><i></i><i></i></div><span class="art-turn">'+icon("convert",15)+'</span></div>';
  if (name === "merge") return '<div class="art art-merge" aria-hidden="true"><i class="art-grid"></i><div class="paper merge-back"><i></i><i></i></div><div class="paper merge-mid"><i></i><i></i></div><div class="paper merge-front"><i class="fold"></i><b>PDF</b><i></i><i></i></div><span class="art-plus">'+icon("plus",13)+'</span></div>';
  return '<div class="art art-picture" aria-hidden="true"><i class="art-grid"></i><div class="photo photo-back"><i></i></div><div class="photo photo-front"><i></i></div><span class="picture-label">PDF '+icon("arrow",11)+'</span></div>';
}
export function navigation(state) {
  const active = name => (state.view === "home" && name === (state.category || "home")) || state.view === name;
  const nav = (action, label, symbol) => '<button class="nav-link '+(active(action) ? 'selected' : '')+'" data-action="nav" data-nav="'+action+'" '+(active(action) ? 'aria-current="page"' : '')+' title="'+safe(label)+'">'+icon(symbol)+'<span class="nav-title">'+safe(label)+'</span></button>';
  return '<div class="nav-group"><div class="nav-label">Workspace</div>'+nav("home", "Tool library", "grid")+nav("recent", "Recent activity", "history")+'</div><div class="nav-group"><div class="nav-label">Tools</div>'+nav("Convert","Convert files","convert")+nav("Organize","Organize pages","layers")+nav("Edit","Edit documents","edit")+nav("studio","Office editor","editor")+'</div>';
}
function heading(title, text, adornment="") {
  return '<div class="page-heading"><div><h1>'+safe(title)+'</h1>'+(text ? '<p>'+safe(text)+'</p>' : '')+'</div>'+adornment+'</div>';
}
function toolRow(tool) {
  return '<button class="tool-row" data-action="tool" data-id="'+safe(tool.id)+'"><span class="tile-icon '+(colours[tool.category] || "green")+'">'+icon(toolIcon(tool),19)+'</span><span class="tool-copy"><strong>'+safe(tool.title)+'</strong><small>'+safe(tool.description)+'</small></span>'+icon("next",16)+'</button>';
}
export function library(state) {
  const term = state.search.trim().toLowerCase();
  const showFeatured = !state.category && !term;
  const features = featureIds.flatMap((id,i) => {
    const op = state.ops.find(op => op.id === id);
    if (!op) return [];
    return '<button class="feature-card '+featuredArt[i]+'" data-action="tool" data-id="'+id+'">'+illustration(featuredArt[i])+'<div class="feature-copy"><div><strong>'+featuredLabels[i]+'</strong>'+icon("arrow",17)+'</div><p>'+featuredText[i]+'</p></div></button>';
  }).join("");
  const filtered = state.ops.filter(op => (!state.category || op.category === state.category) &&
    (!term || term.split(/\s+/).every(word => [op.title, op.description, op.category, op.id, ...op.inputs, op.output,...(op.options.find(o => o.key === "target")?.choices || [])].join(" ").toLowerCase().includes(word))));
  const title = term ? "Search results" : state.category ? ({Convert:"Convert files",Organize:"Organize pages",Edit:"Edit documents"}[state.category]) : "Tool library";
  const info = term ? filtered.length+' '+(filtered.length === 1 ? 'tool matches' : 'tools match')+' “'+state.search.trim()+'”' : state.category ? categoryText[state.category] : "Convert, organize, and edit your files on this device.";
  const chips = ["", ...Object.keys(categories)].map(cat => '<button class="filter '+(cat === state.filter ? "active" : "")+'" data-action="filter" data-category="'+cat+'" aria-pressed="'+(cat === state.filter)+'">'+(cat || "All")+'</button>').join("");
  const shown = filtered.filter(op => state.category || !state.filter || op.category === state.filter);
  return heading(title, info, (!term && !state.category ? '<button class="local-badge" data-action="nav" data-nav="studio">'+icon("editor",15)+'Open Office editor</button>' : ''))+
    (showFeatured && features ? '<section class="section quick"><h2>Quick access</h2><div class="feature-grid">'+features+'</div></section>' : '')+
    '<section class="section tools"><div class="section-head"><h2>'+(term ? 'Matching tools' : state.category ? 'Available tools' : 'All tools')+'</h2><span class="count">'+shown.length+'</span></div>'+
    (!state.category && !term ? '<div class="filters" aria-label="Filter by category">'+chips+'</div>' : '')+
    (shown.length ? '<div class="tool-grid">'+shown.map(toolRow).join("")+'</div>' : '<div class="empty outlined">'+icon("search",32)+'<h3>No matching tools</h3><p>Try a file extension or a shorter tool name.</p><button class="secondary" data-action="clear-search">Clear search</button></div>')+
    '</section>';
}
export const badge = path => {
  const ext = extension(path);
  const sheet = /^(xlsx?|ods|csv|tsv)$/.test(ext), slide = /^(pptx?|odp)$/.test(ext);
  const hue = ext === "pdf" ? "red" : sheet ? "green" : slide ? "ochre" : canPreview(path) ? "violet" : "blue";
  return '<span class="file-icon '+hue+'">'+icon(ext === 'pdf' ? 'pdf' : sheet ? 'table' : slide ? 'slides' : canPreview(path) ? 'image' : 'file',20)+'</span>';
};
export const selectChoices = (tool,opt,paths) => {
  const allowed = opt.choices || [];
  if (!tool.targetsByInput || opt.key !== "target" || !paths.length) return allowed;
  return allowed.filter(target => paths.every(path => (tool.targetsByInput[extension(path)] || allowed).includes(target)));
};
function optionFields(tool, draft) {
  const field = opt => {
    const value = draft.opts[opt.key] ?? opt.default ?? '', key = safe(opt.key), id = 'opt-'+key;
    const attrs = ' data-option="'+key+'" id="'+id+'"';
    let input;
    if (opt.type === "select") input = '<select'+attrs+'>'+selectChoices(tool,opt,draft.files).map(v => '<option value="'+safe(v)+'" '+(value === v ? "selected" : "")+'>'+safe(opt.key==="target" ? String(v).toUpperCase() : v)+'</option>').join("")+'</select>';
    else input = '<input'+attrs+' type="'+(['number','password'].includes(opt.type) ? opt.type : 'text')+'" value="'+safe(value)+'" placeholder="'+safe(opt.placeholder || '')+'" '+(opt.type === 'password' ? 'autocomplete="new-password"' : '')+' '+(opt.type === 'number' ? 'step="any"' : '')+'>';
    return '<div class="field"><label for="'+id+'">'+safe(opt.label)+'</label>'+input+'</div>';
  };
  return tool.options.length ? '<section class="box"><h2>Options</h2><div class="option-grid">'+tool.options.map(field).join("")+'</div></section>' : '';
}
const iconButton = (action,label,symbol,index,disabled=false) =>
  '<button type="button" class="icon-btn" data-action="'+action+'" '+(index==null?'':'data-index="'+index+'"')+' aria-label="'+safe(label)+'" title="'+safe(label)+'" '+(disabled?'disabled':'')+'>'+icon(symbol,16)+'</button>';
function fileList(tool, draft) {
  return draft.files.length ? '<ol class="file-list">'+draft.files.map((path,i) =>
    '<li><button class="file-select '+(draft.preview.path===path?'current':'')+'" data-action="preview-input" data-index="'+i+'" title="'+safe(path)+'">'+badge(path)+'<span class="file-title">'+safe(basename(path))+'</span></button><span class="file-actions">'+
    (tool.multiple && draft.files.length>1 ? iconButton("move-up","Move up","up",i,i===0)+iconButton("move-down","Move down","down",i,i===draft.files.length-1) : '')+
    iconButton("remove","Remove file","close",i)+'</span></li>').join("")+'</ol>' : '';
}
function dropZone(tool, draft) {
  const display = tool.inputs.slice(0,7).map(i => i.toUpperCase()).join(", ");
  return '<section class="box input-box"><div class="box-heading"><h2>Input '+(tool.multiple ? 'files' : 'file')+'</h2>'+(draft.files.length ? '<button class="text-btn" data-action="pick">'+icon(tool.multiple?"plus":"convert",14)+(tool.multiple?'Add files':'Change file')+'</button>' : '')+'</div>'+
   (draft.files.length ? fileList(tool,draft) : '<button class="drop-zone" type="button" data-action="pick"><span class="upload-icon">'+icon("upload",23)+'</span><strong>Choose '+(tool.multiple?'files':'a file')+' or drop '+(tool.multiple?'them':'it')+' here</strong><span>'+safe(display)+(tool.inputs.length>7 ? ' and '+(tool.inputs.length-7)+' more' : '')+'</span></button>')+
   (tool.inputs.length>7 ? '<details class="format-info"><summary>Supported formats</summary><p>'+safe(tool.inputs.map(i=>i.toUpperCase()).join(", "))+'</p></details>':'')+'</section>';
}
function previewContent(draft, tool) {
  const p = draft.preview;
  if (!p.path) return '<div class="preview-placeholder">'+icon("eye",32)+'<p>Choose a file to preview it.</p></div>';
  if (p.loading) return '<div class="preview-placeholder" role="status"><span class="spinner"></span><p>'+(canPreviewOffice(p.path)?'Rendering printed pages…':'Loading preview…')+'</p></div>';
  if (!p.dataUrl) return '<div class="preview-placeholder">'+icon("file",32)+'<p>'+safe(p.error || (canPreviewOffice(p.path)?'View the printed pages in this file.':'Preview is unavailable for this file.'))+'</p>'+(canPreviewOffice(p.path)?'<button class="secondary" data-action="load-office-preview">Load page preview</button>':'')+'</div>';
  const editing=draft.files.includes(p.path) && ["pdf-add-text","pdf-redact-area"].includes(tool.id);
  return '<div class="preview-page"><img class="page-image" id="preview-image" src="'+safe(p.dataUrl)+'" alt="Page '+p.page+' of '+safe(basename(p.path))+'" draggable="false">'+(editing?'<canvas class="edit-overlay" aria-hidden="true"></canvas>':'')+'</div>';
}
export function previewPanel(draft, tool) {
  const p = draft.preview;
  return '<section class="box preview-box"><div class="box-heading"><h2>Preview</h2>'+icon("eye",17)+'</div>'+
  '<div class="preview-surface">'+previewContent(draft,tool)+'</div>'+
  (p.dataUrl && draft.files.includes(p.path) && tool.id==="pdf-add-text"?'<p class="preview-help">Click the page to set the text position for this page.</p>':'')+
  (p.dataUrl && draft.files.includes(p.path) && tool.id==="pdf-redact-area"?'<p class="preview-help">Drag on the page to select a redaction area for this page.</p>':'')+
  (p.path?'<div class="preview-footer"><span title="'+safe(p.path)+'">'+safe(basename(p.path))+'</span>'+(p.pages>1?'<div class="pager">'+iconButton("prev-page","Previous page","prev",null,p.page<=1 || p.loading)+'<span>'+p.page+' / '+p.pages+'</span>'+iconButton("next-page","Next page","next",null,p.page>=p.pages || p.loading)+'</div>':'')+'</div>':'')+'</section>';
}
export function resultList(files, preview=true) {
  return '<ul class="outputs">'+files.map((path,i)=>'<li><div class="output-name" title="'+safe(path)+'">'+badge(path)+'<span>'+safe(basename(path))+'</span></div><div class="output-actions">'+(preview && (canPreview(path)||canPreviewOffice(path))?iconButton("preview-output","Preview output","eye",i):'')+iconButton("reveal","Show in folder","folder",i)+'<button class="text-btn" data-action="open" data-index="'+i+'">Open '+icon("external",13)+'</button></div></li>').join("")+'</ul>';
}
export function toolScreen(state, tool, draft) {
  const required=tool.minFiles || 1, busy=Boolean(state.running), working=state.running===tool.id;
  return '<button class="back-link" data-action="home">'+icon("back",15)+'Tool library</button>'+
    heading(tool.title,tool.description, '<span class="category-tag '+(colours[tool.category]||"green")+'">'+icon(categories[tool.category],14)+safe(tool.category)+'</span>')+
    '<div class="tool-layout"><div class="form-column"><fieldset '+(working?'disabled':'')+'>'+dropZone(tool,draft)+optionFields(tool,draft)+
    '<section class="box destination"><h2>Save to</h2><div class="destination-line">'+icon("folder",19)+'<span title="'+safe(draft.destination)+'">'+safe(draft.destination || "Same folder as the first input file")+'</span><button class="text-btn" data-action="destination">Choose folder</button></div>'+(draft.destination?'<button class="reset-dest text-btn" data-action="reset-destination">Use input folder</button>':'')+'</section></fieldset>'+
    (tool.note?'<div class="tool-note">'+icon("info",16)+'<span>'+safe(tool.note)+'</span></div>':'')+
    (draft.error ? '<div class="error-msg" role="alert">'+icon("info",17)+'<span>'+safe(draft.error)+'</span></div>':'')+
    '<div class="run-row">'+(draft.files.length<required ? '<small>Select '+(required===1?'a file': 'at least '+required+' files')+' to continue.</small>' : state.running && !working?'<small>Another tool is running.</small>':'')+'<button class="primary run-btn" data-action="run" '+(busy || draft.files.length<required?'disabled':'')+'>'+(working?'<span class="spinner"></span>Working…':'Run tool '+icon("arrow",16))+'</button></div>'+
    (draft.result ? '<section class="box result-box"><div class="box-heading"><h2>'+icon('check',17)+' Saved '+draft.result.length+' '+(draft.result.length===1?'file':'files')+'</h2></div>'+resultList(draft.result)+'</section>':'')+
    '</div><div class="preview-column" id="preview-panel">'+previewPanel(draft,tool)+'</div></div>';
}
export function recentScreen(state) {
  const items = state.jobs;
  return heading("Recent activity","Files created during this session.")+
    (items.length?'<div class="history-list">'+items.map((j,i)=>'<section class="box history-item" data-job="'+i+'"><div class="history-title"><span class="tile-icon green">'+icon('check',18)+'</span><div><h2>'+safe(j.title)+'</h2><span>'+safe(j.time.toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'}))+' · '+j.files.length+' '+(j.files.length===1?'file':'files')+'</span></div><button class="text-btn" data-action="tool" data-id="'+safe(j.op)+'">Use tool '+icon('arrow',14)+'</button></div>'+resultList(j.files,false)+'</section>').join("")+'</div>' :
    '<div class="empty outlined">'+icon("history",36)+'<h2>No activity yet</h2><p>Run a tool to see its saved files here.</p><button class="secondary" data-action="home">Browse tools '+icon("arrow",15)+'</button></div>');
}
export function engineScreen(state) {
  const entries=Object.entries(state.engines);
  return heading("Local engines","The components available on this device.")+'<div class="box engine-list">'+entries.map(([key,value])=>'<div class="engine-line"><span class="tile-icon '+(unavailable(value)?'ochre':'green')+'">'+icon("cpu",19)+'</span><div><strong>'+safe(engineNames[key.toLowerCase()]||key)+'</strong><small>'+safe(value)+'</small></div><span class="engine-status">'+(unavailable(value)?'Unavailable':'Available')+'</span></div>').join("")+'</div><p class="license"><a href="'+fontLicense+'" download="DM-Sans-OFL.txt">DM Sans font license</a></p>';
}
export function editorScreen(state) {
  const disabled=unavailable(state.engines.libreoffice);
  const docs=[["word","Word document","Writer","file","blue"],["sheet","Spreadsheet","Calc","table","green"],["slides","Presentation","Impress","slides","ochre"]];
  return heading("Office editor","Open an existing file or start a new one in LibreOffice.")+
    (disabled?'<div class="error-msg">'+icon("info",17)+'LibreOffice is unavailable on this device.</div>':'')+
    '<section class="section"><h2>Create a file</h2><div class="editor-cards">'+docs.map(([kind,title,app,symbol,hue])=>'<button class="editor-card" data-action="new-document" data-kind="'+kind+'" '+(disabled?'disabled':'')+'><span class="tile-icon '+hue+'">'+icon(symbol,23)+'</span><strong>'+title+'</strong><small>LibreOffice '+app+'</small>'+icon("external",15)+'</button>').join("")+'</div></section>'+
    '<section class="box editor-open"><span class="tile-icon green">'+icon("folder",22)+'</span><div><h2>Open a file</h2><p>Edit an Office document, spreadsheet, presentation, or PDF.</p></div><button class="primary" data-action="editor" '+(disabled?'disabled':'')+'>Choose file '+icon("external",14)+'</button></section>';
}
export function loadError(error) {
  return '<section class="empty outlined">'+icon('cpu',32)+'<h1>Couldn’t load the tools</h1><p>'+safe(error)+'</p><button class="secondary" data-action="retry">Try again</button></section>';
}
