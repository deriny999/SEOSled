import {useEffect,useRef,useState,type ReactNode} from "react";
import {VisualIcon} from "./WorkspaceVisual";

import {version as packageVersion} from "../../package.json";
export const UI_VERSION=packageVersion;
export function usePreference<T extends string>(key:string,allowed:readonly T[],fallback:T){
  const [value,setValue]=useState<T>(()=>{try{const v=localStorage.getItem("seosled.ui."+key);return allowed.includes(v as T)?v as T:fallback;}catch{return fallback;}});
  useEffect(()=>{try{localStorage.setItem("seosled.ui."+key,value);}catch{/* storage may be disabled */}},[key,value]);
  return [value,setValue] as const;
}
export function useJsonPreference<T>(key:string,fallback:T,validate:(v:unknown)=>v is T){
  const [value,setValue]=useState<T>(()=>{try{const raw=localStorage.getItem("seosled.ui."+key);const v:unknown=raw?JSON.parse(raw):null;return validate(v)?v:fallback;}catch{return fallback;}});
  useEffect(()=>{try{localStorage.setItem("seosled.ui."+key,JSON.stringify(value));}catch{/* storage may be disabled */}},[key,value]);
  return [value,setValue] as const;
}
export function ResultSection({active,children}:{active:boolean;children:ReactNode}){
  const [visited,setVisited]=useState(active);
  useEffect(()=>{if(active)setVisited(true);},[active]);
  return <div className="pro-result-panel" hidden={!active}>{(active||visited)?children:null}</div>;
}
export type Command={id:string;label:string;description?:string;action:()=>void};
export function CommandPalette({open,onClose,commands}:{open:boolean;onClose:()=>void;commands:Command[]}){
  const dialog=useRef<HTMLDialogElement>(null),input=useRef<HTMLInputElement>(null),list=useRef<HTMLDivElement>(null);
  const [query,setQuery]=useState(""),[index,setIndex]=useState(0);
  const matches=commands.filter(c=>(c.label+" "+(c.description??"")).toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
  useEffect(()=>{const el=dialog.current;if(!el)return;if(open){if(!el.open)el.showModal();setQuery("");setIndex(0);input.current?.focus();}else if(el.open)el.close();},[open]);
  useEffect(()=>{if(open)list.current?.querySelector(".current")?.scrollIntoView({block:"nearest"});},[index,query,open]);
  function execute(command?:Command){if(!command)return;dialog.current?.close();onClose();command.action();}
  return <dialog className="pro-command-dialog" ref={dialog} aria-labelledby="pro-command-title" onClose={onClose} onCancel={onClose} onClick={e=>{if(e.target===dialog.current){const r=e.currentTarget.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)onClose();}}}>
    <div className="pro-command-head"><h2 id="pro-command-title">Быстрые действия</h2><button type="button" className="secondary" onClick={onClose} aria-label="Закрыть командную панель">Esc</button></div>
    <div className="pro-command-search"><VisualIcon name="search"/><input ref={input} aria-label="Поиск команды" placeholder="Найти раздел или действие…" value={query} onChange={e=>{setQuery(e.target.value);setIndex(0);}} onKeyDown={e=>{if(e.key==="ArrowDown"||e.key==="ArrowUp"){e.preventDefault();setIndex(i=>Math.min(Math.max(0,i+(e.key==="ArrowDown"?1:-1)),Math.max(0,matches.length-1)));}else if(e.key==="Enter"){e.preventDefault();execute(matches[Math.min(index,matches.length-1)]);}}}/></div>
    <div ref={list} className="pro-command-list" aria-label="Доступные команды">{matches.length?matches.map((c,i)=><button type="button" className={"pro-command-item "+(i===index?"current":"")} key={c.id} onMouseEnter={()=>setIndex(i)} onClick={()=>execute(c)}><div><b>{c.label}</b>{c.description&&<small>{c.description}</small>}</div><VisualIcon name="arrow" size={16}/></button>):<p className="empty">Нет подходящих команд.</p>}</div>
    <div className="pro-command-foot"><span>↑ ↓ выбрать · Enter выполнить</span><span>Ctrl / ⌘ + K</span></div>
  </dialog>;
}
export function AppearanceSettings({theme,density,setTheme,setDensity}:{theme:string;density:string;setTheme:(v:"light"|"dark"|"system")=>void;setDensity:(v:"comfortable"|"compact")=>void}){
  return <section className="panel pro-appearance"><div className="panel-head"><h2>Интерфейс</h2><span className="muted small">Сохраняется в этом браузере</span></div><div className="form-grid"><label>Цветовая тема<select aria-label="Цветовая тема" value={theme} onChange={e=>setTheme(e.target.value as "light"|"dark"|"system")}><option value="light">Светлая</option><option value="dark">Тёмная</option><option value="system">Как в системе</option></select></label><label>Плотность данных<select aria-label="Плотность данных" value={density} onChange={e=>setDensity(e.target.value as "comfortable"|"compact")}><option value="comfortable">Комфортная</option><option value="compact">Компактная</option></select></label></div><div className="actions"><button type="button" className="secondary" onClick={()=>{setTheme("light");setDensity("compact");}}>Восстановить настройки интерфейса</button></div><p className="muted small">Ctrl / ⌘ + K — поиск команд. Настройки не изменяют проекты, снимки и результаты SEO.</p></section>;
}
