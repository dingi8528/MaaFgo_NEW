import {useMemo} from 'react';
import {ExternalLink,LoaderCircle,RefreshCw} from 'lucide-react';
import type {BattleLibraryItem} from './battleLibraryModel';
import {isSupportMember,members,servantFor,type Catalog,type Json} from './model';
import {turnCountText} from './turnSummary';
import {useListing} from './useEditorLibrary';

export type TrialPlan=BattleLibraryItem&{preset?:Json};

function trialRow(item:TrialPlan,catalog:Catalog) {
 const date=item.name.split('_')[1]??'';
 const month=date.slice(0,4)+' 年 '+Number(date.slice(4))+' 月';
 const party=item.preset?members(item.preset).flatMap((member,slot)=>{
  if(!member?.svtId)return [];
  const name=servantFor(catalog,member.svtId,member)?.name??'#'+member.svtId;
  const appends=(member.appendLvs??[]).flatMap((level:number,i:number)=>level>0?[`${i+1} Lv.${level}`]:[]);
  return [{slot,name,member,appends}];
 }):[];
 const search=[month.replaceAll(' ',''),item.name,item.title,...party.map(row=>row.name)].join(' ').toLowerCase();
 return {item,date,month,party,search};
}

export function TrialLibrary({catalog,query,locked,error,onClear,onOpen}:{
 catalog:Catalog;query:string;locked:boolean;error:string;onClear:()=>void;onOpen:(item:TrialPlan)=>void;
}){
 const presets=useListing<{battles:TrialPlan[]}>('/trial-presets',true,false,0,'无法读取地狱试炼方案，请重新启动编队编辑器后刷新。');
 const rows=useMemo(()=>presets.listing?.battles.map(item=>trialRow(item,catalog))
  .sort((a,b)=>b.date.localeCompare(a.date)||a.item.name.localeCompare(b.item.name,'zh-CN'))??[],[presets.listing,catalog]);
 const matches=rows.filter(row=>row.search.includes(query.trim().toLowerCase()));
 return <>
  <div className="battle-library-order">
   <span className="muted">内置原件只读，可另存为自定义方案。练度为方案记录，— 表示未指定。</span>
   <span className="battle-library-count">{matches.length} / {rows.length} 个方案</span>
  </div>
  {(error||presets.error)&&<div className="battle-library-message error" role="alert">{error||presets.error}</div>}
  <div className="library-list">
   {matches.map(({item,month,party})=><article className="trial-plan" key={item.name}>
    <header>
     <div><strong>{month} · {turnCountText(item.turnCount??0,item.extraTurnCount)}</strong>
      <h3>{item.title??item.name}</h3><small>{item.name}</small></div>
     <button className="button" disabled={locked||!item.preset} onClick={()=>onOpen(item)}>打开 <ExternalLink size={14}/></button>
    </header>
    {item.error?<p role="alert">{item.error}</p>:<div className="trial-roster">
     {party.map(({slot,name,member,appends})=><div key={slot}>
      <b>{slot+1} · {isSupportMember(member)&&<em>助战 </em>}{member.grandSvt?'冠位 ':''}{name}</b>
      <span>Lv.{member.lv??'—'} · 宝具 {member.tdLv??'—'} · 技能 {member.skillLvs?.join('/')||'—'}</span>
      {!!appends.length&&<span>追加技能 {appends.join('、')}</span>}
     </div>)}
    </div>}
   </article>)}
   {!presets.listing&&!presets.error?<div className="large-empty" role="status"><LoaderCircle className="battle-library-spinner"/>正在读取内置方案…</div>
    :!matches.length&&!presets.error&&<div className="large-empty">没有匹配的地狱试炼方案。{query&&<button className="button" onClick={onClear}>清除搜索</button>}</div>}
  </div>
  <div className="modal-bottom"><span className="muted">打开后可查看礼装、御主装备和回合逻辑。</span>
   <button className="text-button" disabled={locked} onClick={()=>void presets.refresh()}><RefreshCw size={14}/>刷新</button></div>
 </>;
}
