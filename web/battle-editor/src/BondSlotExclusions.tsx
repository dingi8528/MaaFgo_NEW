import {Heart,HeartOff,UserRound} from 'lucide-react';
import {hasServantIdentity,isSupportMember,memberLabel,servantFor} from './model';
import type {Catalog,Json} from './model';
import {getBondLevel} from './servantBondFilter';
import {SummaryPortrait} from './SummaryPortrait';

interface Props {
 roster:(Json|null)[];
 catalog:Catalog;
 reserved:number|null;
 selected:number[];
 onChange:(slots:number[])=>void;
}

export function BondSlotExclusions({roster,catalog,reserved,selected,onChange}:Props){
 const excluded=selected.map(slot=>slot+1).sort((a,b)=>a-b);
 return <fieldset className="bond-slot-exclusions" aria-describedby="bond-slot-help">
  <legend><HeartOff size={16} aria-hidden="true"/>本次不计羁绊的号位</legend>
  <p id="bond-slot-help">{excluded.length
   ?<strong>{excluded.join('、')} 号位不计个人羁绊。</strong>
   :'可多选。勾选的号位不计个人羁绊。'}
   从者留在原位，照常占用 COST，礼装仍可为队友提供加成。</p>
  <div className="bond-slot-list">
   {roster.map((member,slot)=>{
    const occupied=hasServantIdentity(member);
    const role=isSupportMember(member)?'助战':slot===reserved?'预留助战':occupied?'':'空位';
    const servant=occupied?servantFor(catalog,member.svtId,member):undefined;
    const name=occupied?memberLabel(member,catalog):role;
    const level=!role&&servant?getBondLevel(catalog.inventory?.servantBondLevels,servant):undefined;
    const checked=!role&&selected.includes(slot);
    const BondIcon=checked?HeartOff:Heart;
    const label=[`${slot+1}号位`,role!==name?role:'',name,level!==undefined?`羁绊 ${level}`:'',checked?'不计个人羁绊':''].filter(Boolean).join(' · ');
    const Tile=role?'div':'label';
    return <Tile key={slot} className={`bond-slot-choice${role?' unavailable':checked?' selected':''}`} title={label}>
     {occupied?<SummaryPortrait className="bond-member-art" src={servant?.image} label={name}/>
      :<span className="bond-member-art"><UserRound size={17} aria-hidden="true"/></span>}
     <span className="bond-slot-number">{slot+1}号位
      {level!==undefined&&<small><BondIcon size={11} aria-hidden="true"/>{level}</small>}
      {role&&role!==name&&<small>{role}</small>}
     </span>
     {!role&&<input type="checkbox" checked={checked} aria-label={label}
      onChange={e=>onChange(e.target.checked?[...selected,slot]:selected.filter(i=>i!==slot))}/>}
     <span className="bond-slot-name">{name}</span>
    </Tile>;
   })}
  </div>
 </fieldset>;
}
