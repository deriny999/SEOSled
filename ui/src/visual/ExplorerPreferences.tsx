import {useEffect,useRef,useState} from "react";
import {useJsonPreference} from "./ProfessionalControls";

export const columnLabels={kind:"Тип",http:"HTTP",state:"Состояние",rendering:"Рендеринг",attempts:"Попытки",reason:"Причина",title:"Title"} as const;
export type Column=keyof typeof columnLabels;
export type Widths=Record<Column|"url",number>;
export type Sort="id"|"url"|Column;
export type Direction="asc"|"desc";
export type Filters={kind:string;state:string;http:string;rendering:string;query:string;searchBy:"url"|"title"|"both"};
export type ExplorerView={id:string;name:string;filters:Filters;sort:Sort;direction:Direction;columns:Column[];widths:Widths;pageSize:50|100|200};
export const defaultColumns:Column[]=["kind","http","state","rendering","attempts","reason","title"];
export const defaultWidths:Widths={url:280,kind:110,http:80,state:135,rendering:150,attempts:88,reason:160,title:240};
export const defaultFilters:Filters={kind:"page",state:"",http:"all",rendering:"all",query:"",searchBy:"url"};
export const sortLabels:Record<Sort,string>={id:"Порядок обхода",url:"URL",...columnLabels};
export const httpFilters=["all","1xx","2xx","3xx","4xx","404","410","5xx","none"];
export const validColumns=(v:unknown):v is Column[]=>Array.isArray(v)&&v.length<=7&&new Set(v).size===v.length&&v.every(c=>typeof c==="string"&&Object.hasOwn(columnLabels,c));
export const validWidths=(v:unknown):v is Widths=>!!v&&typeof v==="object"&&Object.keys(defaultWidths).every(k=>{const n=(v as Record<string,unknown>)[k];return typeof n==="number"&&Number.isInteger(n)&&n>=(k==="url"?180:72)&&n<=640;});
export const validSize=(v:unknown):v is 50|100|200=>v===50||v===100||v===200;
function validFilters(v:unknown):v is Filters{
 if(!v||typeof v!=="object")return false;
 const f=v as Partial<Filters>;
 return typeof f.kind==="string"&&["all","page","asset","robots","sitemap"].includes(f.kind)&&typeof f.state==="string"&&["","done","failed","pending","leased","skipped"].includes(f.state)&&typeof f.http==="string"&&httpFilters.includes(f.http)&&typeof f.rendering==="string"&&["all","complete","partial","fallback","source_only","unrecorded"].includes(f.rendering)&&typeof f.query==="string"&&f.query.length<=512&&["url","title","both"].includes(f.searchBy??"");
}
function validViews(v:unknown):v is ExplorerView[]{
 return Array.isArray(v)&&v.length<=20&&v.every(x=>x&&typeof x.id==="string"&&x.id.length<=80&&typeof x.name==="string"&&x.name.trim().length>0&&x.name.length<=60&&validFilters(x.filters)&&Object.hasOwn(sortLabels,x.sort)&&["asc","desc"].includes(x.direction)&&validColumns(x.columns)&&validWidths(x.widths)&&validSize(x.pageSize))&&new Set(v.map(x=>x.id)).size===v.length;
}
function migrateWidths():Widths{
 try{const old=JSON.parse(localStorage.getItem("seosled.ui.explorer.urlWidth")??"null");if(Number.isInteger(old)&&old>=180&&old<=640)return {...defaultWidths,url:old};}catch{}
 return defaultWidths;
}
function migrateViews():ExplorerView[]{
 try{
  const old=JSON.parse(localStorage.getItem("seosled.ui.explorer.saved")??"null");
  const filters={...old,searchBy:"url"};
  if(validFilters(filters))return [{id:"legacy",name:"Мой фильтр",filters,sort:"id",direction:"asc",columns:defaultColumns,widths:migrateWidths(),pageSize:100}];
 }catch{}
 return [];
}
export function useExplorerPreferences(){
 const [columns,setColumns]=useJsonPreference("explorer.columns",defaultColumns,validColumns);
 const [widths,setWidths]=useJsonPreference("explorer.widths.v2",migrateWidths(),validWidths);
 const [pageSize,setPageSize]=useJsonPreference<50|100|200>("explorer.pageSize",100,validSize);
 const [views,setViews]=useJsonPreference("explorer.views.v2",migrateViews(),validViews);
 return {columns,setColumns,widths,setWidths,pageSize,setPageSize,views,setViews};
}
export function ColumnSettings({columns,widths,onColumns,onWidths}:{columns:Column[];widths:Widths;onColumns:(v:Column[])=>void;onWidths:(v:Widths)=>void}){
 const order=[...columns,...defaultColumns.filter(k=>!columns.includes(k))];
 function move(k:Column,delta:number){const a=columns.indexOf(k),b=a+delta;if(a<0||b<0||b>=columns.length)return;const next=[...columns];[next[a],next[b]]=[next[b],next[a]];onColumns(next);}
 return <details className="pro-column-controls"><summary>Столбцы и вид</summary><div className="pro-column-menu">
  <p className="muted small">URL закреплён. Измени порядок, видимость и ширину остальных столбцов. Стрелки доступны с клавиатуры.</p>
  <label className="pro-width-control">Ширина URL · {widths.url} px<input aria-label="Ширина столбца URL" type="range" min={180} max={640} step={4} value={widths.url} onChange={e=>onWidths({...widths,url:+e.target.value})}/></label>
  <div className="pro-column-list">{order.map(k=><div className="pro-column-setting" key={k}>
   <label className="pro-column-check"><input type="checkbox" checked={columns.includes(k)} onChange={()=>onColumns(columns.includes(k)?columns.filter(c=>c!==k):[...columns,k])}/>{columnLabels[k]}</label>
   <div className="pro-column-actions"><button type="button" className="secondary" aria-label={"Выше: "+columnLabels[k]} disabled={columns.indexOf(k)<=0} onClick={()=>move(k,-1)}>↑</button><button type="button" className="secondary" aria-label={"Ниже: "+columnLabels[k]} disabled={columns.indexOf(k)<0||columns.indexOf(k)===columns.length-1} onClick={()=>move(k,1)}>↓</button><label className="pro-width-number"><span className="sr-only">Ширина: {columnLabels[k]}</span><input type="number" aria-label={"Ширина: "+columnLabels[k]} min={72} max={640} step={1} value={widths[k]} onChange={e=>{const n=+e.target.value;if(Number.isInteger(n)&&n>=72&&n<=640)onWidths({...widths,[k]:n});}}/></label></div>
  </div>)}</div>
  <button type="button" className="secondary" onClick={()=>{onColumns([...defaultColumns]);onWidths({...defaultWidths});}}>Сбросить столбцы</button>
 </div></details>;
}
export function SavedViews({views,activeId,onApply,onSave,onDelete}:{views:ExplorerView[];activeId:string;onApply:(v:ExplorerView)=>void;onSave:(name:string,id?:string)=>void;onDelete:(id:string)=>void}){
 const dialog=useRef<HTMLDialogElement>(null),nameRef=useRef<HTMLInputElement>(null);
 const [name,setName]=useState(""),[update,setUpdate]=useState(false);
 const active=views.find(v=>v.id===activeId);
 const duplicate=views.some(v=>v.name.toLocaleLowerCase()===name.trim().toLocaleLowerCase()&&(!update||v.id!==activeId));
 const canSave=!!name.trim()&&!duplicate&&(update?!!active:views.length<20);
 function open(edit:boolean){setUpdate(edit);setName(edit?active?.name??"":"");dialog.current?.showModal();nameRef.current?.focus();}
 return <div className="pro-saved-views"><label>Представление<select aria-label="Сохранённое представление" value={activeId} onChange={e=>{const v=views.find(x=>x.id===e.target.value);if(v)onApply(v);}}><option value="" disabled>Текущий вид</option>{views.map(v=><option value={v.id} key={v.id}>{v.name}</option>)}</select></label><button className="secondary" type="button" disabled={views.length>=20} onClick={()=>open(false)}>Сохранить вид</button>{active&&<><button className="secondary" type="button" onClick={()=>open(true)}>Обновить вид</button><button className="link-button" type="button" onClick={()=>{if(confirm("Удалить сохранённое представление «"+active.name+"»?"))onDelete(active.id);}}>Удалить вид</button></>}
 <dialog ref={dialog} className="pro-command-dialog" aria-labelledby="saved-view-title"><form onSubmit={e=>{e.preventDefault();if(!canSave)return;onSave(name.trim(),update?activeId:undefined);dialog.current?.close();}}><div className="pro-command-head"><h2 id="saved-view-title">{update?"Обновить представление":"Сохранить представление"}</h2><button type="button" className="secondary" onClick={()=>dialog.current?.close()} aria-label="Закрыть диалог">×</button></div><p className="muted small">Сохраняются фильтры, поисковый запрос, сортировка, видимость, порядок и размеры столбцов. Только в этом браузере.</p><label>Название представления<input ref={nameRef} value={name} required maxLength={60} onChange={e=>setName(e.target.value)}/></label>{duplicate&&<p className="error" role="alert">Представление с таким названием уже существует.</p>}<div className="actions"><button type="submit" className="primary" disabled={!canSave}>Сохранить</button><button type="button" className="secondary" onClick={()=>dialog.current?.close()}>Отмена</button></div></form></dialog></div>;
}
export function PageCheckbox({all,some,removeAtCap=false,disabled,onChange}:{all:boolean;some:boolean;removeAtCap?:boolean;disabled:boolean;onChange:()=>void}){
 const ref=useRef<HTMLInputElement>(null);
 useEffect(()=>{if(ref.current)ref.current.indeterminate=some&&!all;},[all,some]);
 return <input ref={ref} type="checkbox" aria-label={removeAtCap?"Снять выбор URL на странице":"Выбрать URL на странице"} checked={all} disabled={disabled} onChange={onChange}/>;
}
